"""The certificate of port 8002: made once, kept in the settings table, the private key encrypted."""
import logging
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app import db

log = logging.getLogger(__name__)


def _usable(cert_pem: str, key_pem: str) -> bool:
    try:
        x509.load_pem_x509_certificate(cert_pem.encode())
        serialization.load_pem_private_key(key_pem.encode(), None)
        return True
    except (ValueError, TypeError):
        return False


def _make() -> tuple[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "tha")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=365 * 20))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("tha")]), critical=False)
        .sign(key, hashes.SHA256())
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM).decode()
    key_pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    return cert_pem, key_pem


async def server_certificate() -> tuple[str, str] | None:
    try:
        db._fernet()  # the private key is stored encrypted: without SECRET_KEY nothing can be read or saved
    except ValueError:
        log.warning("SECRET_KEY is needed to connect computers: port 8002 stays closed")
        return None
    stored = await db.get_settings(["computer_tls_cert", "computer_tls_key"])
    cert_pem, key_pem = stored["computer_tls_cert"] or "", stored["computer_tls_key"] or ""
    if _usable(cert_pem, key_pem):
        return cert_pem, key_pem
    cert_pem, key_pem = _make()
    await db.save_settings({"computer_tls_cert": cert_pem, "computer_tls_key": key_pem})
    log.info("made a new certificate for the computers")
    return cert_pem, key_pem


def der(cert_pem: str) -> bytes:
    return x509.load_pem_x509_certificate(cert_pem.encode()).public_bytes(serialization.Encoding.DER)
