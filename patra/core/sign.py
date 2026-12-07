"""Signatures: place a drawn/typed/image signature, create a personal digital ID,
apply certificate-based digital signatures, and verify signatures."""
from __future__ import annotations

import datetime
import io
from dataclasses import dataclass

import pymupdf


# ---------- Visible (ink) signatures ----------

def place_signature_image(page: pymupdf.Page, rect: pymupdf.Rect, png_bytes: bytes) -> None:
    page.insert_image(rect, stream=png_bytes, keep_proportion=True, overlay=True)


def typed_signature_png(name: str, height_px: int = 160) -> bytes:
    """Render a typed name as a signature-style image (italic serif)."""
    fontsize = height_px * 0.55
    width = pymupdf.get_text_length(name, fontname="tiit", fontsize=fontsize) + fontsize
    doc = pymupdf.open()
    page = doc.new_page(width=width, height=height_px)
    page.insert_text((fontsize / 2, height_px * 0.68), name, fontsize=fontsize, fontname="tiit",
                     color=(0.05, 0.12, 0.45))
    page.draw_line((fontsize / 3, height_px * 0.8), (width - fontsize / 3, height_px * 0.8),
                   color=(0.6, 0.6, 0.6), width=0.8)
    pix = page.get_pixmap(dpi=144, alpha=True)
    return pix.tobytes("png")


# ---------- Digital IDs and certificate signatures (pyHanko) ----------

def create_digital_id(name: str, email: str, organization: str, password: str, out_path: str,
                      years: int = 5) -> None:
    """Create a self-signed digital ID (.pfx). Anyone can verify the document hasn't changed since
    signing; other people's apps show it as 'identity not verified' unless they choose to trust it.
    For signatures trusted automatically everywhere, buy a certificate from an Adobe Approved
    Trust List provider and use that .pfx instead."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    if not password:
        raise ValueError("A password is required to protect your digital ID.")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    attrs = [x509.NameAttribute(NameOID.COMMON_NAME, name)]
    if organization:
        attrs.append(x509.NameAttribute(NameOID.ORGANIZATION_NAME, organization))
    if email:
        attrs.append(x509.NameAttribute(NameOID.EMAIL_ADDRESS, email))
    subject = x509.Name(attrs)
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=365 * years))
        .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=True, key_encipherment=False,
                                     data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                     crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.EMAIL_PROTECTION]), critical=False)
        .sign(key, hashes.SHA256())
    )
    data = pkcs12.serialize_key_and_certificates(
        name.encode(), key, cert, None, serialization.BestAvailableEncryption(password.encode()))
    with open(out_path, "wb") as f:
        f.write(data)


def digital_sign(pdf_bytes: bytes, pfx_path: str, password: str, out_path: str, page: int = 0,
                 rect: tuple[float, float, float, float] | None = None, reason: str = "",
                 location: str = "", contact: str = "", field_name: str | None = None) -> str:
    """Apply a certificate-based digital signature. rect is in PyMuPDF coordinates (top-left origin);
    None makes an invisible signature. Returns the signature field name."""
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import fields, signers
    from pyhanko.sign.fields import SigFieldSpec

    signer = signers.SimpleSigner.load_pkcs12(pfx_file=pfx_path, passphrase=password.encode() if password else None)
    if signer is None:
        raise ValueError("Couldn't open the digital ID. Check the file and password.")
    # pyHanko can't append to an encrypted or broken file; normalise through PyMuPDF first.
    src = pymupdf.open("pdf", pdf_bytes)
    if src.needs_pass or src.is_encrypted:
        raise ValueError("Remove the password before signing.")
    existing = {w.field_name for p in src for w in p.widgets()}
    field_name = field_name or next(f"Signature{i}" for i in range(1, 999) if f"Signature{i}" not in existing)
    page_height = src[page].mediabox.height
    clean = io.BytesIO(src.tobytes(garbage=1))
    w = IncrementalPdfFileWriter(clean)
    box = None
    if rect:
        x0, y0, x1, y1 = rect
        box = (int(x0), int(page_height - y1), int(x1), int(page_height - y0))  # PDF coords: bottom-left origin
    fields.append_signature_field(w, SigFieldSpec(sig_field_name=field_name, on_page=page, box=box))
    meta = signers.PdfSignatureMetadata(field_name=field_name, reason=reason or None,
                                        location=location or None, contact_info=contact or None)
    with open(out_path, "wb") as out:
        signers.sign_pdf(w, meta, signer=signer, output=out)
    return field_name


@dataclass
class SignatureStatus:
    field: str
    signer: str
    signed_at: str
    intact: bool          # document not changed since this signature
    valid: bool           # cryptographically valid
    trusted: bool         # signer's certificate chains to a trusted root
    covers_whole_document: bool
    summary: str


def verify_signatures(pdf_path: str, extra_trust_pfx: str | None = None) -> list[SignatureStatus]:
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.validation import validate_pdf_signature
    from pyhanko_certvalidator import ValidationContext
    import logging

    # A self-made ID is expected to be untrusted; don't print pyHanko's stack trace about it.
    logging.getLogger("pyhanko").setLevel(logging.CRITICAL)
    logging.getLogger("pyhanko_certvalidator").setLevel(logging.CRITICAL)
    results = []
    with open(pdf_path, "rb") as f:
        r = PdfFileReader(f)
        vc = ValidationContext(allow_fetching=False)
        for sig in r.embedded_signatures:
            try:
                st = validate_pdf_signature(sig, vc)
                signer = st.signing_cert.subject.human_friendly if st.signing_cert else "Unknown"
                when = str(st.signer_reported_dt or "")
                whole = st.coverage.name == "ENTIRE_FILE" if st.coverage else False
                if not st.intact or not st.valid:
                    summary = "INVALID: the document was changed after it was signed, or the signature is broken."
                elif st.trusted:
                    summary = "Valid and trusted."
                else:
                    summary = ("Valid: the document hasn't changed since it was signed. The signer's identity "
                               "isn't verified by a trusted authority (normal for a self-made digital ID).")
                if st.intact and st.valid and not whole:
                    summary += " Note: the document was modified after this signature (e.g. later signatures)."
                results.append(SignatureStatus(sig.field_name, signer, when, st.intact, st.valid, st.trusted,
                                               whole, summary))
            except Exception as exc:  # noqa: BLE001
                results.append(SignatureStatus(sig.field_name, "Unknown", "", False, False, False, False,
                                               f"Couldn't check this signature: {exc}"))
    return results
