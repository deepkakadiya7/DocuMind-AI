import time

from conftest import SAMPLES


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"


def test_auth_required(client):
    assert client.get("/api/cases").status_code == 401
    assert client.get("/api/cases", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_password_policy_and_duplicate(client, alice):
    r = client.post("/api/auth/register", json={"name": "X Y", "email": "weak@example.com", "password": "short"})
    assert r.status_code == 422
    r = client.post("/api/auth/register", json={"name": "Again", "email": "alice@example.com", "password": "Secret123!"})
    assert r.status_code == 409


def test_login(client, alice):
    assert client.post("/api/auth/login", json={"email": "alice@example.com", "password": "nope"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "ALICE@example.com", "password": "Secret123!"}).status_code == 200


def _wait(client, headers, doc_id):
    for _ in range(100):
        doc = client.get(f"/api/documents/{doc_id}", headers=headers).json()
        if doc["status"] in {"done", "failed"}:
            return doc
        time.sleep(0.1)
    raise AssertionError("processing timed out")


def test_upload_pipeline_and_isolation(client, alice, bob):
    case = client.post("/api/cases", json={"title": "Audit case", "priority": "high"}, headers=alice).json()
    with open(SAMPLES / "invoice_mismatch.txt", "rb") as f:
        r = client.post("/api/documents", data={"case_id": case["id"]},
                        files={"files": ("invoice.txt", f, "text/plain")}, headers=alice)
    assert r.status_code == 202, r.text
    doc = _wait(client, alice, r.json()[0]["id"])
    assert doc["status"] == "done"
    assert doc["doc_type"] == "invoice"
    assert doc["compliance_status"] == "FAIL"

    # Bob can see neither the case nor the document (IDOR protection).
    assert client.get(f"/api/cases/{case['id']}", headers=bob).status_code == 404
    assert client.get(f"/api/documents/{doc['id']}", headers=bob).status_code == 404
    assert client.post("/api/ask", json={"question": "invoice total?"}, headers=bob).json()["citations"] == []

    # Human review fixes the total -> arithmetic rule passes.
    r = client.put(f"/api/documents/{doc['id']}/review",
                   json={"fields": [{"key": "total", "value": "21,712.00"}]}, headers=alice)
    assert r.status_code == 200
    rule = next(x for x in r.json()["compliance"] if x["id"] == "invoice.arithmetic")
    assert rule["status"] == "PASS"

    answer = client.post("/api/ask", json={"question": "Who is the vendor?"}, headers=alice).json()
    assert "BlueLine" in answer["answer"]

    for fmt in ("pdf", "csv", "json"):
        assert client.get(f"/api/cases/{case['id']}/export?fmt={fmt}", headers=alice).status_code == 200


def test_upload_rejects_spoofed_and_unsupported_files(client, alice):
    case = client.post("/api/cases", json={"title": "Bad files"}, headers=alice).json()
    r = client.post("/api/documents", data={"case_id": case["id"]},
                    files={"files": ("evil.pdf", b"MZ\x90\x00 not a pdf", "application/pdf")}, headers=alice)
    assert r.status_code == 400
    r = client.post("/api/documents", data={"case_id": case["id"]},
                    files={"files": ("run.exe", b"MZ", "application/octet-stream")}, headers=alice)
    assert r.status_code == 415


def test_ocr_on_scanned_image(client, alice):
    case = client.post("/api/cases", json={"title": "Scans"}, headers=alice).json()
    with open(SAMPLES / "receipt_scan.png", "rb") as f:
        r = client.post("/api/documents", data={"case_id": case["id"]},
                        files={"files": ("receipt.png", f, "image/png")}, headers=alice)
    doc = _wait(client, alice, r.json()[0]["id"])
    if doc["status"] == "failed" and "Tesseract" in (doc["error"] or ""):
        return  # OCR engine not installed in this environment
    assert doc["doc_type"] == "receipt"
    total = next(f for f in doc["fields"] if f["key"] == "total")
    assert total["value"] == "3,520.00"


def test_admin_routes_forbidden_for_users(client, bob):
    assert client.get("/api/admin/users", headers=bob).status_code == 403
