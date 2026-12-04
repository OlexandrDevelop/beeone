# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KEP signing through the IIT EUSignCP provider (ZVT-029, step A3).

Single source of truth: docs/звітність/подання-звітності.md

The EUSign library itself is injected as a provider object (status / sign /
verify). This module checks the certificate before any signature is made and
makes sure secrets (passwords, private keys) never reach messages, tracebacks
or the journal. Legal force of the KEP and the current CA list are production
gates outside this module.
"""

import datetime
import hashlib
import re

try:
    import frappe
    from frappe import _

    _BaseError = frappe.ValidationError
except (ImportError, ModuleNotFoundError):
    frappe = None
    _ = lambda msg, *args, **kwargs: msg
    _BaseError = ValueError

SIGN_LEVELS = ("CAdES-BES", "CAdES-T")
REDACTED = "***"

_SECRET_KEYS = re.compile(
    r"(password|passwd|pwd|secret|private[_ -]?key|token|пароль)(\s*[=:]\s*|['\"]?\s*:\s*['\"]?)([^\s,;'\"}]+)",
    re.IGNORECASE,
)


class EUSignError(_BaseError):
    """No signature is created. The message never carries a secret."""


def redact(text, *secrets):
    """Remove known secret values and `password=...` style pairs from a text."""
    text = "" if text is None else str(text)
    for secret in secrets:
        if secret:
            text = text.replace(str(secret), REDACTED)
    return _SECRET_KEYS.sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}", text)


def xml_hash(data):
    """SHA-256 hex of the exact bytes that are signed and sent."""
    return hashlib.sha256(data).hexdigest()


def _as_date(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    return datetime.date.fromisoformat(str(value)[:10])


def check_library(provider):
    """`eusign_status`: the library must be available on the server."""
    try:
        available = bool(provider.status())
    except Exception as exc:  # provider failures are reported, never leaked raw
        raise EUSignError(_("Бібліотека EUSign недоступна: {0}").format(type(exc).__name__))
    if not available:
        raise EUSignError(_("Бібліотека EUSign недоступна на сервері"))


def check_certificate(cert, organization_code, on_date=None, signer_code=None, trusted_cas=None):
    """Validate a certificate description before signing.

    `cert` keys: code (EDRPOU/RNOKPP), valid_from, valid_to, ca, subject.
    The code must equal the organization code (or the signer code for forms
    signed by the individual). Raises EUSignError; nothing is signed then.
    """
    if not cert:
        raise EUSignError(_("Ключ не завантажено"))
    day = _as_date(on_date or datetime.date.today())
    if not cert.get("valid_from") or not cert.get("valid_to"):
        raise EUSignError(_("Термін дії сертифіката невідомий"))
    if not (_as_date(cert["valid_from"]) <= day <= _as_date(cert["valid_to"])):
        raise EUSignError(_("Сертифікат не чинний на {0}").format(day.isoformat()))
    if trusted_cas is not None and cert.get("ca") not in trusted_cas:
        raise EUSignError(_("Невідомий ЦСК сертифіката"))
    expected = {str(c).strip() for c in (organization_code, signer_code) if c}
    code = str(cert.get("code") or "").strip()
    if not expected:
        raise EUSignError(_("Не задано код організації для перевірки сертифіката"))
    if code not in expected:
        raise EUSignError(_("Код у сертифікаті не збігається з кодом організації"))


def sign_xml(provider, key, xml_bytes, cert, organization_code, level="CAdES-T",
             password=None, on_date=None, signer_code=None, trusted_cas=None):
    """Sign windows-1251 XML bytes. Returns a dict for the signed journal.

    Order: library -> certificate -> sign. Any provider error is converted to
    EUSignError with a redacted message and without the original traceback.
    """
    if level not in SIGN_LEVELS:
        raise EUSignError(_("Невідомий рівень підпису {0}").format(level))
    if not isinstance(xml_bytes, (bytes, bytearray)) or not xml_bytes:
        raise EUSignError(_("Немає XML для підпису"))
    check_library(provider)
    check_certificate(cert, organization_code, on_date, signer_code, trusted_cas)
    try:
        signature = provider.sign(key, bytes(xml_bytes), level)
    except Exception as exc:
        # `from None`: the original traceback may contain the key password.
        raise EUSignError(
            _("Підпис не створено: {0}").format(redact(f"{type(exc).__name__}: {exc}", password))
        ) from None
    if not signature:
        raise EUSignError(_("Підпис не створено"))
    return {
        "xml": bytes(xml_bytes),
        "xml_hash": xml_hash(xml_bytes),
        "signature": signature,
        "signer": cert.get("subject") or cert.get("code"),
        "signer_code": cert.get("code"),
        "ca": cert.get("ca"),
        "level": level,
    }


def verify_signature(provider, signed_data, signature=None):
    """Verify a signature and certificate chain; returns the provider's info dict
    (signer_code, ca, trusted, chain_valid, data) or raises EUSignError."""
    try:
        info = provider.verify(signed_data, signature)
    except Exception as exc:
        raise EUSignError(_("Підпис не перевірено: {0}").format(redact(type(exc).__name__))) from None
    if not info or not info.get("chain_valid"):
        raise EUSignError(_("Підпис або ланцюг сертифікатів недійсні"))
    return info
