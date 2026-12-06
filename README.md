# DocuMind AI - Document Intelligence & Compliance Platform

[![CI](https://github.com/deepkakadiya7/DocuMind-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/deepkakadiya7/DocuMind-AI/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.13-blue) ![FastAPI](https://img.shields.io/badge/FastAPI-0.165-009688) ![React](https://img.shields.io/badge/React-19-61dafb) ![License](https://img.shields.io/badge/license-MIT-green)

**Live demo:** https://documind-ai-s2cf.onrender.com - click **"Try the live demo"** on the sign-in page, no signup needed.

DocuMind AI turns unstructured case evidence - invoices, receipts, contracts, medical reports, police FIRs,
insurance claims, ID documents, scanned images, Word files and audio - into structured, reviewable,
audit-ready data. It reads each document (OCR / text layer / speech-to-text), classifies it, extracts typed
fields with confidence scores, detects and masks personal data, runs compliance rules with a 0-100 risk
score, and lets you **ask questions across all documents with cited answers (RAG)**.

![Dashboard](docs/screenshots/dashboard.png)

| Case intelligence (cross-document checks + timeline) | Live pipeline progress |
|---|---|
| ![Case intelligence](docs/screenshots/case_intelligence.png) | ![Live](docs/screenshots/live_progress.png) |
| **Image insights: explanation, forensics, protected copy** | **Tamper map: the edited date of birth is boxed** |
| ![Image insights](docs/screenshots/image_insights.png) | ![Tamper map](docs/screenshots/tamper_map.png) |

## Features

| Area | What it does |
|---|---|
| **Multi-format ingestion** | PDF (text layer first, OCR fallback for scans), PNG/JPG/TIFF scans, DOCX (paragraphs + tables), TXT, audio (Whisper) |
| **OCR pipeline** | OpenCV upscaling, non-local-means denoising, automatic **deskew**, adaptive thresholding, then Tesseract 5 LSTM with per-word confidence and bounding boxes |
| **Document classification** | TF-IDF (word 1-2-grams + char 3-5-grams) -> Logistic Regression over 10 document types (including statements / case notes), with top-3 probabilities |
| **Field extraction** | Schema per document type (invoice, receipt, contract, bank statement, medical, ID, legal/FIR, resume, insurance) with date/money normalisation and per-field confidence; optional **LayoutLMv3** (FUNSD fine-tune) key-value pairing from text + 2-D layout + image |
| **NER & PII** | Email, phone, PAN, GSTIN, Aadhaar (**Verhoeff** check digit), card numbers (**Luhn**), IFSC, bank accounts, passport, dates, money; one-click **redacted copy** |
| **Compliance engine** | Required fields, **GSTIN checksum**, invoice arithmetic (subtotal + tax = total), future/expired dates, contract clauses (termination, governing law, confidentiality, signature), PII exposure, OCR quality -> PASS / WARN / FAIL + weighted **risk score** |
| **Summarisation** | TextRank over TF-IDF sentence graph (or Claude when configured) + key points |
| **Ask your documents (RAG)** | Hybrid retrieval: **BM25 + character n-gram vectors fused with Reciprocal Rank Fusion**, extractive answers with citations; generated, grounded answers via **Claude** (structured outputs) when `ANTHROPIC_API_KEY` is set |
| **Human-in-the-loop** | Reviewers correct any field; corrections get confidence 1.0, are audited, and compliance is re-run instantly |
| **Reports** | Case export as PDF report, CSV or JSON |
| **Analytics** | Throughput, compliance mix, document types, PII found, highest-risk documents, per-step pipeline timings |
| **Real-time updates** | Server-Sent Events stream every pipeline step (OCR -> classify -> ... -> fraud check) to the UI, plus live toasts and an activity feed; no page refresh or polling |
| **Case intelligence** | Cross-document analysis of a whole case: linked people / organisations / IDs across documents, consistency checks (claimant vs patient, claim date vs admission date, invoices vs contract value) and a unified case timeline with a case-level risk score |
| **Fraud & duplicates** | Flags a resubmitted invoice (same number + vendor anywhere in the workspace) as a possible duplicate payment, and near-duplicate / altered copies via character n-gram similarity |
| **Line-item tables** | Extracts invoice / receipt rows (description, qty, unit price, amount) and checks each row and the column sum against the subtotal |
| **Deadlines** | Upcoming and overdue payment due dates and document expiries across all cases |
| **Indian languages** | Hindi and Gujarati OCR, picked automatically when English OCR confidence is low; Hindi field labels (शिकायतकर्ता, आरोपी, मरीज) |
| **Integrations** | Personal API keys (stored hashed) for scripts / n8n / ERPs, and HMAC-SHA256-signed webhooks on `document.processed` / `document.failed`, with SSRF protection (HTTPS only, public IPs only, DNS pinned, no redirects) |
| **Mobile capture** | "Scan with camera" on phones uploads straight from the rear camera |
| **Voice to text** | **Live dictation** in the browser (Web Speech API; English, Hindi, Gujarati) with words appearing as you speak, saved as a case note that runs through the full pipeline; or **record a statement** that is transcribed on the server by **Whisper** (faster-whisper, int8) with word-level timestamps and a clickable transcript |
| **Image explanation** | Plain-English description of every photo or scan: what it is, camera, capture time, GPS location (map link), faces, personal data found, sharpness; **Claude vision** adds an object-level description when an API key is set |
| **Image forensics** | Editing-software trace in metadata and **JPEG-ghost double-compression analysis** that localises areas pasted in after the photo was taken (shown as a tamper heatmap and a FAIL rule) |
| **Image & audio protection** | One-click **protected copy**: personal data in the image blacked out using OCR word boxes, faces blurred (YuNet), tiled watermark with the downloader and date, all EXIF/GPS stripped; for audio, spoken phone / Aadhaar / account numbers are **bleeped** using Whisper word timestamps |
| **Evidence integrity** | Every file is **encrypted at rest (AES-256-GCM)**; "Verify" re-hashes the stored file against the SHA-256 taken at upload (chain of custody), and any change to the encrypted file fails authentication |

## Security

The original project trusted a `user_id` sent by the browser, so any user could read anyone's data. This version fixes that and hardens the API:

- **JWT bearer auth** (HS256, expiry, issuer) with **bcrypt** password hashing and a password policy
- **Object-level authorisation** on every case/document/search query (other users' ids return 404 - no IDOR); admin role for user management and audit log
- **Rate limiting** (SlowAPI) on login/register, uploads and AI endpoints; constant-time login to avoid user enumeration
- **Upload hardening**: extension allow-list, **magic-byte sniffing** (a renamed `.exe` is rejected), size limit, random server-side filenames (no path traversal), SHA-256 de-duplication
- **Encryption at rest**: AES-256-GCM per file (key from `FILE_ENCRYPTION_KEY`, or derived from `SECRET_KEY` with HKDF); files are decrypted only in memory or in a private temp file that is deleted right after processing
- **Media privacy**: protected image/audio copies (PII masked or bleeped, faces blurred, watermark, metadata stripped); downloads are audited
- **Security headers**: CSP, X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy, HSTS in production; strict CORS allow-list
- Pydantic validation on every input, **audit log** of every login, upload, review, export and question (with IP)
- Production refuses to start with the default `SECRET_KEY`; Docker image runs as a non-root user
- Shared demo workspace cannot delete data

## Architecture

```mermaid
flowchart LR
    UI[React 19 + Vite + Tailwind] -->|JWT| API[FastAPI]
    API --> Q[Background jobs]
    Q --> X[Text extraction<br/>pypdf / OpenCV + Tesseract / python-docx / Whisper]
    X --> C[Classifier<br/>TF-IDF + LogReg]
    C --> N[NER + PII<br/>Luhn / Verhoeff / GSTIN]
    N --> F[Schema field extraction<br/>+ LayoutLMv3 optional]
    F --> S[TextRank summary]
    S --> R[Compliance rules<br/>+ risk score]
    R --> K[Chunking for search]
    F -.optional.-> L[Claude structured outputs]
    API --> DB[(SQLite / PostgreSQL)]
    API --> RAG[Hybrid BM25 + vector search<br/>RRF -> cited answers]
    Q -->|SSE| UI
    Q -->|signed webhooks| EXT[Your systems]
    API --> CI[Case intelligence<br/>entity linking + consistency + timeline]
```

```
backend/app
  ai/            text_extraction, classifier, entities, fields, line_items, summarizer, compliance, fraud, case_intel, search, llm, layoutlm, transcriber, pipeline
  routers/       auth, cases, documents, search (search + /ask), analytics, admin, health, events, integrations
  services/      storage (secure uploads), reports (PDF/CSV/JSON), events (SSE pub/sub), webhooks
  core/          config (env settings), security (bcrypt + JWT), ratelimit
frontend/src     pages (Dashboard, Cases, CaseDetail, DocumentDetail, Ask, Search, Playground, Admin)
samples/         fictional demo documents + gold labels
```

## Screenshots

| Document review (editable fields + confidence) | PII highlighting and masking |
|---|---|
| ![Fields](docs/screenshots/doc_fields.png) | ![Entities](docs/screenshots/entities.png) |
| **Ask your documents (RAG with citations)** | **Duplicate-payment detection** |
| ![Ask](docs/screenshots/ask.png) | ![Duplicate](docs/screenshots/duplicate_invoice.png) |
| **Integrations (API keys + signed webhooks)** | **Playground** |
| ![Integrations](docs/screenshots/integrations.png) | ![Playground](docs/screenshots/playground.png) |

## Quick start

```bash
# Backend (needs Tesseract: apt install tesseract-ocr  /  brew install tesseract  /  choco install tesseract)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # set SECRET_KEY
uvicorn app.main:app --reload   # http://localhost:8000/api/docs

# Frontend
cd frontend && npm install && npm run dev   # http://localhost:5173
```

Or run everything (API + built UI + PostgreSQL) with Docker:

```bash
SECRET_KEY=$(python -c "import secrets;print(secrets.token_urlsafe(48))") docker compose up --build
```

Optional AI upgrades:

- `ANTHROPIC_API_KEY=...` - Claude refines low-confidence classification/fields, writes summaries and generates grounded RAG answers (falls back to local models on any error).
- `pip install -r requirements-ml.txt` then `ENABLE_LAYOUTLM=true` (LayoutLMv3 key-value extraction) and/or `ENABLE_WHISPER=true` (faster-whisper transcription of audio evidence).

## Tests and evaluation

```bash
cd backend && pytest -q             # 33 tests: auth, IDOR, upload spoofing, OCR, SSE, case intelligence, duplicates, SSRF guard, API keys, encryption, tamper detection, protected copies
RUN_WHISPER=1 pytest -q -k whisper  # real Whisper transcription + audio redaction (needs espeak-ng; runs in CI)
python ../scripts/smoke_test.py http://localhost:8000   # post-deploy check (CI runs it on the Docker image with 512 MB RAM)
python ../scripts/evaluate.py      # end-to-end run on the labelled sample set
```

On the 8 bundled sample documents (2 scanned images, 2 PDFs, 1 DOCX, 3 text) the pipeline classifies 8/8
correctly and extracts 36/36 labelled fields; average local pipeline time is a few milliseconds per document
after text extraction. The samples were written alongside the rules, so treat this as a regression check,
not a general accuracy claim.

## Deploy

The repo includes a `Dockerfile` (multi-stage: builds the React app, then a slim Python + Tesseract image)
and a `render.yaml` blueprint for a one-click deploy on Render's free tier (the live demo runs there; the first request after idle takes ~50 s to wake up). The free tier has an ephemeral
disk, so the demo workspace is re-seeded on every restart. The image bundles Whisper base and the YuNet face
detector, so nothing is downloaded at runtime; on the 512 MB plan Whisper is loaded per recording
(`WHISPER_KEEP_LOADED=false`).

## Credits

Built on top of the college project
[Automates_documentation_and_data_extraction_from_unstructured_documents](https://github.com/dhairya150805/Automates_documentation_and_data_extraction_from_unstructured_documents.)
by Dhairya Isotiya. This version re-architects the backend, adds authentication and security hardening,
the ML classifier, NER/PII detection, the compliance and risk engine, hybrid search and RAG, the review
workflow, a new React UI, tests, CI and container deployment.

## License

MIT
