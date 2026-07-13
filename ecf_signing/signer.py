"""
Firma XMLDSIG enveloped de documentos e-CF según la DGII.

Estructura confirmada contra test.xml del repo victors1681/dgii-ecf y el
exe de la App Firma Digital de la DGII:

  <Signature xmlns="http://www.w3.org/2000/09/xmldsig#">
    <SignedInfo>
      <CanonicalizationMethod Algorithm="...c14n-20010315"/>
      <SignatureMethod Algorithm="...rsa-sha256"/>
      <Reference URI="">
        <Transforms>
          <Transform Algorithm="...enveloped-signature"/>
        </Transforms>
        <DigestMethod Algorithm="...sha256"/>
        <DigestValue>...</DigestValue>
      </Reference>
    </SignedInfo>
    <SignatureValue>...</SignatureValue>
    <KeyInfo><X509Data><X509Certificate>...</X509Certificate></X509Data></KeyInfo>
  </Signature>

El DigestValue se calcula usando C14N 1.0 (write_c14n) que canoniza el
XML incluyendo orden alfabético de xmlns y forma expandida de elementos
vacíos, consistente con lo que libxmlsec1 usa durante la verificación.
"""
import base64
import hashlib
from datetime import datetime, timezone
from lxml import etree
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from .certificate_loader import load_p12
from .exceptions import InvalidXMLError

NS_DSIG = "http://www.w3.org/2000/09/xmldsig#"
C14N_ALG = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
SIG_ALG = "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
DIGEST_ALG = "http://www.w3.org/2001/04/xmlenc#sha256"
ENVELOPED_TRANSFORM = "http://www.w3.org/2000/09/xmldsig#enveloped-signature"


def sign_ecf(
    xml_bytes: bytes,
    p12_bytes: bytes,
    password: str,
    *,
    inject_fecha_hora_firma: bool = True,
) -> bytes:
    """
    Firma un XML de e-CF sin firmar.

    Args:
        xml_bytes: XML de e-CF sin firmar, en bytes.
        p12_bytes: Contenido del archivo .p12.
        password:  Contraseña del .p12 (nunca se loguea ni aparece en errores).
        inject_fecha_hora_firma: Si True (default), inyecta <FechaHoraFirma>
            si no existe. Poner en False para firmar XMLs que no lo requieren
            (ej: semilla de autenticación).

    Returns:
        XML firmado en bytes (UTF-8, con XML declaration).

    Raises:
        InvalidXMLError: Si xml_bytes no es XML válido.
        InvalidCertificatePasswordError: Si la contraseña es incorrecta.
        ExpiredCertificateError: Si el certificado está vencido.
    """
    root = _parse_xml(xml_bytes)
    key_pem, cert_pem = load_p12(p12_bytes, password)

    if inject_fecha_hora_firma:
        _ensure_fecha_hora_firma(root)

    # 1. Calcular DigestValue sobre el XML canonicalizado (C14N 1.0)
    digest_value = _compute_digest(root)

    # 2. Construir <SignedInfo> y calcular SignatureValue
    signed_info_el = _build_signed_info(digest_value)
    sig_value = _compute_signature(signed_info_el, key_pem)

    # 3. Extraer X509Certificate en base64 del PEM
    cert_b64 = _cert_pem_to_b64(cert_pem)

    # 4. Ensamblar <Signature> y anexarlo al root
    signature_el = _build_signature_element(signed_info_el, sig_value, cert_b64)
    root.append(signature_el)

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------

def _parse_xml(xml_bytes: bytes) -> etree._Element:
    try:
        return etree.fromstring(xml_bytes)
    except etree.XMLSyntaxError as exc:
        raise InvalidXMLError(f"XML de entrada inválido: {exc}") from exc


def _ensure_fecha_hora_firma(root: etree._Element) -> None:
    """Inserta <FechaHoraFirma> si no existe, justo antes del cierre del root."""
    if root.find("FechaHoraFirma") is None:
        from datetime import timedelta
        tz_rd = timezone(timedelta(hours=-4))
        el = etree.SubElement(root, "FechaHoraFirma")
        el.text = datetime.now(tz_rd).strftime("%d-%m-%Y %H:%M:%S")


def _compute_digest(root: etree._Element) -> str:
    from io import BytesIO
    buf = BytesIO()
    etree.ElementTree(root).write_c14n(buf)
    c14n_bytes = buf.getvalue()
    digest = hashlib.sha256(c14n_bytes).digest()
    return base64.b64encode(digest).decode()


def _build_signed_info(digest_value: str) -> etree._Element:
    si = etree.Element(f"{{{NS_DSIG}}}SignedInfo")

    cm = etree.SubElement(si, f"{{{NS_DSIG}}}CanonicalizationMethod")
    cm.set("Algorithm", C14N_ALG)

    sm = etree.SubElement(si, f"{{{NS_DSIG}}}SignatureMethod")
    sm.set("Algorithm", SIG_ALG)

    ref = etree.SubElement(si, f"{{{NS_DSIG}}}Reference")
    ref.set("URI", "")

    transforms = etree.SubElement(ref, f"{{{NS_DSIG}}}Transforms")
    t = etree.SubElement(transforms, f"{{{NS_DSIG}}}Transform")
    t.set("Algorithm", ENVELOPED_TRANSFORM)

    dm = etree.SubElement(ref, f"{{{NS_DSIG}}}DigestMethod")
    dm.set("Algorithm", DIGEST_ALG)

    dv = etree.SubElement(ref, f"{{{NS_DSIG}}}DigestValue")
    dv.text = digest_value

    return si


def _compute_signature(signed_info_el: etree._Element, key_pem: bytes) -> str:
    from io import BytesIO
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    tmp_doc = etree.ElementTree(signed_info_el)
    buf = BytesIO()
    tmp_doc.write_c14n(buf)
    c14n_bytes = buf.getvalue()

    private_key = load_pem_private_key(key_pem, password=None)
    sig_bytes = private_key.sign(c14n_bytes, padding.PKCS1v15(), hashes.SHA256())
    return base64.b64encode(sig_bytes).decode()


def _cert_pem_to_b64(cert_pem: bytes) -> str:
    lines = cert_pem.decode().strip().splitlines()
    body = "".join(l for l in lines if not l.startswith("-----"))
    return body


def _build_signature_element(
    signed_info_el: etree._Element, sig_value: str, cert_b64: str
) -> etree._Element:
    sig = etree.Element(f"{{{NS_DSIG}}}Signature")
    sig.append(signed_info_el)

    sv = etree.SubElement(sig, f"{{{NS_DSIG}}}SignatureValue")
    sv.text = sig_value

    ki = etree.SubElement(sig, f"{{{NS_DSIG}}}KeyInfo")
    x509data = etree.SubElement(ki, f"{{{NS_DSIG}}}X509Data")
    x509cert = etree.SubElement(x509data, f"{{{NS_DSIG}}}X509Certificate")
    x509cert.text = cert_b64

    return sig
