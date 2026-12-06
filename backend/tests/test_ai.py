from app.ai import classifier, compliance, entities, fields, search, summarizer


def test_classifier_cross_validated_accuracy():
    report = classifier.evaluate()
    assert report["accuracy"] > 0.9


def test_classifies_invoice():
    assert classifier.classify("TAX INVOICE Invoice No 12 GSTIN subtotal total amount due")["type"] == "invoice"


def test_entities_and_pii():
    text = "Mail a@b.com, call +91 98765 43210, PAN ABCPP1234K, Aadhaar 4821 7730 1955, ref 633018845120"
    found = entities.extract_entities(text)
    labels = {e["label"]: e["text"] for e in found}
    assert labels["EMAIL"] == "a@b.com"
    assert labels["PAN"] == "ABCPP1234K"
    assert labels["AADHAAR"] == "4821 7730 1955"
    assert all(e["text"] != "633018845120" for e in found)  # fails Verhoeff, not a phone
    assert labels["PHONE"] == "+91 98765 43210"
    redacted = entities.redact(text, entities.extract_entities(text))
    assert "ABCPP1234K" not in redacted and "[PAN:" in redacted


def test_invoice_fields_and_arithmetic_rule():
    text = "Invoice No: INV-1\nInvoice Date: 01/02/2026\nSubtotal: 100.00\nGST: 18.00\nTotal Amount: 120.00"
    ents = entities.extract_entities(text)
    fs = fields.extract_fields(text, "invoice", ents)
    by = {f["key"]: f for f in fs}
    assert by["invoice_number"]["value"] == "INV-1"
    assert by["invoice_date"]["normalized"] == "2026-02-01"
    assert by["total"]["normalized"] == 120.0
    status, rules, risk = compliance.evaluate("invoice", fs, ents, text, None)
    assert status == "FAIL" and any(r["id"] == "invoice.arithmetic" and r["status"] == "FAIL" for r in rules)
    assert risk > 0


def test_gstin_checksum():
    assert compliance._gstin_checksum_ok("27AAPFU0939F1ZV")
    assert not compliance._gstin_checksum_ok("27AAPFU0939F1ZX")


def test_summary_and_search():
    text = ("The contract starts in January. Either party may terminate with 60 days notice. "
            "Payments are due quarterly. The governing law is India. Confidential data must be protected.")
    summary, points = summarizer.summarize(text, max_sentences=2)
    assert summary and points
    chunks = [{"id": i, "document_id": i, "text": t} for i, t in enumerate(search.chunk_text(text, size=10))]
    hits = search.hybrid_search("terminate notice", chunks)
    assert "terminate" in hits[0]["text"]


def test_phone_from_speech_transcript():
    from app.ai.entities import extract_entities
    ents = extract_entities("My mobile number is plus 919876543210. Ref 1234 5678 9012.")
    assert [e["text"] for e in ents if e["label"] == "PHONE"] == ["919876543210"]
