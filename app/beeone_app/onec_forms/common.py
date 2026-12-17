# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Спільне для друкованих форм основних документів «як у 1С» (docs/компанія/друковані-форми-1с.md).

Розмітка — макети конфігурації 1С користувача (УТП для України 1.2, `templates/*.mxl`, бінарно точні копії з
вивантаження бази `1Cv8.dt`); заповнення — перенесені процедури друку 1С. Тут — перенесені загальні модулі 1С:
`ФормированиеПечатныхФорм.ОписаниеОрганизации`, `.ДополнительнаяИнформация`,
`УправлениеКонтактнойИнформацией.СведенияОЮрФизЛице`, `ОбщегоНазначения.ФорматСумм`, `.СформироватьСуммуПрописью`,
`.СформироватьЗаголовокДокумента`, `.ДанныеФизЛица`.
"""

import os

import frappe
from frappe.utils import flt, getdate

from beeone_app.core import mxl
from beeone_app.inventory.storekeeper_prints import MONTHS, number_for_print

TEMPLATES = os.path.join(os.path.dirname(__file__), "templates")
_CACHE: dict = {}


def template(name):
    """Розібраний макет 1С (кеш процесу: макети — файли застосунку)."""
    if name not in _CACHE:
        _CACHE[name] = mxl.parse(os.path.join(TEMPLATES, name))
    return _CACHE[name]


# ------------------------------------------------------------------ числа, дати, суми
def money(value, currency=None):
    """1С `ФорматСумм(Сумма, Валюта)`: «1 234,56» (+ « грн.» з валютою)."""
    text = mxl.format_value(flt(value), "ЧЦ=15;ЧДЦ=2;ЧН=0,00")
    if currency:
        text += " " + currency_short(currency)
    return text


def currency_short(currency):
    return {"UAH": "грн.", "USD": "дол.", "EUR": "євро"}.get((currency or "").upper(), currency or "")


def amount_in_words(value, currency="UAH"):
    """1С `СформироватьСуммуПрописью`: «Одна тисяча двісті гривень 34 копійки»."""
    from beeone_app.company.doctype.currency.currency_words import amount_in_words_uk

    text = amount_in_words_uk(flt(value), currency or "UAH") or ""
    return text[:1].upper() + text[1:]


def date_long(value):
    """«07 грудня 2026»."""
    d = getdate(value)
    return f"{d.day:02d} {MONTHS[d.month - 1]} {d.year}"


def date_short(value):
    return getdate(value).strftime("%d.%m.%Y") if value else ""


def document_title(doc, title):
    """1С `СформироватьЗаголовокДокумента`: «<назва> № <номер> від дд ММММ гггг р.»."""
    return f"{title} № {number_for_print(doc)} від {date_long(doc.posting_date)} р."


# ------------------------------------------------------------------ сведения о юр/физ лице
def _bank_presentation(account):
    """1С `ПредставлениеБанковскогоСчета`: «п/р UA…, у банку <банк>, МФО <мфо>»."""
    if not account:
        return ""
    row = frappe.db.get_value("Bank Account", account, ["iban", "bank"], as_dict=True)
    if not row or not row.iban:
        return ""
    bank = frappe.db.get_value("Bank", row.bank, "title") if row.bank else ""
    parts = [f"п/р {row.iban}"]
    if bank:
        parts.append(f"у банку {bank}")
    if row.bank:
        parts.append(f"МФО {row.bank}")  # ідентифікатор банку — його МФО
    return ", ".join(parts)


def organization_info(name, bank_account=None):
    """1С `СведенияОЮрФизЛице(Организация, Дата, , БанковскийСчет)`."""
    if not name:
        return {}
    o = frappe.db.get_value("Organization", name, "*", as_dict=True) or frappe._dict()
    account = bank_account or o.get("main_bank_account")
    fop = o.get("legal_entity_kind") == "individual_entrepreneur"
    return {
        "ПолноеНаименование": o.get("full_name") or o.get("title") or name,
        "Представление": o.get("title") or name,
        "КодПоЕДРПОУ": "" if fop else (o.get("edrpou") or ""),
        "КодПоДРФО": o.get("rnokpp") if fop else "",
        "ИНН": o.get("vat_number") or "",
        "ЮридическийАдрес": o.get("legal_address") or "",
        "ФактическийАдрес": o.get("actual_address") or o.get("legal_address") or "",
        "Телефоны": o.get("phone") or "",
        "ПредставлениеБанковскогоСчета": _bank_presentation(account),
    }


def counterparty_info(name, bank_account=None):
    """1С `СведенияОЮрФизЛице(Контрагент, Дата)`."""
    if not name:
        return {}
    c = frappe.db.get_value("Counterparty", name, "*", as_dict=True) or frappe._dict()
    fop = c.get("counterparty_kind") == "sole_proprietor"
    individual = c.get("counterparty_kind") == "individual"
    return {
        "ПолноеНаименование": c.get("full_name") or c.get("counterparty_name") or name,
        "Представление": c.get("counterparty_name") or name,
        "КодПоЕДРПОУ": "" if (fop or individual) else (c.get("edrpou") or ""),
        "КодПоДРФО": (c.get("edrpou") or c.get("itn") or "") if fop else "",
        "ИНН": c.get("itn") if not fop else "",
        "ЮридическийАдрес": c.get("legal_address") or "",
        "ФактическийАдрес": c.get("legal_address") or "",
        "Телефоны": c.get("main_phone") or "",
        "ПредставлениеБанковскогоСчета": _bank_presentation(bank_account or c.get("main_bank_account")),
    }


PREFIXES = {
    "КодПоЕДРПОУ": "код за ЄДРПОУ ",
    "КодПоДРФО": " код за ДРФО ",
    "ИНН": "ІПН ",
    "НомерСвидетельства": "№ свід. ",
    "Телефоны": "тел.: ",
    "НомерСчета": "п/р ",
    "Банк": "у банку ",
    "МФО": "МФО ",
}


def describe(info, fields="", with_prefix=True):
    """1С `ОписаниеОрганизации(Сведения, Список)`: значення через «, », «/» у списку — новий рядок."""
    if not fields:
        fields = "ПолноеНаименование,НаименованиеДСТУ,ИНН,ЮридическийАдрес,ФактическийАдрес,Телефоны,НомерСчета,Банк,МФО,КодПоЕДРПОУ"
    fields = fields.replace("НомерСчета,Банк,МФО", "ПредставлениеБанковскогоСчета")
    out, new_line = "", False
    for name in [f for f in fields.split(",") if f != ""]:
        name = name.strip()
        if name == "/":
            new_line = True
            continue
        value = (str(info.get(name) or "")).strip()
        if not value:
            continue
        prefix = PREFIXES.get(name, "") if with_prefix else ""
        if not out:
            prefix = prefix[:1].upper() + prefix[1:]
        elif new_line:
            out += ",\n"
        else:
            out += ", "
        new_line = False
        out += prefix + value
    return out.strip()


# ------------------------------------------------------------------ дополнительная информация
def contract_for_print(contract):
    """1С `ДоговорНаименованиеДляПечати`: «№ <номер> від дд.мм.гггг» або назва договору."""
    if not contract:
        return ""
    c = frappe.db.get_value("Counterparty Contract", contract, ["contract_name", "contract_number", "contract_date"],
        as_dict=True) or frappe._dict()
    text = f"№ {c.contract_number.strip()}" if c.get("contract_number") else (c.get("contract_name") or "")
    if c.get("contract_date"):
        text += f" від {date_short(c.contract_date)}"
    return text


def document_presentation(doctype, name):
    """1С `Локализация.ПолучитьЛокализованноеПредставление(Документ)`: «Замовлення покупця № … від дд.мм.гггг …»."""
    if not name:
        return ""
    row = frappe.db.get_value(doctype, name, ["name", "number", "posting_date", "organization"], as_dict=True)
    if not row:
        return name
    return f"{frappe._(doctype, lang='uk')} {row.number or name} від {date_short(row.posting_date)}"


def additional_info(pairs):
    """1С `ДополнительнаяИнформация`: рядки області «ДопИнформация» — [(назва, значення)], порожні пропускаються."""
    return [{"НазваниеПараметра": label, "ЗначениеПараметра": value} for label, value in pairs if value]


# ------------------------------------------------------------------ особы
def person_position_name(employee=None, user=None):
    """1С `ДанныеФизЛица` → «<посада> <прізвище ім'я по батькові>»."""
    if employee:
        e = frappe.db.get_value("Employee", employee, ["title", "individual"], as_dict=True) or frappe._dict()
        full = frappe.db.get_value("Individual", e.individual, "full_name") if e.get("individual") else None
        return (full or e.get("title") or "").strip()
    if user:
        return (frappe.db.get_value("User", user, "full_name") or "").strip()
    return ""


# ------------------------------------------------------------------ рендер
def render(template_name, parts, page=None):
    """HTML-фрагмент для друкованої форми Frappe (Jinja): макет 1С + CSS сторінки з макета."""
    tpl = template(template_name)
    page_obj = mxl.Page(**page) if page else None
    body = mxl.render_fragment(tpl, parts)
    css = mxl.page_css(tpl, page_obj)
    pdf_opts = mxl.pdf_page_options(page_obj)
    reset = ".print-format{padding:0!important;margin:0!important;max-width:none!important;width:auto!important}"
    return f'<style>{css}{pdf_opts}{reset}</style><div class="mxl-doc">{body}</div>'
