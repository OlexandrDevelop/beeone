# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The information API of the Electronic Cabinet of ДПС: the state of the settlements with the budget (T-2892, ФОП T19).

Single source of truth: docs/звітність/стан-розрахунків-кабінет-дпс.md; the API: https://cabinet.tax.gov.ua/help/api.html.

The paths and the names of the fields are constants of this module, a deployment replaces them through `frappe.conf`
(`beeone_dps_info_url`, `beeone_dps_info_paths`, `beeone_dps_info_fields`, `beeone_dps_info_auth_header`): they are to be
checked against the real answer of the cabinet by `cabinet_balance.probe` («звірити»). The call is authorized by the
КЕП signature of the code of the payer (CAdES-BES) in a header; the key and its password never go to an exception.
`normalize` is the only place that knows the format of the answer.
"""

import base64

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.tax_reporting import e_filing
from beeone_app.tax_reporting.integrations import sign_service
from beeone_app.tax_reporting.integrations.dps_cabinet import CabinetError, CabinetTimeout

INFO_BASE = "https://cabinet.tax.gov.ua/ws/public_api"
PATHS = {"settlements": "/ta/splatp"}
TIMEOUT_SECONDS = 60
SIGN_LEVEL = "CAdES-BES"
AUTH_HEADER = "Authorization"  # звірити з https://cabinet.tax.gov.ua/help/api.html
# the keys of the answer for every field of a row (the first present one wins); звірити з реальною відповіддю
FIELDS = {
    "budget_code": ("budget_code", "kbk", "kod_bud", "bud_code", "kodBud"),
    "tax_name": ("tax_name", "name", "nameBud", "name_bud", "payment_name"),
    "accrued": ("accrued", "nar", "nach", "sum_nar"),
    "paid": ("paid", "spl", "sum_spl"),
    "debt": ("debt", "borg", "sum_borg", "nedoimka"),
    "overpayment": ("overpayment", "pereplata", "sum_pereplata"),
    "penalty": ("penalty", "penja", "pdv_penja", "peny"),
    "fine": ("fine", "shtraf", "sum_shtraf"),
}
AMOUNTS = ("accrued", "paid", "debt", "overpayment", "penalty", "fine")
LIST_KEYS = ("rows", "items", "data", "result", "settlements", "splatp")
UNKNOWN_FORMAT = "Кабінет ДПС повернув дані в невідомому форматі"


def info_base() -> str:
    return (frappe.conf.get("beeone_dps_info_url") or INFO_BASE).rstrip("/")


def path(name: str) -> str:
    return (frappe.conf.get("beeone_dps_info_paths") or {}).get(name) or PATHS[name]


def _fields() -> dict:
    return {**FIELDS, **(frappe.conf.get("beeone_dps_info_fields") or {})}


def auth_header(setting) -> str:
    """base64 of the CAdES-BES signature of the РНОКПП (ЄДРПОУ) of the organization by the key of the setting."""
    code = e_filing._organization_code(setting.organization)
    if not code:
        raise CabinetError(_("В організації не заповнено РНОКПП: кабінет ДПС не можна запитати"))
    try:
        key = sign_service.kep_key(setting)
        signed = sign_service.DstuServerSignature().sign(key, code.encode(), SIGN_LEVEL)
    except Exception as exc:
        # the text of the failure may quote the request with the key: only the kind of the failure goes on
        raise CabinetError(_("Не вдалося підписати запит до кабінету ДПС ключем КЕП ({0})").format(type(exc).__name__)) from None
    return base64.b64encode(bytes(signed)).decode("ascii")


def get(path_name: str, params, setting):
    """GET of the information API; the JSON of the answer. A timeout and a refusal are CabinetTimeout / CabinetError."""
    import requests

    headers = {"Accept": "application/json", frappe.conf.get("beeone_dps_info_auth_header") or AUTH_HEADER: auth_header(setting)}
    try:
        response = requests.get(info_base() + path(path_name), params=params or {}, headers=headers, timeout=TIMEOUT_SECONDS)
    except requests.Timeout:
        raise CabinetTimeout(_("Електронний кабінет ДПС не відповів вчасно")) from None
    except requests.RequestException as exc:
        raise CabinetError(_("Немає зв'язку з Електронним кабінетом ДПС: {0}").format(type(exc).__name__)) from None
    if response.status_code in (401, 403):
        raise CabinetError(_("Електронний кабінет ДПС відмовив у доступі (код {0})").format(response.status_code))
    if response.status_code >= 400:
        raise CabinetError(_("Електронний кабінет ДПС відповів кодом {0}").format(response.status_code))
    try:
        return response.json()
    except ValueError:
        raise CabinetError(_("Електронний кабінет ДПС повернув не JSON")) from None


def _pick(item: dict, names):
    for name in ([names] if isinstance(names, str) else names):
        if item.get(name) is not None:
            return item[name]
    return None


def normalize(raw) -> list[dict]:
    """The rows `{budget_code, tax_name, accrued, paid, debt, overpayment, penalty, fine}` of the answer of the cabinet."""
    items = raw
    if isinstance(raw, dict):
        items = next((raw[key] for key in LIST_KEYS if isinstance(raw.get(key), list)), None)
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise CabinetError(_(UNKNOWN_FORMAT))
    fields = _fields()
    rows = []
    for item in items:
        code = _pick(item, fields["budget_code"])
        if code in (None, ""):
            raise CabinetError(_(UNKNOWN_FORMAT))
        row = {"budget_code": str(code).strip(), "tax_name": str(_pick(item, fields["tax_name"]) or "")}
        for name in AMOUNTS:
            try:
                row[name] = flt(_pick(item, fields[name]) or 0, 2)
            except (TypeError, ValueError):
                raise CabinetError(_(UNKNOWN_FORMAT)) from None
        rows.append(row)
    return rows
