"""Generates the fictional sample documents used by the demo workspace and tests.
All names, numbers and organisations are made up."""
import random

import numpy as np
from pathlib import Path

from docx import Document as Docx
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parents[1] / "samples"
OUT.mkdir(exist_ok=True)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"


def pdf(name, lines):
    c = canvas.Canvas(str(OUT / name), pagesize=A4)
    y = 800
    for line in lines:
        bold = line.startswith("#")
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 15 if bold else 10.5)
        c.drawString(50, y, line.lstrip("# "))
        y -= 22 if bold else 16
    c.save()


def scan(name, lines, angle=1.6, seed=1):
    rng = random.Random(seed)
    font = ImageFont.truetype(FONT, 26)
    img = Image.new("L", (1240, 60 + 42 * len(lines)), 248)
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        d.text((50, 30 + 42 * i), line, fill=25, font=font)
    for _ in range(2500):  # scanner speckle
        img.putpixel((rng.randrange(img.width), rng.randrange(img.height)), rng.randrange(120, 230))
    img = img.rotate(angle, expand=True, fillcolor=248, resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(0.6))
    img.save(OUT / name)


pdf("invoice_acme.pdf", [
    "# TAX INVOICE",
    "Acme Analytics Pvt Ltd, 4th Floor, Prahlad Nagar, Ahmedabad 380015",
    "GSTIN: 27AAPFU0939F1ZV",
    "",
    "Invoice No: INV-2026-0142",
    "Invoice Date: 14/11/2026",
    "Due Date: 14/12/2026",
    "Bill To: Northwind Logistics LLP",
    "Vendor: Acme Analytics Pvt Ltd",
    "",
    "Description                         Qty     Unit Price      Amount",
    "Document AI platform licence          1      40,000.00   40,000.00",
    "Implementation & training (hours)    20         500.00   10,000.00",
    "",
    "Subtotal: 50,000.00",
    "GST (18%): 9,000.00",
    "Total Amount: 59,000.00",
    "",
    "Payment terms net 30. Please remit payment to Acme Analytics Pvt Ltd.",
    "Bank: Union Trust Bank, A/c No: 001234567890, IFSC: UTBI0AHD123",
    "Queries: accounts@acme-analytics.example, +91 98250 11223",
])

(OUT / "invoice_mismatch.txt").write_text("""INVOICE
Invoice No: BLX/2026/877
Invoice Date: 02/12/2026
Vendor: BlueLine Couriers
Bill To: Northwind Logistics LLP
GSTIN: 24AAACB1234C1Z9
Subtotal: 18,400.00
GST (18%): 3,312.00
Total Amount: 22,712.00
Delivery charges for November shipments. Payment due within 15 days.
Contact: billing@blueline.example
""")

scan("receipt_scan.png", [
    "      CITY MART SUPERSTORE",
    "  Store: City Mart, SG Highway",
    "  Date: 21/11/2026   Time: 18:42",
    "  Receipt No: CM-55821",
    "  ------------------------------",
    "  Printer paper A4 x2     760.00",
    "  Toner cartridge        2,450.00",
    "  Stapler                  310.00",
    "  ------------------------------",
    "  Total Paid: 3,520.00",
    "  Paid via: UPI",
    "  UPI Ref: 633018845120",
    "  Thank you for shopping. Visit again!",
], angle=2.2)

doc = Docx()
doc.add_heading("MASTER SERVICE AGREEMENT", 0)
for p in [
    "This Agreement is entered into on 01/10/2026 between Northwind Logistics LLP (hereinafter referred to as "
    "\"the Client\") and Acme Analytics Pvt Ltd (hereinafter referred to as \"the Provider\").",
    "WHEREAS the Client wishes to engage the Provider for document automation services for a term of 24 months.",
    "1. Services. The Provider shall deliver OCR, data extraction and compliance reporting services.",
    "2. Fees. The Client shall pay a consideration of 12,00,000.00 per year, invoiced quarterly.",
    "3. Confidentiality. Each party shall keep all confidential information of the other party secret.",
    "4. Term and Termination. Either party may terminate this agreement with 60 days written notice.",
    "5. Governing Law. This agreement shall be governed by the laws of India. Disputes go to arbitration in Ahmedabad.",
    "IN WITNESS WHEREOF the parties have signed this agreement.",
]:
    doc.add_paragraph(p)
table = doc.add_table(rows=2, cols=2)
table.rows[0].cells[0].text, table.rows[0].cells[1].text = "For the Client", "For the Provider"
table.rows[1].cells[0].text, table.rows[1].cells[1].text = "Signature: R. Mehta", "Signature: A. Shah"
doc.save(OUT / "service_agreement.docx")

