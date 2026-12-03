"""Certificate codes, the PDF (with a QR code to the public verify page) and the LinkedIn link.

Wording rule: always "Online Project Training Program". Never claim AICTE or government
approval, a job, or a placement.
"""

import io
import secrets
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlencode

import qrcode
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app.config import get_settings

PROGRAM_WORDING = "Online Project Training Program"
DISCLAIMER = (
    "This certificate confirms completion of a project-based training program. "
    "It is not a job offer, a placement, or a government-approved qualification."
)
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I to avoid misreading
TRACK_CODES = {
    "full-stack-web": "WEB", "python": "PY", "data-science-ml": "DS", "devops-cloud": "DO",
    "generative-ai": "AI", "cybersecurity": "SEC", "data-analytics-sql": "DA",
}


def new_code(track_slug: str) -> str:
    prefix = TRACK_CODES.get(track_slug, "GEN")
    return f"IF-{prefix}-" + "".join(secrets.choice(_ALPHABET) for _ in range(8))


def verify_url(code: str) -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/verify/{code}"


def linkedin_add_url(code: str, track_title: str, issued: date) -> str:
    params = {
        "startTask": "CERTIFICATION_NAME",
        "name": f"{track_title} – {PROGRAM_WORDING}",
        "organizationName": get_settings().app_name,
        "issueYear": issued.year,
        "issueMonth": issued.month,
        "certUrl": verify_url(code),
        "certId": code,
    }
    return "https://www.linkedin.com/profile/add?" + urlencode(params)


@dataclass
class CertificateInfo:
    code: str
    student_name: str
    track_title: str
    months: int
    start_date: date | None
    issued_on: date


def _qr_png(data: str) -> ImageReader:
    img = qrcode.make(data, box_size=8, border=1)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return ImageReader(buf)


def render_pdf(info: CertificateInfo) -> bytes:
    ink, accent, muted = HexColor("#1F2937"), HexColor("#F97316"), HexColor("#4B5563")
    buf = io.BytesIO()
    width, height = landscape(A4)
    c = canvas.Canvas(buf, pagesize=(width, height), pageCompression=0)
    c.setTitle(f"{info.student_name} – {info.track_title} certificate")
    c.setAuthor(get_settings().app_name)

    c.setFillColor(accent)
    c.rect(0, height - 14, width, 14, stroke=0, fill=1)
    c.setFillColor(ink)
    c.setFont("Helvetica-Bold", 22)
    c.drawCentredString(width / 2, height - 70, get_settings().app_name)
    c.setFont("Helvetica-Bold", 13)
    c.setFillColor(HexColor("#9A3412"))
    c.drawCentredString(width / 2, height - 100, "CERTIFICATE OF COMPLETION")

    c.setFillColor(muted)
    c.setFont("Helvetica", 13)
    c.drawCentredString(width / 2, height - 150, "This certifies that")
    c.setFillColor(ink)
    c.setFont("Helvetica-Bold", 30)
    c.drawCentredString(width / 2, height - 195, info.student_name)
    c.setFont("Helvetica", 14)
    c.setFillColor(HexColor("#374151"))
    c.drawCentredString(width / 2, height - 235, f"has completed the {info.track_title}")
    c.drawCentredString(width / 2, height - 257, f"{PROGRAM_WORDING} ({info.months} months)")
    period = info.issued_on.strftime("%b %Y")
    if info.start_date:
        period = f"{info.start_date.strftime('%b %Y')} – {period}"
    c.setFillColor(muted)
    c.setFont("Helvetica", 12)
    c.drawCentredString(width / 2, height - 285, period)

    qr_size = 110
    c.drawImage(_qr_png(verify_url(info.code)), 70, 70, qr_size, qr_size)
    c.setFillColor(muted)
    c.setFont("Helvetica", 10)
    c.drawString(195, 150, "Certificate ID")
    c.setFillColor(ink)
    c.setFont("Courier-Bold", 14)
    c.drawString(195, 132, info.code)
    c.setFillColor(muted)
    c.setFont("Helvetica", 10)
    c.drawString(195, 112, f"Verify: {verify_url(info.code)}")
    c.drawString(195, 96, f"Issued on {info.issued_on.strftime('%d %b %Y')}")

    c.setFont("Helvetica-Oblique", 9)
    c.drawCentredString(width / 2, 38, DISCLAIMER)
    c.showPage()
    c.save()
    return buf.getvalue()
