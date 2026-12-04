# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""КЕП on the server: the client of the signing service `hivefirm-sign` (services/sign, ДСТУ 4145 by jkurwa).

Single source of truth: docs/інтеграції/підпис-кеп.md.

The service holds no key: every call brings the key container of the Reporting Setting (Key-6.dat, .jks, .pfx), its
password and the certificates, and the service forgets them after the answer. The address and the token of the service
are in the site config (`hivefirm_sign_url`, `hivefirm_sign_token`); the service is on the internal network of the stack.

- `DstuServerSignature` is the platform `SignatureProvider` `dstu_server` (hooks `beeone_signature_providers`) and also the
  provider of `eusign.sign_xml` (status / sign / verify);
- `kep_key(setting)` reads the key of a Reporting Setting (`KepKey`: data, password, certificates).
"""

import base64

import frappe
from frappe import _

from frappe.beeone.providers.signature import ProviderKey, SignatureError, SignatureProvider

DEFAULT_URL = "http://hivefirm-sign:8790"
TIMEOUT_SECONDS = 60
NAME = "dstu_server"
# CAdES-T: the signature time stamp of the ЦСК (ПРРО and the reports); CAdES-BES: none
TSP_BY_LEVEL = {"CAdES-T": "signature", "cades_t": "signature", "CAdES-BES": None, "cades_bes": None, None: "signature"}


class KepKey(ProviderKey):
    """The key container, its password and the certificates (DER) for one call. Printing it shows no secret."""

    __slots__ = ("certs",)

    def __init__(self, data: bytes, password: str | None = None, certs=()):
        super().__init__(data, password)
        self.certs = [cert for cert in certs if cert]


def _b64(data) -> str:
    return base64.b64encode(bytes(data)).decode("ascii")


def _unb64(text) -> bytes:
    return base64.b64decode(text) if text else b""


def service_url() -> str:
    return (frappe.conf.get("hivefirm_sign_url") or DEFAULT_URL).rstrip("/")


def _token() -> str:
    token = frappe.conf.get("hivefirm_sign_token")
    if not token:
        raise SignatureError(_("Сервіс підпису КЕП не налаштовано (hivefirm_sign_token)"))
    return token


def call(route: str, payload: dict, timeout: int = TIMEOUT_SECONDS) -> dict:
    """POST to the service. The key and the password are never put into an error message."""
    import requests

    try:
        response = requests.post(
            f"{service_url()}{route}", json=payload, headers={"X-Sign-Token": _token()}, timeout=timeout
        )
    except requests.RequestException as exc:
        raise SignatureError(_("Сервіс підпису КЕП недоступний: {0}").format(type(exc).__name__)) from None
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.status_code != 200:
        raise SignatureError(str(body.get("error") or _("Сервіс підпису КЕП відповів кодом {0}").format(response.status_code)))
    return body


def _key_payload(key: KepKey) -> dict:
    if not key or not key.data:
        raise SignatureError(_("Ключ не завантажено"))
    return {"key": _b64(key.data), "password": key.password or "", "certs": [_b64(cert) for cert in getattr(key, "certs", [])]}


def key_info(key: KepKey) -> list[dict]:
    """The certificates of the key: subject, edrpou, drfo, issuer, valid_from / valid_to, usage, der (base64)."""
    return call("/key-info", _key_payload(key)).get("certificates") or []


def envelope(key: KepKey, data: bytes, file_name: str, edrpou: str, recipient_cert: bytes, tsp="signature") -> bytes:
    """The transport container of ДПС: sign → encrypt for the certificate of ДПС → sign, with the transport header."""
    payload = {
        **_key_payload(key), "data": _b64(data), "filename": file_name, "edrpou": edrpou,
        "recipient_cert": _b64(recipient_cert), "tsp": tsp,
    }
    return _unb64(call("/envelope", payload).get("container"))


def unwrap(data: bytes, key: KepKey | None = None) -> dict:
    """{content: bytes, steps: [...]} of a signed (and encrypted) answer of ДПС; the key decrypts an encrypted one."""
    payload = {"data": _b64(data)}
    if key is not None and key.data:
        payload.update(_key_payload(key))
    body = call("/unwrap", payload)
    return {"content": _unb64(body.get("content")), "steps": body.get("steps") or [], "error": body.get("error")}


def _signer(steps) -> dict:
    for step in steps:
        if step.get("signed") and step.get("signer"):
            return step["signer"]
    return {}


class DstuServerSignature(SignatureProvider):
    """КЕП ДСТУ 4145 through the signing service. `sign` gives an attached CAdES (the data inside)."""

    name = NAME

    def status(self) -> bool:
        import requests

        try:
            return bool(requests.get(f"{service_url()}/health", timeout=10).json().get("ok"))
        except Exception:
            return False

    def sign(self, key: ProviderKey, data: bytes, level: str | None = None) -> bytes:
        payload = {**_key_payload(key), "data": _b64(data), "tsp": TSP_BY_LEVEL.get(level, "signature")}
        return _unb64(call("/sign", payload).get("signed"))

    def verify(self, signature: bytes, detached=None):
        """Platform contract: (data, signer). With `detached` (the eusign contract) a dict for `eusign.verify_signature`."""
        opened = unwrap(signature)
        signer = _signer(opened["steps"])
        if opened.get("error") or not signer:
            raise SignatureError(_("Підпис недійсний: {0}").format(opened.get("error") or "—"))
        if detached is not None or not isinstance(signature, (bytes, bytearray)):
            return self._eusign_info(opened, signer)
        return opened["content"], {**signer, "time": self._time(opened["steps"])}

    def signer_info(self, signature: bytes) -> dict:
        return _signer(unwrap(signature)["steps"])

    @staticmethod
    def _time(steps):
        for step in steps:
            if step.get("signed"):
                return step.get("signature_time") or step.get("signing_time")
        return None

    @staticmethod
    def _eusign_info(opened, signer) -> dict:
        import hashlib

        steps = [step for step in opened["steps"] if step.get("signed")]
        return {
            "signer_code": signer.get("edrpou") or signer.get("drfo"),
            "ca": signer.get("issuer"),
            # no list of the ЦСК is loaded into the service: the chain is the certificate of the signer
            "trusted": all(not step.get("error") for step in steps),
            "chain_valid": bool(steps) and all(not step.get("error") for step in steps),
            "data": opened["content"],
            "data_hash": hashlib.sha256(opened["content"]).hexdigest() if opened["content"] else None,
        }


# ---------------------------------------------------------------- the key of a Reporting Setting

SETTING = "Reporting Setting"


def _file_bytes(file_url) -> bytes:
    if not file_url:
        return b""
    name = frappe.db.get_value("File", {"file_url": file_url}, "name")
    if not name:
        return b""
    return frappe.get_doc("File", name).get_content() or b""


def kep_key(setting) -> KepKey:
    """The key of a Reporting Setting (name or document): the key file, its password and the certificates.

    Server only: the key never goes to the browser.
    """
    from frappe.utils.password import get_decrypted_password

    doc = frappe.get_doc(SETTING, setting) if isinstance(setting, str) else setting
    data = _file_bytes(doc.get("key_file"))
    if not data:
        raise SignatureError(_("У налаштуванні подання «{0}» не завантажено файл ключа").format(doc.name))
    if isinstance(data, str):
        data = data.encode("latin-1")
    password = get_decrypted_password(SETTING, doc.name, "key_password", raise_exception=False) or ""
    certs = [_file_bytes(doc.get(field)) for field in ("sign_certificate_file", "encrypt_certificate_file")]
    return KepKey(data, password, [c.encode("latin-1") if isinstance(c, str) else c for c in certs])