scan("nda_scan.png", [
    "MUTUAL NON-DISCLOSURE AGREEMENT",
    "",
    "This Agreement is made on 05/11/2026 between",
    "Northwind Logistics LLP and Orbit Realty Ltd",
    "(hereinafter referred to as the Parties).",
    "",
    "1. Confidential information shared under this",
    "   agreement shall not be disclosed to third parties.",
    "2. Term: this agreement remains in force for a",
    "   period of 36 months from the effective date.",
    "3. Governing law: the laws of India.",
    "",
    "Contact: legal@orbitrealty.example",
], angle=-1.4, seed=3)

pdf("medical_report.pdf", [
    "# SUNRISE MULTISPECIALITY HOSPITAL - DISCHARGE SUMMARY",
    "Patient Name: Ravi Kumar Patel",
    "Age: 46        Sex: Male",
    "Admission Date: 03/11/2026      Discharge Date: 08/11/2026",
    "Consultant: Dr. Meera Iyer (Cardiology)",
    "Diagnosis: Acute coronary syndrome, treated with angioplasty",
    "",
    "Clinical history: chest pain and breathlessness for 2 days.",
    "Lab report: Hemoglobin 13.2 g/dl, Troponin I elevated, LDL 168 mg/dl.",
    "Blood pressure at discharge 128/82 mmHg.",
    "Prescription: Aspirin 75 mg OD, Atorvastatin 40 mg HS, Clopidogrel 75 mg OD.",
    "Follow up after 2 weeks in cardiology OPD.",
    "Patient contact: +91 99090 12345",
])

(OUT / "insurance_claim.txt").write_text("""HEALTH INSURANCE CLAIM FORM
Policy Number: HLT/2026/004417
Claim Number: CLM-88231
Insured Name: Ravi Kumar Patel
Policy Holder: Ravi Kumar Patel
Date of Admission: 03/11/2026
Hospital: Sunrise Multispeciality Hospital (cashless, TPA: MediAssist)
Nature of claim: Hospitalisation - cardiac procedure
Sum Insured: 5,00,000.00
Claim Amount: 3,42,500.00
PAN: ABCPP1234K
Aadhaar: 4821 7730 1955
Email: ravi.patel@mail.example
""")

(OUT / "fir_report.txt").write_text("""FIRST INFORMATION REPORT
FIR No: 0412/2026
Police Station: Navrangpura, Ahmedabad
Date of report: 02/11/2026
Complainant: Suresh Rao
Accused: Unknown
Sections: 279, 337 IPC
The complainant stated that on 01/11/2026 at about 21:30 a speeding vehicle hit his scooter near Commerce Six Roads.
The injured person, Ravi Kumar Patel, was taken to Sunrise Multispeciality Hospital by a witness.
The vehicle number could not be noted. Investigation is in progress.
""")
print("samples written to", OUT)

# A resubmitted copy of the Acme invoice (same number, same vendor) -> duplicate-payment check.
(OUT / "invoice_acme_resubmitted.txt").write_text("""TAX INVOICE (COPY)
Invoice No: INV-2026-0142
Invoice Date: 14/11/2026
Due Date: 14/12/2026
Vendor: Acme Analytics Pvt Ltd
Bill To: Northwind Logistics LLP
GSTIN: 27AAPFU0939F1ZV
Document AI platform licence          1      40,000.00   40,000.00
Implementation & training (hours)    20         500.00   10,000.00
Subtotal: 50,000.00
GST (18%): 9,000.00
Total Amount: 59,000.00
Payment terms net 30.
""")

# Hindi-language police complaint (scanned) -> multilingual OCR.
hfont = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf", 30)
lfont = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
hlines = [  # (devanagari part, latin part) - the Devanagari font has no Latin glyphs
    ("प्रथम सूचना रिपोर्ट", ""),
    ("", "FIR No: 0518/2026"),
    ("", "Police Station: Maninagar, Ahmedabad"),
    ("", "Date: 04/11/2026"),
    ("शिकायतकर्ता: ", "Ravi Kumar Patel"),
    ("घटना: मोबाइल फोन चोरी हो गया है।", ""),
    ("आरोपी: अज्ञात व्यक्ति", ""),
    ("", "Sections: 379 IPC"),
]
img = Image.new("L", (1240, 60 + 52 * len(hlines)), 250)
d = ImageDraw.Draw(img)
for i, (hi, en) in enumerate(hlines):
    x = 50
    if hi:
        d.text((x, 30 + 52 * i), hi, fill=20, font=hfont)
        x += int(d.textlength(hi, font=hfont)) + 6
    if en:
        d.text((x, 36 + 52 * i), en, fill=20, font=lfont)
