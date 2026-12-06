import json
import threading
import time

import pytest
from conftest import SAMPLES

from app.ai import case_intel, line_items
from app.services import webhooks


def _upload(client, headers, case_id, name, content_type="text/plain"):
    with open(SAMPLES / name, "rb") as f:
        r = client.post("/api/documents", data={"case_id": case_id}, files={"files": (name, f, content_type)}, headers=headers)
    assert r.status_code == 202, r.text
    return r.json()[0]["id"]


def _wait(client, headers, doc_id):
    for _ in range(150):
        doc = client.get(f"/api/documents/{doc_id}", headers=headers).json()
        if doc["status"] in {"done", "failed"}:
            return doc
        time.sleep(0.1)
    raise AssertionError("timeout")


def test_line_items():
    text = "Widget A   2   100.00   200.00\nWidget B   1   50.00   60.00\nSubtotal: 260.00"
    items = line_items.extract_line_items(text)
    assert [i["description"] for i in items] == ["Widget A", "Widget B"]
    rules = line_items.validate(items, 260.0, None)
    assert any(r["id"] == "lines.row_math" and r["status"] == "FAIL" for r in rules)


@pytest.mark.parametrize("url", ["http://example.com/hook", "https://127.0.0.1/x", "https://localhost/x",
                                 "https://10.0.0.5/x", "https://169.254.169.254/latest", "https://user:pw@example.com/",
                                 "https://example.com:8443/x"])
def test_webhook_ssrf_guard(url):
    with pytest.raises(webhooks.UnsafeURL):
        webhooks.vet_url(url)


def test_webhook_signature():
    assert webhooks.sign("s3cret", b"{}") == webhooks.sign("s3cret", b"{}")
    assert webhooks.sign("s3cret", b"{}").startswith("sha256=")


def test_duplicate_invoice_and_case_intelligence(client, alice):
    case = client.post("/api/cases", json={"title": "Dup + intel"}, headers=alice).json()
    first = _wait(client, alice, _upload(client, alice, case["id"], "invoice_acme.pdf", "application/pdf"))
    assert any(i["description"].startswith("Document AI") for i in first["line_items"])
    dup = _wait(client, alice, _upload(client, alice, case["id"], "invoice_acme_resubmitted.txt"))
    assert any(r["id"] == "fraud.duplicate_invoice" and r["status"] == "FAIL" for r in dup["compliance"])

    _wait(client, alice, _upload(client, alice, case["id"], "medical_report.pdf", "application/pdf"))
    _wait(client, alice, _upload(client, alice, case["id"], "insurance_claim.txt"))
    intel = client.get(f"/api/cases/{case['id']}/intelligence", headers=alice).json()
    checks = {c["check"]: c["status"] for c in intel["consistency"]}
    assert checks["Insured person vs patient"] == "PASS"
    assert checks["Claim date of loss vs hospital date"] == "PASS"
    assert any("Ravi Kumar Patel" in e["value"] for e in intel["linked_entities"])
    assert intel["timeline"] and intel["timeline"] == sorted(intel["timeline"], key=lambda e: e["date"])

    deadlines = client.get("/api/analytics/deadlines?days=3650", headers=alice).json()
    assert any(d["kind"] == "Payment due" for d in deadlines)


def test_case_intel_detects_mismatch():
    class D:
        def __init__(self, id, t, fields):
            self.id, self.doc_type, self.status, self.filename, self.entities, self.risk_score = id, t, "done", f"d{id}", [], 10
            self.fields = [{"key": k, "label": k, "value": v, "normalized": None} for k, v in fields.items()]
    out = case_intel.analyze([D(1, "insurance_claim", {"insured": "Amit Shah"}), D(2, "medical_report", {"patient_name": "Neha Verma"})])
    assert out["consistency"][0]["status"] == "FAIL"


def test_api_key_auth(client, bob):
    r = client.post("/api/integrations/keys", json={"name": "zapier"}, headers=bob)
    key = r.json()["key"]
    assert client.get("/api/cases", headers={"X-API-Key": key}).status_code == 200
    assert client.get("/api/cases", headers={"Authorization": f"Bearer {key}"}).status_code == 200
    assert client.get("/api/cases", headers={"X-API-Key": "dm_wrong"}).status_code == 401
    kid = r.json()["id"]
    assert client.delete(f"/api/integrations/keys/{kid}", headers=bob).status_code == 204
    assert client.get("/api/cases", headers={"X-API-Key": key}).status_code == 401
    assert client.post("/api/integrations/webhooks", json={"url": "https://127.0.0.1/hook"}, headers=bob).status_code == 400


def test_sse_stream_reports_pipeline_steps(client, alice):
    case = client.post("/api/cases", json={"title": "Live"}, headers=alice).json()
    seen: list[tuple[str, dict]] = []

    def listen():
        with client.stream("GET", "/api/events", headers=alice) as r:
            event = None
            for line in r.iter_lines():
                if line.startswith("event: "):
                    event = line[7:]
                elif line.startswith("data: "):
                    seen.append((event, json.loads(line[6:])))
                    if event == "document.done":
                        return

    t = threading.Thread(target=listen, daemon=True)
    t.start()
    time.sleep(0.5)
    _upload(client, alice, case["id"], "fir_report.txt")
    t.join(timeout=20)
    names = [e for e, _ in seen]
    assert "document.queued" in names and "document.step" in names and "document.done" in names
    steps = [d["step"] for e, d in seen if e == "document.step"]
    assert steps[0] == "extract_text" and "compliance" in steps
