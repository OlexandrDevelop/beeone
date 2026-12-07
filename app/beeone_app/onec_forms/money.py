# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Гроші як у 1С: «Прибутковий касовий ордер» (ПриходныйКассовыйОрдер.ПечатьПКО, загальний макет «КО1_2018»),
«Видатковий касовий ордер» (РасходныйКассовыйОрдер.ПечатьРКО, «КО2_2018»), «Платіжне доручення»
(ПлатежноеПоручениеИсходящее.ПечатьПлатежногоПоручения(Вариант2009 = Истина), «ПлатежноеПоручение_2020»).

Довіреності (1С «Доверенность») у BeeOne немає — макет `dovirenist.mxl` поки без форми.
"""

import frappe
from frappe.utils import flt, getdate

from beeone_app.inventory.storekeeper_prints import MONTHS, number_for_print
from beeone_app.onec_forms import common as c

KO1 = "ko1_2018.mxl"
KO2 = "ko2_2018.mxl"
PAYMENT_ORDER = "platizhne_doruchennia_2020.mxl"
NATIONAL_CURRENCY = "UAH"  # 1С мВалютаРегламентированногоУчета

# кореспондуючий рахунок за видом операції, коли документ без проводок (як у власних формах BeeOne money/print*.py)
RECEIPT_ACCOUNTS = {"customer_payment": "361", "supplier_refund": "631", "advance_holder_return": "372", "from_bank": "333"}
PAYMENT_ACCOUNTS = {"supplier_payment": "631", "customer_refund": "681", "advance_issue": "372", "payroll": "661",
    "to_bank": "333"}


# ------------------------------------------------------------------ спільне
def _date_long_year(value):
    """1С `Формат(Дата, "Л=uk_UA; ДЛФ=ДД")` без «р.» + «року»: «7 грудня 2026 року»."""
    d = getdate(value)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year} року"


def _organization_code(info):
    """1С `УправлениеКонтактнойИнформацией.ПолучитьКодОрганизации`: код за ДРФО (фізособа), інакше за ЄДРПОУ."""
    return info.get("КодПоДРФО") or info.get("КодПоЕДРПОУ") or ""


def _surname_initials(last, first="", middle=""):
    """1С `ОбщегоНазначения.ПолучитьФамилиюИмяОтчество(Ф, И, О)`: «Прізвище І.Б.»."""
    return ((last or "").strip() + " " + "".join(f"{p.strip()[0]}." for p in (first, middle) if p and p.strip())).strip()


def _short_name(full_name):
    parts = (full_name or "").split()
    return _surname_initials(*parts[:3]) if parts else ""


def _employee_short(employee):
    if not employee:
        return ""
    e = frappe.db.get_value("Employee", employee, ["title", "individual"], as_dict=True) or frappe._dict()
    if e.get("individual"):
        p = frappe.db.get_value("Individual", e.individual, ["last_name", "first_name", "middle_name", "full_name"],
            as_dict=True) or frappe._dict()
        if p.get("last_name"):
            return _surname_initials(p.last_name, p.first_name, p.middle_name)
        if p.get("full_name"):
            return _short_name(p.full_name)
    return _short_name(e.get("title"))


def _responsible(doc, kind):
    """1С `ОбщегоНазначения.ОтветственныеЛица(Организация, Дата)` → прізвище й ініціали (керівник, головбух, касир)."""
    from beeone_app.company.responsible import get_responsible

    found = get_responsible(doc.organization, kind, doc.posting_date) or {}
    if found.get("employee"):
        return _employee_short(found["employee"])
    return _short_name(found.get("person_name"))


def _cashier(doc):
    """Касир відповідальних осіб організації; у BeeOne ще касир документа й каси (у 1С їх немає)."""
    return (_responsible(doc, "cashier") or _employee_short(doc.get("cashier"))
        or _employee_short(frappe.db.get_value("Cash Box", doc.get("cash_box"), "cashier") if doc.get("cash_box") else None))


def _corresponding_accounts(doc, cash_side, fallback):
    """1С: рахунки проводок документа, кореспондуючі з рахунком каси (30*), через «, » без повторів; валютна каса —
    без проводок курсової різниці (без валютної суми). Документ без проводок — рахунок за видом операції."""
    other_side = "cr" if cash_side == "dr" else "dr"
    rows = frappe.db.sql(f"""
        select a.code cash_code, o.code other_code, e.currency_amount_{cash_side} currency_amount
        from `tabLedger Entry` e
        join `tabLedger Account` a on a.name = e.account_{cash_side}
        left join `tabLedger Account` o on o.name = e.account_{other_side}
        where e.registrar_type = %s and e.registrar = %s and a.code like '30%%'
        order by e.line_no""", (doc.doctype, doc.name), as_dict=True)
    out = []
    for r in rows:
        if r.cash_code != "301" and not flt(r.currency_amount):
            continue
        if r.other_code and r.other_code not in out:
            out.append(r.other_code)
    if out:
        return ", ".join(out)
    return fallback.get(doc.operation_kind) or (
        frappe.db.get_value("Ledger Account", doc.ledger_account, "code") if doc.get("ledger_account") else "") or ""


# ------------------------------------------------------------------ ПКО
def cash_receipt_parts(doc):
    """1С `ПечатьПКО`: Шапка, СекцияВТомЧисле (ВыводитьНаПечатьСуммуНДС), Подвал."""
    currency = doc.get("currency") or NATIONAL_CURRENCY
    org = c.organization_info(doc.organization)
    amount = flt(doc.document_amount)
    parts = [("Шапка", {
        "КодПоЕДРПОУ": _organization_code(org),
        "ПолноеНаименование": org.get("ПолноеНаименование", ""),
        "НомерОрдера": number_for_print(doc),
        "ДатаДокумента": _date_long_year(doc.posting_date),
        "Счет": _corresponding_accounts(doc, "dr", RECEIPT_ACCOUNTS),
        "Сумма": c.money(amount, currency),
        "ПринятоОт": doc.get("accepted_from") or "",
        "Основание": doc.get("basis") or "",
        "СуммаПрописью": c.amount_in_words(amount, currency),
    })]
    # 1С ВыводитьНаПечатьСуммуНДС: при заповненні Истина для оплати покупця й повернення від постачальника
    if doc.operation_kind in ("customer_payment", "supplier_refund"):
        vat = sum(flt(r.get("vat_amount")) for r in doc.get("payment_details") or [])
        text = c.money(vat, currency) if vat else "0,00 " + c.currency_short(currency).rstrip(".")
        parts.append(("СекцияВТомЧисле", {"ВТомЧисле": text}))
    parts.append(("Подвал", {
        "Приложение": doc.get("attachment") or "",
        "ФИОГлавногоБухгалтера": _responsible(doc, "chief_accountant"),
        "ФИОКассира": _cashier(doc),
    }))
    return parts


# ------------------------------------------------------------------ РКО
def _issued_to(doc):
    """1С: виплата зарплати працівнику / видача підзвітній особі — «Видати» + « (<код за ДРФО>)»."""
    issued = doc.get("issued_to") or ""
    if doc.operation_kind == "advance_issue" or (doc.operation_kind == "payroll" and not doc.get("payroll_sheet")):
        individual = frappe.db.get_value("Employee", doc.advance_holder, "individual") if doc.get("advance_holder") else None
        code = frappe.db.get_value("Individual", individual, "tax_id") if individual else ""
        if code:
            issued += f" ({code})"
    return issued


def cash_payment_parts(doc):
    """1С `ПечатьРКО`: одна область «Шапка»."""
    currency = doc.get("currency") or NATIONAL_CURRENCY
    national = currency == NATIONAL_CURRENCY
    org = c.organization_info(doc.organization)
    amount = flt(doc.document_amount)
    # 1С: Вариант2018 И ВзносНаличнымиВБанк ИЛИ ИнкассацияДенежныхСредств ИЛИ ВыплатаЗаработнойПлатыПоВедомостям —
    # сума словами від руки
    by_hand = doc.operation_kind == "to_bank" or (doc.operation_kind == "payroll" and bool(doc.get("payroll_sheet")))
    if by_hand:
        in_words = "грн      коп." if national else ""
    else:
        in_words = c.amount_in_words(amount, currency)
    return [("Шапка", {
        "ПолноеНаименование": org.get("ПолноеНаименование", ""),
        "КодПоЕДРПОУ": _organization_code(org),
        "ДатаДокументаШапка": _date_long_year(doc.posting_date),
        "НомерОрдера": number_for_print(doc),
        "ДатаДокумента": getdate(doc.posting_date),
        "Счет": _corresponding_accounts(doc, "cr", PAYMENT_ACCOUNTS),
        "Сумма": c.money(amount, currency),
        "Выдать": _issued_to(doc),
        "Основание": doc.get("basis") or "",
        "СуммаПрописью": in_words,
        "Приложение": doc.get("attachment") or "",
        "ФИОРуководителя": _responsible(doc, "head"),
        "ФИОБухгалтера": _responsible(doc, "chief_accountant"),
        "СуммаПрописьюПолучил": "грн      коп." if national else "",
        "ПоДокументу": doc.get("id_document") or "",
        "ФИОКассира": _cashier(doc),
    })]


# ------------------------------------------------------------------ платіжне доручення
def _account(name):
    """1С `СведенияОЮрФизЛице(…, БанковскийСчет)`: НомерСчета (IBAN) і Банк (назва банку)."""
    a = frappe.db.get_value("Bank Account", name, ["iban", "bank"], as_dict=True) if name else None
    if not a:
        return "", ""
    bank = frappe.db.get_value("Bank", a.bank, "title") if a.bank else ""
    return a.iban or "", bank or ""


def _amount_digits(value):
    """1С `ФорматироватьСумму`: «1234,56» без розділення груп (рахунок «сума без копійок» у BeeOne немає)."""
    return f"{flt(value):.2f}".replace(".", ",")


def payment_order_parts(doc):
    """1С `ПечатьПлатежногоПоручения(Истина)` після переходу на IBAN: область «Шапка», 2 примірники."""
    if not doc.get("organization"):
        frappe.throw("Не зазначена організація.")
    # 1С ще відмовляє без контрагента; у BeeOne сплата податків, зарплати й інші списання без контрагента — отримувач
    # лишається порожнім (дописується від руки)
    if not doc.get("bank_account"):
        frappe.throw("Не зазначений розрахунковий рахунок.")
    currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency") or doc.get("currency")
    if (currency or NATIONAL_CURRENCY) != NATIONAL_CURRENCY:
        frappe.throw("Для документа у валюті передбачена інша друкована форма.")

    org = c.organization_info(doc.organization, doc.bank_account)
    payer_iban, payer_bank = _account(doc.bank_account)
    receiver_iban, receiver_bank = _account(doc.get("counterparty_bank_account"))
    cp = (frappe.db.get_value("Counterparty", doc.counterparty, ["full_name", "counterparty_name", "edrpou"],
        as_dict=True) if doc.get("counterparty") else None) or frappe._dict()
    d = getdate(doc.posting_date)
    amount = flt(doc.document_amount)
    params = {
        "НомерПП": (doc.get("bank_document_number") or "").strip() or number_for_print(doc),
        "ДатаДокумента": f'"{d.day:02d}" {MONTHS[d.month - 1]} {d.year} р.',
        "СуммаПлатежа": _amount_digits(amount),
        # 1С ЧислоПрописью(Сумма, "Л=uk_UA; ДП=Ложь", ПараметрыПрописиНаУкраинском): копійки цифрами
        "СуммаПрописью": c.amount_in_words(amount, NATIONAL_CURRENCY),
        "Плательщик": org.get("ПолноеНаименование", ""),
        "КодПоЕДРПОУ": _organization_code(org),
        "БанкПлательщика": payer_bank,
        "НомерСчетаПлательщика": payer_iban,
        "Получатель": cp.get("full_name") or cp.get("counterparty_name") or doc.get("counterparty") or "",
        "ПолучательЕДРПОУ": cp.get("edrpou") or "",
        "БанкПолучателя": receiver_bank,
        "НомерСчетаПолучателя": receiver_iban,
        "НазначениеПлатежа": (doc.get("payment_purpose") or "").strip(),
    }
    # 1С: КолВо = 2 примірники (ВвестиЧисло, типово 2)
    return [("Шапка", params), ("Шапка", params)]


FORMS = {
    "cash_receipt": (cash_receipt_parts, KO1, None),
    "cash_payment": (cash_payment_parts, KO2, None),
    "payment_order": (payment_order_parts, PAYMENT_ORDER, None),
}
