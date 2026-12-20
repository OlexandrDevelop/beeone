# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Electronic filing to ДПС: the XML of a document → КЕП → the transport container → the Electronic Cabinet → receipts.

Single source of truth: docs/звітність/подання-звітності.md.

`submit(doctype, name)` builds the XML of a Tax Invoice, a Tax Invoice Adjustment or a Regulated Report, signs and
encrypts it with the key of the Reporting Setting of the organization (sign_service), sends it (dps_cabinet) and writes
the journal «Підписані документи» (Signed Document: the XML, its hash, the container, the id of ДПС, the receipts).
`refresh(signed_document)` takes the receipts by the id of ДПС: receipt №1 — received for processing, the final one —
accepted (an invoice: registered in ЄРПН with the number of the receipt) or rejected. There is no automatic resend: after a
timeout the journal entry stays «Підписано» with the remark and the next step is «Оновити квитанції».
"""

import base64
import hashlib
import re

import frappe
from frappe import _
from frappe.utils import now_datetime

from beeone_app.tax_reporting.integrations import dps_cabinet, sign_service

JOURNAL = "Signed Document"
SETTING = "Reporting Setting"
INVOICE = "Tax Invoice"
ADJUSTMENT = "Tax Invoice Adjustment"
REPORT = "Regulated Report"
SOURCES = (INVOICE, ADJUSTMENT, REPORT)
PROVIDER = sign_service.NAME
ENCODING = "windows-1251"
# «… зареєстровано … за № 9012345678 …» in the text of the receipt of ЄРПН
REG_NUMBER = re.compile(r"(?:реєстраційн\w*\s+номер\w*|№)\s*[:\-]?\s*(\d{6,})", re.IGNORECASE)
DATE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})(?:\s+(\d{2}):(\d{2})(?::(\d{2}))?)?")


# ---------------------------------------------------------------- the setting and the key


def setting_of(organization):
    name = frappe.db.get_value(SETTING, {"organization": organization, "disabled": 0}, "name")
    if not name:
        frappe.throw(_("Для організації немає налаштування подання звітності"), title=_("Подання в ДПС"))
    setting = frappe.get_doc(SETTING, name)
    setting.flags.ignore_permissions = True
    if setting.provider != PROVIDER:
        frappe.throw(_("У налаштуванні подання {0} оберіть провайдера «КЕП на сервері»").format(name), title=_("Подання в ДПС"))
    return setting


def _organization_code(organization):
    """ЄДРПОУ of a legal entity, РНОКПП of an entrepreneur."""
    org = frappe.db.get_value("Organization", organization, ["edrpou", "rnokpp"], as_dict=True) or {}
    return (org.get("edrpou") or org.get("rnokpp") or "").strip()


def signing_certificate(certificates, organization_code=None):
    """The certificate of the signing key; with the code — the one of the organization (ЄДРПОУ / РНОКПП)."""
    candidates = [c for c in certificates if c.get("has_key") and "sign" in (c.get("usage") or [])] or [
        c for c in certificates if c.get("has_key")
    ]
    if organization_code:
        own = [c for c in candidates if organization_code in (c.get("edrpou"), c.get("drfo"))]
        candidates = own or candidates
    if not candidates:
        frappe.throw(_("У ключі немає сертифіката для підпису: завантажте сертифікати"), title=_("КЕП"))
    return candidates[0]


def check_key(setting) -> dict:
    """«Перевірити ключ»: the certificates of the key, the code against the organization, the dates; fills the setting."""
    from beeone_app.tax_reporting.integrations import eusign

    key = sign_service.kep_key(setting)
    certificates = sign_service.key_info(key)
    code = _organization_code(setting.organization)
    cert = signing_certificate(certificates, code)
    eusign.check_certificate(
        {"code": cert.get("edrpou") or cert.get("drfo"), "valid_from": cert.get("valid_from"),
         "valid_to": cert.get("valid_to"), "subject": cert.get("subject")},
        code,
    )
    return {
        "certificate_holder": cert.get("subject"),
        "certificate_code": cert.get("edrpou") or cert.get("drfo"),
        "certificate_valid_from": (cert.get("valid_from") or "")[:10] or None,
        "certificate_valid_to": (cert.get("valid_to") or "")[:10] or None,
        "certificate_issuer": cert.get("issuer"),
        "certificates": [{k: v for k, v in c.items() if k != "der"} for c in certificates],
    }


def _dps_certificate(setting) -> bytes:
    data = sign_service._file_bytes(setting.get("dps_certificate_file"))
    if not data and (setting.get("dps_certificate") or "").strip():
        text = setting.dps_certificate.strip()
        text = re.sub(r"-----[A-Z ]+-----", "", text)
        data = base64.b64decode(re.sub(r"\s+", "", text))
    if not data:
        frappe.throw(_("Завантажте сертифікат ДПС для шифрування в налаштуванні подання"), title=_("Подання в ДПС"))
    return data.encode("latin-1") if isinstance(data, str) else data


# ---------------------------------------------------------------- the XML of a source


def source_xml(doctype, name) -> tuple[str, bytes]:
    """(file name, XML bytes windows-1251) of the source document."""
    if doctype == INVOICE:
        from beeone_app.vat.integrations.erpn import invoice_xml

        return invoice_xml(name)
    if doctype == ADJUSTMENT:
        from beeone_app.vat.integrations.erpn import adjustment_xml

        return adjustment_xml(name)
    if doctype == REPORT:
        return source_files(doctype, name)[0]
    frappe.throw(_("Документ {0} не подається в ДПС").format(_(doctype)))


def source_packages(doctype, name) -> list[list[tuple[str, bytes]]]:
    """The packages of the source, each sent on its own: one file for ПН / РК; for a report the main form with its
    appendices (one package per month for the monthly Розрахунок of a quarter)."""
    if doctype == REPORT:
        from beeone_app.tax_reporting import xml_export

        return xml_export.report_packages(name)
    return [[source_xml(doctype, name)]]


def source_files(doctype, name) -> list[tuple[str, bytes]]:
    return source_packages(doctype, name)[0]


def _set_source_state(doctype, name, state, reg_number=None, reg_date=None, journal=None):
    """sent / registered / rejected of the source: ЄРПН of an invoice or an adjustment, the status of a report."""
    if doctype == INVOICE:
        from beeone_app.tax_reporting.integrations import e_reporting
        from beeone_app.vat.integrations import erpn

        pipeline = {"sent": e_reporting.STATE_SENT, "registered": e_reporting.STATE_REGISTERED,
                    "rejected": e_reporting.STATE_REJECTED}[state]
        erpn.apply_state(name, pipeline, reg_number, reg_date)
    elif doctype == ADJUSTMENT:
        values = {"erpn_status": state}
        if state == "registered":
            values.update(erpn_reg_number=reg_number, erpn_reg_date=reg_date)
        frappe.db.set_value(ADJUSTMENT, name, values, update_modified=False)
        from beeone_app.vat.doctype.tax_invoice_adjustment.tax_invoice_adjustment_movements import refresh_liabilities

        refresh_liabilities(name)  # the register shows the status and the period of the registration (T-3029)
    elif doctype == REPORT:
        values = {"status": {"registered": "accepted"}.get(state, state)}
        if state == "registered" and reg_number:
            values["dps_reg_number"] = reg_number
        if state == "sent":
            values["filed_on"] = now_datetime().date()
        frappe.db.set_value(REPORT, name, values, update_modified=False)
    if journal and frappe.get_meta(doctype).has_field("signed_document"):
        frappe.db.set_value(doctype, name, "signed_document", journal, update_modified=False)


# ---------------------------------------------------------------- submit


def _xml_text(data: bytes) -> str:
    try:
        return data.decode(ENCODING)
    except UnicodeDecodeError:
        return data.decode("utf-8", errors="replace")


def submit(doctype, name) -> str:
    """Sign, encrypt and send one document; returns the journal entry. A refusal of ДПС is raised with its text."""
    if doctype not in SOURCES:
        frappe.throw(_("Документ {0} не подається в ДПС").format(_(doctype)))
    doc = frappe.get_doc(doctype, name)
    doc.check_permission("submit")
    if doc.docstatus != 1:
        frappe.throw(_("Подати можна лише проведений документ"), title=_("Подання в ДПС"))
    if doctype in (INVOICE, ADJUSTMENT) and doc.get("erpn_status") == "registered":
        frappe.throw(_("Документ уже зареєстровано в ЄРПН"), title=_("Подання в ДПС"))
    setting = setting_of(doc.organization)
    journal = None
    for package in source_packages(doctype, name):
        journal = _submit_package(doc, setting, package)
    return journal


def _submit_package(doc, setting, package) -> str:
    doctype, name = doc.doctype, doc.name
    (file_name, xml), *appendix_files = package
    if doctype == ADJUSTMENT and b"<HERPN>1</HERPN>" in xml:
        # ПКУ п. 192.1: a decrease of the VAT of a ПН given to the buyer is registered in ЄРПН by the buyer
        frappe.throw(
            _("Цей РК на зменшення реєструє в ЄРПН покупець: надішліть йому підписаний РК (XML — «Сформувати XML»)"),
            title=_("Подання в ДПС"),
        )
    key = sign_service.kep_key(setting)
    code = _organization_code(doc.organization)
    cert = signing_certificate(sign_service.key_info(key), code)
    dps_cert = _dps_certificate(setting)
    container = sign_service.envelope(key, xml, file_name, code, dps_cert)
    appendices = [(sign_service.envelope(key, data, name_, code, dps_cert), name_) for name_, data in appendix_files]
    journal = frappe.get_doc({
        "doctype": JOURNAL, "signed_at": now_datetime(), "organization": doc.organization,
        "source_doctype": doctype, "source_document": name, "report_kind": doc.get("report_kind"),
        "status": "signed", "file_name": file_name, "xml_content": _xml_text(xml),
        "xml_hash": hashlib.sha256(xml).hexdigest(), "signature": base64.b64encode(container).decode("ascii"),
        "comment": _("Додатки пакета: {0}").format(", ".join(n for n, _d in appendix_files)) if appendix_files else None,
        "sign_level": "cades_t", "provider": PROVIDER, "signer": cert.get("subject"),
        "signer_code": cert.get("edrpou") or cert.get("drfo"), "issuer": cert.get("issuer"),
    })
    journal.flags.ignore_permissions = True
    journal.insert()
    # the journal entry survives a refusal or a timeout of the cabinet
    frappe.db.commit()
    try:
        result = dps_cabinet.send_report(container, file_name, setting, appendices)
    except dps_cabinet.CabinetTimeout as exc:
        journal.db_set("comment", str(exc))
        raise
    except dps_cabinet.CabinetError as exc:
        journal.db_set({"status": "rejected", "comment": str(exc)})
        _set_source_state(doctype, name, "rejected", journal=journal.name)
        frappe.db.commit()
        raise
    journal.db_set({"status": "sent", "sent_at": now_datetime(), "dps_id": result["id"], "comment": result["message"]})
    _set_source_state(doctype, name, "sent", journal=journal.name)
    _apply_receipts(journal, result["receipts"], key)
    return journal.name


# ---------------------------------------------------------------- receipts


def receipt_text(content: bytes, key=None) -> tuple[str, str | None]:
    """(text, signer) of a signed receipt; the text of an XML receipt is its content as text."""
    try:
        opened = sign_service.unwrap(content, key)
    except Exception as exc:
        return _("Квитанцію не розкрито: {0}").format(exc), None
    data = opened["content"] or b""
    signer = next((s["signer"].get("subject") for s in opened["steps"] if s.get("signed") and s.get("signer")), None)
    return _receipt_text(data), signer


def _receipt_text(data: bytes) -> str:
    """A receipt is a text or an XML in windows-1251 or UTF-8: the declared encoding, else UTF-8, else windows-1251."""
    declared = re.match(rb'<\?xml[^>]*encoding="([^"]+)"', data or b"")
    for encoding in ([declared.group(1).decode("ascii", "ignore")] if declared else []) + ["utf-8", ENCODING]:
        try:
            return data.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("utf-8", errors="replace")


def registration(text) -> tuple[str | None, str | None]:
    """(number, datetime) of the registration in ЄРПН from the text of the receipt."""
    number = REG_NUMBER.search(text or "")
    date = DATE.search(text or "")
    when = None
    if date:
        day, month, year, hour, minute, second = date.groups()
        when = f"{year}-{month}-{day} {hour or '00'}:{minute or '00'}:{second or '00'}"
    return (number.group(1) if number else None), when


def _apply_receipts(journal, receipts, key=None):
    known = {int(row.get("number") or 0) for row in journal.get("receipts") or [] if row.get("number")}
    final = None
    for item in sorted(receipts, key=lambda r: r["number"]):
        if item["number"] in known or not item["content"]:
            continue
        text, signer = receipt_text(item["content"], key)
        accepted = item["status"] == dps_cabinet.KVT_ACCEPTED
        number, when = registration(text) if accepted else (None, None)
        journal.append("receipts", {
            "kind": "receipt_1" if item["number"] == 1 else "receipt_2", "number": item["number"],
            "result": "accepted" if accepted else "rejected", "text": text[:10000],
            "hash": hashlib.sha256(item["content"]).hexdigest(), "reg_number": number, "received_at": now_datetime(),
            "signed_by": signer, "chain_ok": int(bool(signer)), "signature": base64.b64encode(item["content"]).decode("ascii"),
        })
        if item["status"] == dps_cabinet.KVT_ERROR or (item["final"] and item["status"] != dps_cabinet.KVT_UNKNOWN):
            final = (accepted, number, when, text)
    journal.flags.ignore_permissions = True
    journal.save()
    if final:
        accepted, number, when, text = final
        state = ("registered" if journal.source_doctype in (INVOICE, ADJUSTMENT) else "accepted") if accepted else "rejected"
        if state == "registered" and not (number and when):
            # a registration without the number and the date of the receipt: shown, the status waits for the accountant
            journal.db_set("comment", _("Квитанцію про реєстрацію отримано, але номер не розпізнано: перевірте текст"))
        else:
            journal.db_set({"status": "accepted" if accepted else "rejected", "dps_reg_number": number,
                            "comment": None if accepted else text[:500]})
            _set_source_state(journal.source_doctype, journal.source_document, state, number, when, journal.name)
    frappe.db.commit()


def refresh(name) -> str:
    """«Оновити квитанції» of one journal entry; returns its status."""
    journal = frappe.get_doc(JOURNAL, name)
    if journal.status not in ("signed", "sent") or not journal.get("dps_id"):
        return journal.status
    setting = setting_of(journal.organization)
    result = dps_cabinet.receipts(journal.dps_id, setting)
    if result["receipts"]:
        _apply_receipts(journal, result["receipts"], sign_service.kep_key(setting))
    return frappe.db.get_value(JOURNAL, name, "status")


def refresh_pending():
    """Scheduler (hourly): the receipts of every sent document; an error of one does not stop the others."""
    for name in frappe.get_all(JOURNAL, {"status": "sent", "dps_id": ["is", "set"], "provider": PROVIDER}, pluck="name"):
        try:
            refresh(name)
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title=f"Квитанції ДПС {name}")


# ---------------------------------------------------------------- the commands of the forms


@frappe.whitelist()
def sign_and_send(doctype, name):
    journal = submit(doctype, name)
    return {"journal": journal, "status": frappe.db.get_value(JOURNAL, journal, "status")}


@frappe.whitelist()
def refresh_receipts(name):
    frappe.get_doc(JOURNAL, name).check_permission("read")
    return {"status": refresh(name)}


@frappe.whitelist()
def verify_key(setting):
    doc = frappe.get_doc(SETTING, setting)
    doc.check_permission("write")
    info = check_key(doc)
    doc.update({k: v for k, v in info.items() if k != "certificates"})
    doc.eusign_available = 1
    doc.last_key_check = now_datetime()
    doc.save()
    return info
