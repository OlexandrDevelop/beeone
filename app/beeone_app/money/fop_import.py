# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Перехід на BeeOne з іншого сервісу (Taxer та ін.): імпорт доходів і клієнтів таблицею (docs/фоп/режим-фоп.md §6.2а).

Джерело — файл XLSX/CSV (поле `file_url`) або рядки, вставлені з буфера (`text`, розділювач — табуляція, `;` або `,`).
Файл читає той самий загальний парсер, що й банківські виписки (`bank_exchange/parsers/generic.read_records` +
`file_check.parse_date / parse_amount`), без другого парсера. Спершу — перегляд (`*_preview`, нічого не пише), потім запис
(`*_import`, який заново розбирає джерело на сервері).

Дохід записується через `fop_income.add_income` — так само, як уведений вручну: Cash / Bank Receipt `customer_payment`,
запис книги, ліміт і податки. Валюта — за курсом НБУ на дату надходження (ПКУ п. 292.15). Дубль: та сама дата + сума +
валюта + контрагент уже є серед проведених надходжень від клієнтів; однакові рядки файлу рахуються окремо (повторний
імпорт того самого файлу не додає нічого).
Клієнти створюються тим самим кодом, що й на екрані «Виставити рахунок» (`fop_invoice._new_counterparty`).
"""

from __future__ import annotations

import csv
import io
from collections import Counter

import frappe
from frappe import _
from frappe.utils import flt, getdate, today

from beeone_app.money import fop_bank, fop_income
from beeone_app.money.bank_exchange import file_check as fc
from beeone_app.money.bank_exchange.parsers import generic

MAX_ROWS = 2000
OK, DUPLICATE, ERROR = "ok", "duplicate", "error"

# заголовки колонок (нижній регістр) → поле
HEADERS = {
    "income": {
        "date": ("дата", "дата надходження", "дата отримання", "date"),
        "amount": ("сума", "сума доходу", "дохід", "amount", "sum"),
        "currency": ("валюта", "currency"),
        "party": ("від кого", "контрагент", "клієнт", "платник", "замовник", "customer", "from"),
        "comment": ("коментар", "призначення", "опис", "примітка", "comment", "note"),
        "payment": ("спосіб", "як отримано", "рахунок/готівка", "тип", "payment", "method"),
    },
    "clients": {
        "name": ("назва", "клієнт", "контрагент", "найменування", "name"),
        "code": ("єдрпоу", "рнокпп", "єдрпоу/рнокпп", "код", "іпн", "edrpou", "code"),
        "iban": ("iban", "р/р", "рахунок"),
        "email": ("пошта", "email", "e-mail", "ел. пошта"),
    },
}
ORDER = {"income": ("date", "amount", "currency", "party", "comment", "payment"), "clients": ("name", "code", "iban", "email")}
TEMPLATE_HEAD = {
    "income": "Дата;Сума;Валюта;Від кого;Коментар;Спосіб",
    "clients": "Назва;ЄДРПОУ/РНОКПП;IBAN;Пошта",
}
CURRENCY_ALIASES = {"₴": "UAH", "ГРН": "UAH", "ГРИВНЯ": "UAH", "$": "USD", "€": "EUR"}


# --- reading ---------------------------------------------------------------------------------------------------------


def template(kind="income") -> str:
    """Рядок-заголовок таблиці для завантаження (CSV, `;`)."""
    fop_bank.check_access()
    return TEMPLATE_HEAD[_kind(kind)] + "\n"


def _kind(kind):
    if kind not in HEADERS:
        frappe.throw(_("Невідомий вид імпорту"))
    return kind


def _read(kind, text=None, file_url=None) -> list[dict]:
    """Records {field: raw value, "_row": n} of the file or of the pasted text."""
    if file_url:
        file = frappe.get_doc("File", {"file_url": file_url})
        file.check_permission("read")
        content = file.get_content()
        content = content.encode() if isinstance(content, str) else content
        if len(content) > fc.MAX_SIZE:
            frappe.throw(_(fc.MESSAGE_SIZE))
        suffix = (file.file_name or "").rsplit(".", 1)[-1].lower()
        if suffix not in ("csv", "xlsx"):
            frappe.throw(_("Завантажте файл XLSX або CSV"))
        records = generic.read_records(content, file.file_name)
        keys = list(records[0]) if records else []
        mapping = _header_map(kind, keys)
        positional = False
    else:
        records, mapping, positional = _paste(kind, text)
    if not records:
        frappe.throw(_("Таблиця порожня"))
    if len(records) > MAX_ROWS:
        frappe.throw(_("Забагато рядків (максимум {0})").format(MAX_ROWS))
    required = ("date", "amount") if kind == "income" else ("name",)
    if any(f not in mapping for f in required):
        frappe.throw(_("Не знайдено колонок: {0}. Скористайтеся шаблоном таблиці").format(", ".join(f for f in required if f not in mapping)))
    out = []
    for i, record in enumerate(records, 1):
        row = {field: ("" if record.get(column) is None else record.get(column)) for field, column in mapping.items()}
        row["_row"] = i
        out.append(row)
    return out


def _header_map(kind, keys) -> dict:
    mapping = {}
    for key in keys:
        low = str(key or "").strip().lower()
        for field, names in HEADERS[kind].items():
            if low in names and field not in mapping:
                mapping[field] = key
    return mapping


def _paste(kind, text):
    text = (text or "").strip("\n\r")
    if not text.strip():
        frappe.throw(_("Вставте рядки таблиці або завантажте файл"))
    first = text.splitlines()[0]
    delimiter = "\t" if "\t" in first else (";" if first.count(";") >= first.count(",") and ";" in first else ",")
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), delimiter=delimiter) if any(c.strip() for c in r)]
    head = rows[0]
    mapping = _header_map(kind, head)
    required = ("date", "amount") if kind == "income" else ("name",)
    if all(f in mapping for f in required):
        return [dict(zip(head, r)) for r in rows[1:]], mapping, False
    # without a header: the columns are in the order of the template
    order = ORDER[kind]
    keys = [str(i) for i in range(len(order))]
    return [dict(zip(keys, r)) for r in rows], dict(zip(order, keys)), True


# --- income ----------------------------------------------------------------------------------------------------------


def income_preview(text=None, file_url=None, organization=None) -> dict:
    fop_bank.check_access()
    org = fop_bank.organization_of(organization)
    rows = _income_rows(org, _read("income", text, file_url))
    return {"rows": rows, "summary": _summary(rows)}


def income_import(text=None, file_url=None, organization=None) -> dict:
    """Записує рядки зі статусом `ok`; дублікати пропускає; помилка рядка не зупиняє решту."""
    fop_bank.check_access()
    org = fop_bank.organization_of(organization)
    rows = _income_rows(org, _read("income", text, file_url))
    for row in rows:
        if row["status"] != OK:
            continue
        frappe.db.savepoint("fop_import_row")
        size = _logged()
        try:
            party = _customer(row["party"], create=True) if row["party"] else None
            result = fop_income.add_income(
                row["amount"], org, row["payment"], row["date"], party, comment=row["comment"] or None, currency=row["currency"]
            )
            row["document"] = result["document"]
        except Exception as error:
            frappe.db.rollback(save_point="fop_import_row")
            row["status"], row["message"] = ERROR, _clean(error)
            _forget(size)
    summary = _summary(rows)
    return {
        "rows": rows,
        "added": summary[OK],
        "skipped": summary[DUPLICATE],
        "failed": summary[ERROR],
        "summary": summary,
    }


def _forget(size):
    """A caught `frappe.throw` leaves its text in the message log, and the page would show it as a pop-up."""
    log = getattr(frappe.local, "message_log", None)
    if log is not None and len(log) > size:
        del log[size:]


def _logged() -> int:
    return len(getattr(frappe.local, "message_log", None) or [])


def _clean(error) -> str:
    return frappe.utils.strip_html(str(getattr(error, "message", None) or error))[:300]


def _summary(rows) -> dict:
    counts = Counter(r["status"] for r in rows)
    return {OK: counts[OK], DUPLICATE: counts[DUPLICATE], ERROR: counts[ERROR]}


def _income_rows(org, records) -> list[dict]:
    rows = [_income_row(org, r) for r in records]
    existing = _existing_income(org, {r["date"] for r in rows if r["date"]})
    seen = Counter()
    for row in rows:
        if row["status"] != OK:
            continue
        cp = _customer(row["party"]) if row["party"] else _retail()
        key = (row["date"], flt(row["amount"], 2), row["currency"], cp)
        seen[key] += 1
        if cp and seen[key] <= existing[key]:
            row["status"], row["message"] = DUPLICATE, _("Такий дохід уже є — пропущено")
    return rows


def _income_row(org, record) -> dict:
    size = _logged()
    row = {"row": record["_row"], "date": None, "amount": None, "currency": "UAH", "party": "", "comment": "", "payment": "bank",
           "status": OK, "message": "", "amount_uah": None, "explain": ""}
    try:
        day = fc.parse_date(record.get("date"))
        if day > getdate(today()):
            frappe.throw(_("Дата в майбутньому"))
        row["date"] = str(day)
        row["amount"] = fc.parse_amount(record.get("amount"))
        if row["amount"] <= 0:
            frappe.throw(_("Сума має бути більшою за нуль"))
        currency = str(record.get("currency") or "").strip().upper() or "UAH"
        row["currency"] = CURRENCY_ALIASES.get(currency, currency)
        if not frappe.db.exists("Currency", row["currency"]):
            frappe.throw(_("Невідома валюта «{0}»").format(currency))
        row["party"] = str(record.get("party") or "").strip()
        row["comment"] = str(record.get("comment") or "").strip()[:300]
        row["payment"] = _payment(record.get("payment"))
        info = fop_income.conversion(row["amount"], row["currency"], row["date"])
        if info["amount_uah"] is None:
            frappe.throw(info["text"])
        row["amount_uah"], row["explain"] = info["amount_uah"], info["text"]
        fop_income._target(org, row["payment"], row["currency"])
    except frappe.ValidationError as error:
        row["status"], row["message"] = ERROR, _clean(error)
        _forget(size)
    return row


def _payment(value) -> str:
    text = str(value or "").strip().lower()
    if not text or any(w in text for w in ("рахун", "банк", "картк", "bank", "card", "iban")):
        return "bank"
    if any(w in text for w in ("готів", "каса", "кас", "cash")):
        return "cash"
    frappe.throw(_("Спосіб «{0}»: напишіть «рахунок» або «готівка»").format(value))


def _retail():
    from beeone_app.counterparties.data import retail_customer

    return retail_customer()


def _customer(text, create=False):
    """Existing counterparty by the code (ЄДРПОУ / РНОКПП) or the exact name; created as a customer when `create`."""
    from beeone_app.sales import fop_invoice

    text = (text or "").strip()
    found = None
    if text.isdigit():
        found = frappe.db.get_value("Counterparty", {"edrpou": text, "deletion_mark": 0}) or frappe.db.get_value("Counterparty", {"itn": text, "deletion_mark": 0})
    else:
        found = _by_name(text)
    if found:
        return fop_invoice._customer(found) if create else found
    if not create:
        return None
    return fop_invoice._new_counterparty({"name": text, "code": ""})


def _by_name(name):
    rows = frappe.get_all("Counterparty", filters={"counterparty_name": name, "deletion_mark": 0, "is_group": 0}, pluck="name", limit=1)
    return rows[0] if rows else None


def _existing_income(org, dates) -> Counter:
    existing = Counter()
    if not dates:
        return existing
    for doctype in fop_income.RECEIPTS:
        for d in frappe.get_all(
            doctype,
            filters={"organization": org, "docstatus": 1, "operation_kind": "customer_payment", "posting_date": ["in", sorted(dates)]},
            fields=["posting_date", "document_amount", "currency", "counterparty"],
        ):
            existing[(str(d.posting_date)[:10], flt(d.document_amount, 2), d.currency, d.counterparty)] += 1
    return existing


# --- clients ---------------------------------------------------------------------------------------------------------


def clients_preview(text=None, file_url=None) -> dict:
    fop_bank.check_access()
    rows = _client_rows(_read("clients", text, file_url))
    return {"rows": rows, "summary": _summary(rows)}


def clients_import(text=None, file_url=None) -> dict:
    """Створює клієнтів (контрагентів-покупців), яких ще немає; наявних пропускає, не змінюючи."""
    fop_bank.check_access()
    from beeone_app.sales import fop_invoice

    rows = _client_rows(_read("clients", text, file_url))
    for row in rows:
        if row["status"] != OK:
            continue
        frappe.db.savepoint("fop_import_row")
        size = _logged()
        try:
            row["counterparty"] = fop_invoice._new_counterparty({"name": row["name"], "code": row["code"], "email": row["email"]})
            if row["iban"]:
                row["message"] = _add_iban(row["counterparty"], row["iban"])
        except Exception as error:
            frappe.db.rollback(save_point="fop_import_row")
            row["status"], row["message"] = ERROR, _clean(error)
            _forget(size)
    summary = _summary(rows)
    return {"rows": rows, "added": summary[OK], "skipped": summary[DUPLICATE], "failed": summary[ERROR], "summary": summary}


def _client_rows(records) -> list[dict]:
    rows, seen = [], set()
    for record in records:
        size = _logged()
        row = {"row": record["_row"], "name": _text(record.get("name")), "code": _text(record.get("code")).replace(" ", ""),
               "iban": fc.normalize_iban(record.get("iban")), "email": _text(record.get("email")), "status": OK, "message": ""}
        try:
            if not row["name"]:
                frappe.throw(_("Вкажіть назву клієнта"))
            if row["code"]:
                _check_code(row["code"])
            if row["iban"] and not (row["iban"].startswith("UA") and len(row["iban"]) == 29):
                frappe.throw(_("IBAN має починатися з UA і мати 29 символів"))
            if row["email"] and "@" not in row["email"]:
                frappe.throw(_("Некоректна пошта"))
            key = row["code"] or row["name"].casefold()
            if key in seen or _client_exists(row):
                row["status"], row["message"] = DUPLICATE, _("Такий клієнт уже є — пропущено")
            seen.add(key)
        except frappe.ValidationError as error:
            row["status"], row["message"] = ERROR, _clean(error)
            _forget(size)
        rows.append(row)
    return rows


def _check_code(code):
    """ЄДРПОУ (8 цифр) або РНОКПП (10 цифр) із контрольною цифрою — як перевіряє картка контрагента."""
    from beeone_app.counterparties.codes import _digits, _passes
    from beeone_app.core.localization import validate_edrpou, validate_rnokpp

    if _digits(code, 8) and _passes(validate_edrpou, code):
        return
    if _digits(code, 10) and _passes(validate_rnokpp, code):
        return
    frappe.throw(_("Код «{0}» некоректний: ЄДРПОУ має 8 цифр, РНОКПП — 10 (з перевіркою контрольної цифри)").format(code))


def _text(value) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # a code of XLSX loses `.0`
    return str(value if value is not None else "").strip()


def _client_exists(row) -> bool:
    if row["code"]:
        return bool(frappe.db.exists("Counterparty", {"edrpou": row["code"], "deletion_mark": 0}) or frappe.db.exists("Counterparty", {"itn": row["code"], "deletion_mark": 0}))
    return bool(_by_name(row["name"]))


def _add_iban(counterparty, iban) -> str:
    bank = frappe.db.get_value("Bank", {"mfo": iban[4:10]}, "name")
    if not bank:
        return _("IBAN не додано: банк з МФО {0} немає в довіднику").format(iban[4:10])
    frappe.get_doc(
        {"doctype": "Bank Account", "owner_type": "counterparty", "owner_doctype": "Counterparty", "owner": counterparty, "iban": iban, "bank": bank, "title": iban}
    ).insert()
    return ""
