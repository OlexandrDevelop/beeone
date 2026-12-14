# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The debt and the overpayment from the Electronic Cabinet of ДПС against «Розрахунки з бюджетом» (T-2892, ФОП T19).

Single source of truth: docs/звітність/стан-розрахунків-кабінет-дпс.md.

The state of the cabinet is a snapshot, not a register: the JSON `{as_of, rows}` lives in the Reporting Setting
(`cabinet_balance`, `cabinet_balance_at`, `cabinet_balance_error`); Budget Settlement is never changed. `fetch` asks the
cabinet (not oftener than once per 10 minutes per organization; on a failure the previous snapshot stays), `reconcile`
compares the snapshot with the closing balance of the Budget Settlements Report by the budget code of the tax.
"""

import json
import re
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import add_days, flt, get_datetime, getdate, now_datetime, nowdate

from beeone_app.company import fop_mode
from beeone_app.ledger.data import tax_kinds
from beeone_app.tax_reporting import e_filing
from beeone_app.tax_reporting.integrations import dps_cabinet_info
from beeone_app.tax_reporting.integrations.dps_cabinet import CabinetError
from beeone_app.tax_reporting.report.budget_settlements_report import budget_settlements_report as report

SETTING = "Reporting Setting"
PREMIUM_ONLY = "Борг і переплата з кабінету ДПС доступні в тарифі ФОП Преміум"
THROTTLE_SECONDS = 600
TOLERANCE = 0.01
DECLARATION_DAYS = 5
MASK = "••••"
READ_ROLES = ("Бухгалтер", "Головний бухгалтер", "Керівник", "Адміністратор")
# the keys of a raw answer that carry the code of a payer (ЄДРПОУ is 8 digits, like a budget code: by the key)
CODE_KEYS = ("edrpou", "okpo", "rnokpp", "drfo", "tin", "ipn", "payer", "tax_id")
TEN_DIGITS = re.compile(r"(?<!\d)\d{10}(?!\d)")
HINT_PAID_MORE = "У кабінеті сплачено більше: перевірте, чи всі платежі податку проведені як „Сплата податку“"
HINT_ACCRUED_MORE = "У кабінеті нараховано більше або платіж ще не зарахований"
HINT_DECLARATION = "Кабінет міг ще не обробити декларацію"
NOTE_ADVANCES = "Аванси не пишуться в регістр, тож до річної декларації переплата не є помилкою"


def _snapshot(setting) -> dict | None:
    return json.loads(setting.cabinet_balance) if setting.get("cabinet_balance") else None


def fetch(organization, year=None) -> dict | None:
    """Ask the cabinet and store the snapshot; the stored one when the last call was less than 10 minutes ago."""
    if not fop_mode.fop_premium():
        frappe.throw(_(PREMIUM_ONLY), title=_("Кабінет ДПС"))
    setting = e_filing.setting_of(organization)
    cache = frappe.cache()
    key = f"beeone_cabinet_balance:{organization}"
    if cache.get_value(key):
        return _snapshot(setting)
    # set before the call: a failed or timed out call is not repeated within the interval either
    cache.set_value(key, 1, expires_in_sec=THROTTLE_SECONDS)
    year = int(year or getdate(nowdate()).year)
    try:
        rows = dps_cabinet_info.normalize(dps_cabinet_info.get("settlements", {"year": year}, setting))
    except CabinetError as exc:
        frappe.db.set_value(SETTING, setting.name, "cabinet_balance_error", str(exc), update_modified=False)
        return _snapshot(setting)
    snapshot = {"as_of": nowdate(), "rows": rows}
    frappe.db.set_value(SETTING, setting.name, {
        "cabinet_balance": json.dumps(snapshot, ensure_ascii=False),
        "cabinet_balance_at": now_datetime(),
        "cabinet_balance_error": "",
    }, update_modified=False)
    return snapshot


def _tax_by_budget_code(organization) -> dict:
    result = {}
    for tax in frappe.get_all("Tax Kind", pluck="name", order_by="name", ignore_permissions=True):
        code = tax_kinds.budget_code(tax, organization)
        if code:
            result.setdefault(code, tax)
    return result


def _closing(organization, as_of) -> dict:
    filters = frappe._dict(organization=organization, date_from=f"{as_of.year}-01-01", date_to=as_of, by_period=0)
    return {row["tax"]: flt(row["closing"], 2) for row in report.get_data(filters) if row.get("tax") in _kinds()}


def _kinds():
    return set(frappe.get_all("Tax Kind", pluck="name", ignore_permissions=True))


def _recent_declaration(organization, as_of) -> bool:
    return bool(frappe.db.exists("Regulated Report", {
        "organization": organization, "status": ["in", ["sent", "accepted"]],
        "filed_on": ["between", [add_days(as_of, -DECLARATION_DAYS), as_of]],
    }))


def _advance_group(organization, as_of) -> bool:
    from beeone_app.company.policy import policy_on_date

    policy = policy_on_date(organization, as_of)
    return bool(policy) and policy.tax_system in ("simplified_1", "simplified_2")


def reconcile(organization, as_of=None) -> list[dict]:
    """The rows of the snapshot against the closing balance of the register: `match`, `mismatch` or `unknown`."""
    snapshot = _snapshot(e_filing.setting_of(organization))
    if not snapshot:
        frappe.throw(_("Знімок стану розрахунків із кабінету ДПС ще не отримано: оновіть його"), title=_("Кабінет ДПС"))
    as_of = getdate(as_of or snapshot.get("as_of") or nowdate())
    taxes = _tax_by_budget_code(organization)
    ours = _closing(organization, as_of)
    declared = _recent_declaration(organization, as_of)
    advances = _advance_group(organization, as_of)
    result = []
    for item in snapshot["rows"]:
        row = {**item, "tax": taxes.get(item["budget_code"]), "cabinet": flt(item["debt"] - item["overpayment"], 2),
               "ours": None, "diff": None, "hints": [], "note": ""}
        if not row["tax"]:
            row["status"] = "unknown"
            result.append(row)
            continue
        row["ours"] = ours.get(row["tax"], 0.0)
        row["diff"] = round(row["cabinet"] - row["ours"], 2)
        row["status"] = "match" if abs(row["diff"]) <= TOLERANCE else "mismatch"
        if row["status"] == "mismatch":
            row["hints"].append(_(HINT_PAID_MORE) if row["diff"] < 0 else _(HINT_ACCRUED_MORE))
            if declared:
                row["hints"].append(_(HINT_DECLARATION))
        if advances and row["tax"] == "single_tax":
            row["note"] = _(NOTE_ADVANCES)
        result.append(row)
    return result


@frappe.whitelist()
def refresh(organization):
    frappe.only_for(READ_ROLES)
    snapshot = fetch(organization)
    setting = e_filing.setting_of(organization)
    return {
        "as_of": (snapshot or {}).get("as_of"), "at": setting.cabinet_balance_at, "error": setting.cabinet_balance_error,
        "rows": reconcile(organization) if snapshot else [],
    }


def _mask(value, key="", own=()):
    if isinstance(value, dict):
        return {k: _mask(v, str(k), own) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask(v, key, own) for v in value]
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        text = str(value)
        if any(name in key.lower() for name in CODE_KEYS) or text in own:
            return MASK
        return TEN_DIGITS.sub(MASK, text) if isinstance(value, str) else (MASK if TEN_DIGITS.fullmatch(text) else value)
    return value


@frappe.whitelist()
def probe(organization):
    """The raw answer of the cabinet for the check on a real КЕП; the codes of the payers are hidden."""
    frappe.only_for(("Адміністратор", "System Manager"))
    if not fop_mode.fop_premium():
        frappe.throw(_(PREMIUM_ONLY), title=_("Кабінет ДПС"))
    setting = e_filing.setting_of(organization)
    own = tuple(c for c in (e_filing._organization_code(organization),) if c)
    raw = dps_cabinet_info.get("settlements", {"year": getdate(nowdate()).year}, setting)
    return _mask(raw, own=own)


def daily():
    """Refresh the snapshots of the organizations in the mode ФОП Преміум with a valid КЕП on the server."""
    if not (fop_mode.is_fop_mode() and fop_mode.fop_premium()):
        return
    organizations = frappe.get_all(SETTING, filters={
        "provider": "dstu_server", "disabled": 0, "certificate_valid_to": [">=", nowdate()],
    }, pluck="organization", ignore_permissions=True)
    for organization in organizations:
        try:
            fetch(organization)
            frappe.db.commit()
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title=f"Кабінет ДПС: {organization}")
