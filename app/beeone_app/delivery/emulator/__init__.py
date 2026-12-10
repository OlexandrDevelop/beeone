# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""The emulator of Nova Poshta for the demo site and the tests (docs/доставка/емулятор-нової-пошти.md).

It implements the contract `DeliveryProvider` without a network: the directories come from the fixtures
(`fixtures/*.json`, 40 places, 218 offices), the numbers carry the prefix 204500, the statuses follow a scenario chosen by
the last digit of the number and by a «virtual time» (1 «day» = 1 hour; `advance(days)` moves it), the labels are PDFs
generated here and marked «DEMO — NOT A VALID WAYBILL». Nothing here ever calls api.novaposhta.ua or my.novaposhta.ua.
"""

import json
import re
import uuid
from datetime import timedelta
from pathlib import Path

import frappe
from frappe.utils import add_days, cint, flt, get_datetime, getdate, now_datetime, nowdate

from beeone_app.delivery import constants as k
from beeone_app.delivery.providers import ERR_CANCEL_LATE, DeliveryProvider, ProviderError, register

FIXTURES = Path(__file__).resolve().parent / "fixtures"
NS = uuid.UUID("5d0a6c58-3c52-4d46-9bb5-0e6d6f2d0002")
COMMISSION_PERCENT = 1.0
COMMISSION_FIXED = 20.0
PHONE_RE = re.compile(r"^380\d{9}$")

# scenarios by the last digit of the number (docs, «Сценарії статусів»)
SUCCESS, STUCK, REFUSAL, FAILED_ATTEMPT, DELETED = "success", "stuck", "refusal", "failed_attempt", "deleted"
SCENARIOS = {
    SUCCESS: [1, 4, 5, 7, 9],
    STUCK: [1, 4, 5, 7],
    REFUSAL: [1, 4, 5, 7, 102, 106],
    FAILED_ATTEMPT: [1, 4, 111, 5, 7, 9],
    DELETED: [1, 2],
}
SUCCESS_COD = [1, 4, 5, 7, 9, 9, 11]
TEXTS = {
    1: "Відправник самостійно створив цю накладну, але ще не надав до відправки",
    2: "Видалено", 4: "Відправлення у місті відправника", 5: "Відправлення прямує до міста одержувача",
    7: "Прибув на відділення", 9: "Відправлення отримано", 11: "Відправлення отримано. Грошовий переказ видано одержувачу",
    102: "Відмова одержувача", 106: "Відправлення отримано. Створено ЕН повернення", 111: "Невдала спроба доставки",
}


def uid(*parts):
    return str(uuid.uuid5(NS, ":".join(str(p) for p in parts)))


def _fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def scenario_of(number):
    forced = frappe.db.get_value(k.WAYBILL, {"number": number}, "emulator_scenario")
    if forced in SCENARIOS:
        return forced
    last = int(str(number)[-1])
    return SUCCESS if last <= 5 else {6: STUCK, 7: REFUSAL, 8: FAILED_ATTEMPT, 9: DELETED}[last]


def force_scenario(number, scenario):
    """Test and demo command: a scenario for one number instead of the one of its last digit."""
    frappe.db.set_value(k.WAYBILL, {"number": number}, "emulator_scenario", scenario, update_modified=False)


def offset():
    return flt(frappe.db.get_value(k.PROVIDER, k.PROVIDER_NP, "emulator_offset"))


def advance(days=1):
    """«Емулятор: перемотати час»: the next polling gives the statuses as of the moved virtual time."""
    frappe.db.set_value(k.PROVIDER, k.PROVIDER_NP, "emulator_offset", offset() + flt(days), update_modified=False)
    return offset()


def virtual_steps(number):
    """The step of the scenario: the hours since the creation (1 «day» = 1 hour) + the virtual offset + the own step of the waybill;
    a frozen waybill (the demo data) stays at its own step."""
    data = frappe.db.get_value(k.WAYBILL, {"number": number}, ["creation", "emulator_step", "emulator_frozen"], as_dict=True)
    if not data:
        return 0
    if data.emulator_frozen:
        return int(data.emulator_step or 0)
    hours = max((now_datetime() - get_datetime(data.creation)).total_seconds() // 3600, 0)
    return int(hours + offset() + (data.emulator_step or 0))


def set_step(number, step, frozen=True):
    """Demo and test command: the waybill is at the given step of its scenario and stays there (`frozen`)."""
    frappe.db.set_value(k.WAYBILL, {"number": number}, {"emulator_step": step, "emulator_frozen": 1 if frozen else 0}, update_modified=False)


def next_number(prefix=k.EMULATOR_PREFIX, width=14, table=k.WAYBILL, field="number"):
    last = frappe.db.sql(f"select max({field}) from `tab{table}` where {field} like %s", (prefix + "%",))[0][0]
    value = int(last) + 1 if last and str(last).isdigit() else int(prefix + "1".zfill(width - len(prefix)))
    return str(value)


def commission_for(cod_amount):
    """The commission the emulator holds back from a transfer: 1 % + 20 UAH per waybill."""
    return round(flt(cod_amount) * COMMISSION_PERCENT / 100 + COMMISSION_FIXED, 2)


class EmulatorProvider(DeliveryProvider):
    code = k.PROVIDER_NP
    emulated = True

    def check_credentials(self):
        return {
            "senders": [{"ref": uid("sender"), "title": "ФОП Демо Відправник"}],
            "contacts": [{"ref": uid("contact"), "name": "Демо Відправник", "phone": "380500000000"}],
        }

    def load_cities(self):
        yield _fixture("cities.json")

    def load_warehouses(self, city_ref=None):
        rows = _fixture("warehouses.json")
        yield [r for r in rows if not city_ref or r["city_ref"] == city_ref]

    def search_settlements(self, query, limit=20):
        query = (query or "").lower()
        return [{"ref": c["ref"], "title": c["title"], "area": c["area"]} for c in _fixture("cities.json") if query in c["title"].lower()][:limit]

    def ensure_recipient(self, recipient):
        key = recipient.get("recipient_key") if hasattr(recipient, "get") else recipient
        return {"ref": uid("recipient", key), "contact_ref": uid("recipient-contact", key)}

    def estimate(self, waybill):
        weight = max(flt(waybill.weight), sum(flt(s.volumetric_weight) for s in waybill.seats))
        cost = round(50 + 8 * weight + 0.01 * flt(waybill.declared_cost))
        return {"cost": float(cost), "delivery_date": str(add_days(getdate(waybill.planned_date or nowdate()), 2))}

    def _validate(self, waybill):
        phone = re.sub(r"\D", "", waybill.recipient_phone or "")
        if not PHONE_RE.match(phone):
            raise ProviderError("Телефон одержувача відхилено службою доставки. Перевірте номер.", "RecipientsPhone")
        warehouse = frappe.db.get_value(k.WAREHOUSE, waybill.recipient_warehouse, ["is_active", "max_weight"], as_dict=True)
        if not warehouse or not warehouse.is_active:
            raise ProviderError("Відділення не приймає такий вантаж. Оберіть інше відділення.", "RecipientAddress")
        if flt(waybill.weight) <= 0:
            raise ProviderError("Службою доставки відхилено вагу/габарити: вага має бути більше нуля.", "Weight")

    def create(self, waybill):
        self._validate(waybill)
        number = next_number()
        estimate = self.estimate(waybill)
        return {
            "ref": uid("waybill", number), "number": number, "estimated_cost": estimate["cost"],
            "scheduled_delivery_date": estimate["delivery_date"],
        }

    def update(self, waybill):
        if not self.can_change(waybill):
            raise ProviderError(ERR_CANCEL_LATE, "Late")
        self._validate(waybill)

    def can_change(self, waybill):
        return self._step_code(waybill.number, waybill) == 1

    def delete(self, waybill):
        if not self.can_change(waybill):
            raise ProviderError(ERR_CANCEL_LATE, "Late")

    # --- statuses
    def _sequence(self, number, cod=False):
        scenario = scenario_of(number)
        return SUCCESS_COD if (scenario == SUCCESS and cod) else SCENARIOS[scenario]

    def _step_code(self, number, waybill=None):
        cod = cint(waybill.cod_enabled) if waybill is not None else cint(frappe.db.get_value(k.WAYBILL, {"number": number}, "cod_enabled"))
        sequence = self._sequence(number, cod)
        return sequence[min(virtual_steps(number), len(sequence) - 1)]

    def statuses(self, documents):
        result = []
        for document in documents:
            number = document["number"]
            data = frappe.db.get_value(k.WAYBILL, {"number": number}, ["cod_amount", "cod_enabled", "estimated_cost", "scheduled_delivery_date"], as_dict=True)
            if not data:
                result.append({"number": number, "code": "3", "text": "Номер не знайдено"})
                continue
            code = self._step_code(number)
            row = {
                "number": number, "code": str(code), "text": TEXTS.get(code, f"Статус {code}"),
                "scheduled_delivery_date": str(data.scheduled_delivery_date) if data.scheduled_delivery_date else None,
                "document_cost": flt(data.estimated_cost), "redelivery_sum": flt(data.cod_amount) if data.cod_enabled else 0,
            }
            if code in (9, 10, 11):
                row["recipient_datetime"] = str(now_datetime().replace(microsecond=0))
            if code == 106:
                row["return_date"] = nowdate()
            result.append(row)
        return result

    # --- labels
    def label_url(self, waybills, fmt):
        refs = ",".join(w.provider_ref or "" for w in waybills)
        return f"emulator://label/{fmt}/{refs}"

    def fetch_label(self, waybills, fmt):
        return make_label_pdf(waybills, fmt)

    # --- registries
    def registry_add(self, refs, registry_ref=None, date=None):
        if len(refs) > k.LIMITS["registry_max"]:
            raise ProviderError("У реєстрі може бути не більше 100 ЕН")
        if registry_ref:
            return {"ref": registry_ref, "number": frappe.db.get_value(k.REGISTRY, {"provider_ref": registry_ref}, "number")}
        day = str(getdate(date or nowdate())).replace("-", "")
        count = frappe.db.count(k.REGISTRY, {"number": ["like", f"EMU-{day}-%"]}) + 1
        number = f"EMU-{day}-{count}"
        return {"ref": uid("registry", number), "number": number}

    def registry_remove(self, registry_ref, refs):
        return True

    def registry_delete(self, registry_ref):
        return True

    def registry_url(self, registry_ref):
        return f"emulator://registry/{registry_ref}"

    def create_return(self, waybill):
        number = next_number(prefix="2045000009", table=k.WAYBILL, field="return_number")
        force_scenario(waybill.number, REFUSAL)
        return {"number": number}


register("emulator", k.PROVIDER_NP, EmulatorProvider)


# ---------------------------------------------------------------- the transfer line of the statement
def make_statement_line(waybills, bank_account, operation_date=None, purpose=None):
    """A line of the statement «from Nova Poshta» for received waybills with cash on delivery (docs: «Переказ від НП»):
    the amount is Σ cod_amount − the commission the emulator holds back (1 % + 20 UAH per waybill)."""
    waybills = [frappe.get_doc(k.WAYBILL, w) if isinstance(w, str) else w for w in waybills]
    total = sum(flt(w.cod_amount) for w in waybills)
    amount = round(total - sum(commission_for(w.cod_amount) for w in waybills), 2)
    numbers = ", ".join(w.number for w in waybills)
    counterparty = frappe.db.get_value(k.PROVIDER, k.PROVIDER_NP, "counterparty")
    edrpou = frappe.db.get_value("Counterparty", counterparty, "edrpou") if counterparty else "31316718"
    frappe.flags.bank_import = True  # a line of the statement is written as the exchange processing does
    line = frappe.get_doc({
        "doctype": "Bank Statement Line", "bank_account": bank_account, "operation_date": operation_date or nowdate(),
        "amount": amount, "currency": frappe.db.get_value("Bank Account", bank_account, "currency"),
        "counterparty_code": edrpou, "counterparty_name": 'ТОВ "НОВА ПОШТА"',
        "payment_purpose": purpose or f"Переказ коштів за ЕН {numbers} (післяплата), комісія утримана",
        "external_id": "EMU-" + uid("statement", numbers)[:12],
    })
    return line.insert(ignore_permissions=True)


# ---------------------------------------------------------------- a minimal PDF of the label
def _pdf(pages):
    """A valid PDF with one text stream per page (Helvetica); `pages` is a list of (width, height, [(x, y, size, text)], [bars])."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for width, height, texts, bars in pages:
        content = []
        for x, y, w, h in bars:
            content.append(f"{x} {y} {w} {h} re f")
        for x, y, size, text in texts:
            safe = text.encode("ascii", "replace").decode().replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            content.append(f"BT /F1 {size} Tf {x} {y} Td ({safe}) Tj ET")
        stream = "\n".join(content)
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        content_no = len(objects)
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] /Contents {content_no} 0 R /Resources << /Font << /F1 3 0 R >> >> >>"
        )
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n{body}\nendobj\n".encode("latin-1", "replace")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def make_label_pdf(waybills, fmt):
    """A4: up to 4 labels on a sheet; 100x100 mm: one label per page."""
    size = 100 / 25.4 * 72
    per_sheet = 1 if fmt == "100x100" else 4
    width, height = (size, size) if fmt == "100x100" else (595, 842)
    pages = []
    for start in range(0, max(len(waybills), 1), per_sheet):
        texts, bars = [], []
        for slot, waybill in enumerate(waybills[start:start + per_sheet]):
            top = height - (0 if fmt == "100x100" else (slot // 2) * 421)
            left = 10 if fmt == "100x100" else (slot % 2) * 297 + 10
            number = str(waybill.number or "")
            texts += [
                (left, top - 20, 8, "DEMO - NOT A VALID WAYBILL"), (left, top - 40, 14, number),
                (left, top - 58, 9, f"Seats: {waybill.seats_amount or 1}  Weight: {waybill.weight or 0} kg"),
                (left, top - 72, 9, f"COD: {waybill.cod_amount or 0}" if waybill.cod_enabled else "No cash on delivery"),
            ]
            x = left
            for digit in number:
                bars.append((x, top - 110, 1 + int(digit) % 3, 30))
                x += 4
        pages.append((width, height, texts, bars))
    return _pdf(pages)