img.rotate(0.8, expand=True, fillcolor=250, resample=Image.BICUBIC).save(OUT / "hindi_fir_scan.png")
print("extra samples written")


# ---- Evidence photo: ID proof shot on a phone (EXIF + GPS), one field edited afterwards ----
def evidence_photo(name="id_proof_photo.jpg"):
    import io
    from fractions import Fraction

    rng = np.random.default_rng(7)
    w, h = 1600, 1150
    yy, xx = np.mgrid[0:h, 0:w]
    grain = (np.sin(xx / 9.0 + np.sin(yy / 47.0) * 3) * 12).astype(np.float32)
    base = np.stack([110 + grain, 78 + grain * 0.8, 52 + grain * 0.6], axis=-1)
    base += (1 - yy / h)[..., None] * 25
    base += rng.normal(0, 6, base.shape)
    desk = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))
    head = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 38)
    body = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 36)

    def compose(dob):
        card = Image.new("RGB", (1120, 700), (246, 244, 236))
        d = ImageDraw.Draw(card)
        d.rectangle([0, 0, 1120, 90], fill=(222, 120, 40))
        d.text((30, 22), "IDENTITY PROOF - RESIDENT CARD", font=head, fill=(255, 255, 255))
        d.rectangle([30, 130, 260, 400], outline=(90, 90, 90), width=3, fill=(205, 210, 215))
        d.ellipse([95, 170, 195, 270], fill=(150, 155, 160))
        d.rectangle([75, 280, 215, 390], fill=(150, 155, 160))
        lines = ["Name: Rahul Mehta", f"DOB: {dob}", "Gender: Male", "Aadhaar: 4821 7730 1955",
                 "Mobile: +91 98765 43210", "Address: 12 Navrangpura, Ahmedabad"]
        for i, line in enumerate(lines):
            d.text((300, 135 + i * 72), line, font=body, fill=(25, 25, 25))
        card = card.rotate(-1.5, expand=True, fillcolor=(0, 0, 0), resample=Image.BICUBIC)
        img = desk.copy()
        img.paste(card, (230, 200), Image.fromarray((np.array(card).sum(axis=2) > 0).astype(np.uint8) * 255))
        return img

    original, edited = compose("14/03/1991"), compose("14/03/1981")
    buf = io.BytesIO()
    original.save(buf, "JPEG", quality=70)  # the phone camera's JPEG
    shot = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    # The later edit: the changed DOB region is pasted from an uncompressed source (what ELA catches).
    diff = np.abs(np.asarray(original, np.int16) - np.asarray(edited, np.int16)).sum(axis=2) > 0
    ys, xs = np.where(diff)
    box = (int(xs.min()) - 40, int(ys.min()) - 12, int(xs.max()) + 40, int(ys.max()) + 12)
    shot.paste(edited.crop(box), box[:2])

    exif = Image.Exif()
    exif[271] = "samsung"
    exif[272] = "Galaxy S24"
    exif[305] = "Snapseed 2.21"
    exif[306] = "2026:11:28 19:42:10"
    exif[0x8769] = {36867: "2026:11:28 19:42:10"}
    dms = lambda v: (Fraction(int(v)), Fraction(int(v * 60 % 60)), Fraction(round(v * 3600 % 60 * 100), 100))  # noqa: E731
    exif[0x8825] = {1: "N", 2: dms(23.0225), 3: "E", 4: dms(72.5714)}
    shot.save(OUT / name, "JPEG", quality=92, exif=exif)
    print("wrote", name)


# ---- Voice statement (synthetic voice via espeak-ng, encoded as Ogg/Opus) ----
def voice_statement(name="victim_statement.ogg"):
    import shutil
    import subprocess
    import tempfile

    import av

    if not shutil.which("espeak-ng"):
        print("skip", name, "(install espeak-ng)")
        return
    with tempfile.TemporaryDirectory() as tmp:
        wav = f"{tmp}/s.wav"
        subprocess.run(["espeak-ng", "-v", "en-us", "-s", "125", "-g", "4", "-w", wav,
                        "This is a statement from Rahul Mehta about the stolen phone. My mobile number is plus nine one, "
                        "nine eight seven six five, four three two one zero. The phone was taken on twenty eighth "
                        "November near the bus stand."], check=True)
        src, out = av.open(wav), av.open(str(OUT / name), "w")
        stream = out.add_stream("libopus", rate=48000)
        stream.bit_rate, stream.layout = 24000, "mono"
        resampler = av.AudioResampler(format="s16", layout="mono", rate=48000)
        for frame in src.decode(audio=0):
            for f in resampler.resample(frame):
                for packet in stream.encode(f):
                    out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)
        out.close()
    print("wrote", name)


if __name__ == "__main__":
    evidence_photo()
    voice_statement()
