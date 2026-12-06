"""Signed outbound webhooks with SSRF protection.

- HTTPS only, default port 443 only
- Hostname is resolved once and every address must be public (no loopback, private,
  link-local, multicast or reserved ranges); the connection is then pinned to that
  vetted IP so DNS re-binding cannot redirect it, while TLS still verifies the hostname
- Redirects are not followed; 5 s timeout; body signed with HMAC-SHA256
"""
from __future__ import annotations

import hashlib
import hmac
import http.client
import ipaddress
import json
import logging
import socket
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlsplit

from ..db import SessionLocal
from ..models import Webhook

log = logging.getLogger("documind.webhooks")
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="webhook")


class UnsafeURL(ValueError):
    pass


def vet_url(url: str) -> tuple[str, str, str]:
    """Return (host, vetted_ip, path) or raise UnsafeURL."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise UnsafeURL("Webhook URL must be https://")
    if parts.port not in (None, 443):
        raise UnsafeURL("Only the default HTTPS port is allowed")
    if parts.username or parts.password:
        raise UnsafeURL("Credentials in the URL are not allowed")
    try:
        infos = socket.getaddrinfo(parts.hostname, 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise UnsafeURL("Host does not resolve")
    ips = {info[4][0] for info in infos}
    for ip in ips:
        addr = ipaddress.ip_address(ip)
        if not addr.is_global or addr.is_multicast:
            raise UnsafeURL("Webhook host resolves to a private or reserved address")
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    return parts.hostname, sorted(ips)[0], path


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host: str, ip: str, **kw):
        super().__init__(host, 443, context=ssl.create_default_context(), **kw)
        self._ip = ip

    def connect(self):
        sock = socket.create_connection((self._ip, 443), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def deliver(url: str, secret: str, event: str, data: dict) -> str:
    host, ip, path = vet_url(url)
    body = json.dumps({"event": event, "data": data, "sent_at": int(time.time())}, default=str).encode()
    conn = _PinnedHTTPS(host, ip, timeout=5)
    try:
        conn.request("POST", path, body=body, headers={
            "Content-Type": "application/json", "User-Agent": "DocuMind-Webhooks/1.0",
            "X-DocuMind-Event": event, "X-DocuMind-Signature": sign(secret, body)})
        status = conn.getresponse().status
    finally:
        conn.close()
    return f"{status}"


def _send_all(user_id: int, event: str, data: dict) -> None:
    db = SessionLocal()
    try:
        for hook in db.query(Webhook).filter(Webhook.user_id == user_id, Webhook.active.is_(True)).all():
            try:
                result = f"HTTP {deliver(hook.url, hook.secret, event, data)}"
            except Exception as exc:  # network errors, unsafe URL, TLS failure
                result = f"error: {str(exc)[:100]}"
            hook.last_status = result
            hook.last_delivery_at = datetime.now(timezone.utc)
            db.commit()
    finally:
        db.close()


def dispatch(user_id: int, event: str, data: dict) -> None:
    """Fire-and-forget delivery to all of the user's active webhooks."""
    db = SessionLocal()
    try:
        has_hooks = db.query(Webhook.id).filter(Webhook.user_id == user_id, Webhook.active.is_(True)).first()
    finally:
        db.close()
    if has_hooks:
        _pool.submit(_send_all, user_id, event, data)
