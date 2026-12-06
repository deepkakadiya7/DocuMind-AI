"""Post-deploy smoke test: demo login, every seeded document processed, media features present.
Usage: python scripts/smoke_test.py https://documind-ai-s2cf.onrender.com"""
import json
import sys
import time
import urllib.request

BASE = sys.argv[1].rstrip("/")


def call(path, method="GET", token=None):
    req = urllib.request.Request(BASE + path, method=method)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status, r.headers.get("content-type", ""), r.read()


for _ in range(60):
    try:
        if json.loads(call("/api/health")[2])["status"] == "ok":
            break
    except Exception:
        pass
    time.sleep(3)
token = json.loads(call("/api/auth/demo", "POST")[2])["access_token"]
for _ in range(100):
    docs = json.loads(call("/api/documents", token=token)[2])
    if docs and all(d["status"] in {"done", "failed"} for d in docs):
        break
    time.sleep(3)
print({d["filename"]: d["status"] for d in docs})
assert all(d["status"] == "done" for d in docs), "some documents failed"
by_name = {d["filename"]: d for d in docs}
photo = json.loads(call(f"/api/documents/{by_name['id_proof_photo.jpg']['id']}", token=token)[2])
assert photo["media"]["forensics"]["ghost"]["suspicious"], photo["media"]
print("faces model:", photo["media"]["faces"], "| explanation:", photo["media"]["explanation"][:120])
audio = json.loads(call(f"/api/documents/{by_name['victim_statement.ogg']['id']}", token=token)[2])
print("transcript:", audio["text"][:200])
assert "phone" in audio["text"].lower(), audio["text"]
assert audio["media"]["pii_spans"], "spoken phone number was not detected for bleeping"
status, ctype, body = call(f"/api/documents/{audio['id']}/protected", token=token)
assert status == 200 and ctype == "audio/wav" and len(body) > 10000
status, ctype, body = call(f"/api/documents/{photo['id']}/protected", token=token)
assert status == 200 and ctype == "image/jpeg"
print("smoke test passed")
