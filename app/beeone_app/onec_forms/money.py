# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Гроші як у 1С: «Прибутковий касовий ордер» (ПриходныйКассовыйОрдер.ПечатьПКО, загальний макет «КО1_2018»),
«Видатковий касовий ордер» (РасходныйКассовыйОрдер.ПечатьРКО, «КО2_2018»), «Платіжне доручення»
(ПлатежноеПоручениеИсходящее.ПечатьПлатежногоПоручения(Вариант2009 = Истина), «ПлатежноеПоручение_2020»).

Довіреності (1С «Доверенность») у BeeOne немає — макет `dovirenist.mxl` поки без форми.

T-3067: «Авансовий звіт» (АвансовыйОтчет.ПечатьАвансовогоОтчетаБух, макети за датою звіту), «Список серійних номерів» і
«Надходження на роздрібні склади в цінах АТТ» авансового звіту, «Заявка на витрачання коштів»
(ЗаявкаНаРасходованиеСредств.ПечатьЗаявки), «Платіжне доручення, стара версія» (ПечатьПлатежногоПоручения(Ложь),
загальний макет «ПлатежноеПоручение»), платіжне доручення в валюті (ПечатьПлатежногоПорученияВВалюте) і «Відомість
перерахування зарплати» (ПечатьОтчетаПоЗарплате).
"""

import datetime

import frappe
from frappe.utils import flt, getdate

from beeone_app.inventory.storekeeper_prints import MONTHS, number_for_print
from beeone_app.onec_forms import common as c
from beeone_app.onec_forms.sales import _item_title, _variant_suffix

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


# ------------------------------------------------------------------ відповідні особи, ПІБ
def _full_name(employee):
    """«Прізвище Ім'я По батькові» працівника (1С `ФИОФизЛиц`: Фамилия + Имя + Отчество, інакше найменування фізособи)."""
    if not employee:
        return ""
    e = frappe.db.get_value("Employee", employee, ["title", "individual"], as_dict=True) or frappe._dict()
    p = (frappe.db.get_value("Individual", e.individual, ["last_name", "first_name", "middle_name", "full_name"],
        as_dict=True) if e.get("individual") else None) or frappe._dict()
    if p.get("last_name"):
        return " ".join(x for x in (p.last_name, p.first_name, p.middle_name) if x)
    return p.get("full_name") or e.get("title") or ""


def _responsible_full(doc, kind):
    """Як у 1С `ПлатежноеПоручениеИсходящее.ПечатьОтчетаПоЗарплате`: ФІО відповідальної особи повністю."""
    from beeone_app.company.responsible import get_responsible

    found = get_responsible(doc.organization, kind, doc.posting_date) or {}
    if found.get("employee"):
        return _full_name(found["employee"])
    return found.get("person_name") or ""


def _account_code(value):
    """Код рахунку плану рахунків за назвою запису «Ledger Account» (рахунок правила проведення може бути кодом)."""
    if not value:
        return ""
    return frappe.db.get_value("Ledger Account", value, "code") or frappe.db.get_value(
        "Ledger Account", {"code": value}, "code") or value


# ------------------------------------------------------------------ Авансовий звіт (АвансовыйОтчет)
ADVANCE_REPORT_TEMPLATES = (
    # (до дати, макет, Вариант04002014, Вариант19042016, Вариант01072023) — як `Печать…Бух` 1С за датою документа
    (datetime.date(2011, 1, 31), "avansovyi_zvit_bukh.xml", False, False, False),
    (datetime.date(2013, 1, 25), "avansovyi_zvit_2011.xml", False, False, False),
    (datetime.date(2015, 11, 6), "avansovyi_zvit_2014.xml", True, False, False),
    (datetime.date(2016, 4, 19), "avansovyi_zvit_2015.xml", True, False, False),
    (datetime.date(2023, 7, 13), "avansovyi_zvit_2016.xml", True, True, False),
    (None, "avansovyi_zvit_2023.xml", True, True, True),
)
OLD_VARIANT = "avansovyi_zvit_bukh.xml"  # `ВариантДо01012011`: проводки двома списками Дт/Кт по 5


def advance_report_variant(doc):
    d = getdate(doc.posting_date)
    for limit, name, v2014, v2016, v2023 in ADVANCE_REPORT_TEMPLATES:
        if limit is None or d < limit:
            return name, v2014, v2016, v2023
    raise AssertionError  # pragma: no cover


def _kopecks(value):
    """1С: ЦелСумма, КопСумма — «00»-копійки; нульова сума — порожні комірки."""
    amount = round(flt(value), 2)
    whole = int(amount)
    kop = round(100 * (amount - whole))
    if kop == 0:
        kop = "" if whole == 0 else "00"
    elif kop < 10:
        kop = f"0{kop}"
    else:
        kop = str(kop)
    return ("" if amount == 0 else str(whole)), kop


def _holder_balance(doc):
    """1С `Хозрасчетный.Остатки(ДатаИтогов, 372…, Организация, Субконто1 = Сотрудник [, Валюта])`: сальдо розрахунків з
    підзвітною особою на дату звіту без руху самого звіту; у BeeOne це регістр «Розрахунки з підзвітними особами»
    (рахунок 372) — Дт-сальдо додатне (залишок авансу), Кт-сальдо від'ємне (перевитрата)."""
    value = frappe.db.sql("""select coalesce(sum(amount_currency), 0) from `tabAdvance Holder Settlements`
        where organization = %s and employee = %s and currency = %s and posting_date <= %s
            and not (registrar_type = 'Expense Report' and registrar = %s)""",
        (doc.organization, doc.advance_holder, doc.currency, getdate(doc.posting_date), doc.name))
    return flt(value[0][0], 2)


ISSUE_DOCUMENT_KINDS = {"Cash Payment": ("Видатковий касовий ордер", "number"),
    "Bank Payment": ("Платіжне доручення вихідне", "bank_document_number")}


def _advance_rows(doc):
    """Авансові документи звіту: (подання, повна сума документа) — 1С `ВыданныеАвансы`, сума — `СуммаПлатежа` ордера/ПП."""
    rows = []
    for r in doc.get("advance_payments") or []:
        kind, field = ISSUE_DOCUMENT_KINDS.get(r.issue_document_type, (None, None))
        values = (frappe.db.get_value(r.issue_document_type, r.issue_document, ["number", "posting_date", "document_amount",
            *([field] if field and field != "number" else [])], as_dict=True)
            if r.issue_document_type and r.issue_document and kind else None)
        if values:
            number = (values.get(field) or values.number or r.issue_document)
            text = f"{kind} №{number} від {values.posting_date.strftime('%d.%m.%Y') if values.posting_date else ''}"
            rows.append((text, flt(values.document_amount)))
        else:
            rows.append((f"{frappe._(r.issue_document_type or 'Документ', lang='uk')} {r.issue_document or ''}".strip(),
                flt(r.balance_before)))
    return rows


def _supplier_document(doctype, name):
    """Вхідний документ підтвердження витрат: вид, номер, дата (1С `ВидДокВходящий`, `НомерВходящегоДокумента`)."""
    if not (doctype and name):
        return "", name or "", None
    values = frappe.db.get_value(doctype, name, ["number", "posting_date"], as_dict=True) or frappe._dict()
    return frappe._(doctype, lang="uk"), values.get("number") or name, values.get("posting_date")


def _report_lines(doc):
    """Рядки таблиці «Товари/Оплата постачальникам/Прочее» 1С, згорнуті за документом підтвердження (запит `ЗапросТовары`)."""
    from beeone_app.ledger.postings import common as posting
    from beeone_app.ledger.resolver import account_for

    includes = bool(doc.get("amount_includes_vat"))
    lines = {}

    def add(key, row_values, gross, vat):
        # 1С `ПоОтчету`: сума документа з ПДВ, якщо «Сума включає ПДВ», інакше без ПДВ (ПДВ додається в підсумку)
        g = lines.setdefault(key, {**row_values, "ПоОтчету": 0.0, "СуммаНДС": 0.0})
        g["ПоОтчету"] += gross if includes else gross - vat
        g["СуммаНДС"] += vat

    for r in doc.get("inventory") or []:
        if not r.get("item"):
            continue
        gross = flt(r.get("total")) or flt(r.get("amount")) + flt(r.get("vat_amount"))
        try:
            account = account_for("stock", doc.organization, obj=r.item, warehouse=doc.get("warehouse")).account
        except Exception:
            account = ""
        title = _item_title(r.item) + _variant_suffix(r.get("item_variant"))
        number = (r.get("supplier_document") or "").strip()
        add(("inv", title, number, r.get("supplier"), account), {
            "Содержание": "", "Номенклатура": title, "Номер": number, "Дата": None, "Контрагент": r.get("supplier"),
            "ВидДок": "", "Счет": _account_code(account)}, gross, flt(r.get("vat_amount")))
    for r in doc.get("expenses") or []:
        gross = flt(r.get("total")) or flt(r.get("amount")) + flt(r.get("vat_amount"))
        try:
            account = posting.expense_account(doc, r.get("income_expense_item"), r)
        except Exception:
            account = r.get("expense_account") or ""
        item_title = (frappe.db.get_value("Income Expense Item", r.income_expense_item, "title")
            if r.get("income_expense_item") else "") or ""
        number = (r.get("supplier_document") or "").strip()
        content = (r.get("description") or "").strip()
        add(("exp", item_title, content, number, r.get("supplier"), account), {
            "Содержание": content, "Номенклатура": item_title, "Номер": number, "Дата": None,
            "Контрагент": r.get("supplier"), "ВидДок": "", "Счет": _account_code(account)}, gross, flt(r.get("vat_amount")))
    entries = frappe.db.sql("""select a.code dr, e.amount from `tabLedger Entry` e
        left join `tabLedger Account` a on a.name = e.account_dr
        where e.registrar_type = %s and e.registrar = %s and e.rule_code = 'АЗ-3' order by e.line_no""",
        (doc.doctype, doc.name), as_dict=True)
    for r in doc.get("supplier_payments") or []:
        kind, number, date = _supplier_document(r.get("settlement_document_type"), r.get("settlement_document"))
        base = frappe.utils.flt(r.get("payment_amount"))
        code = ""
        for e in entries:  # рахунок розрахунків — Дт проведення АЗ-3 з сумою рядка
            if abs(flt(e.amount) - doc_base(doc, base)) < 0.01:
                code = e.dr
                entries.remove(e)
                break
        add(("pay", number, date, r.get("counterparty"), code), {
            "Содержание": "", "Номенклатура": "Оплата постачальникам", "Номер": number, "Дата": date,
            "Контрагент": r.get("counterparty"), "ВидДок": kind, "Счет": code}, base, 0.0)
    return sorted(lines.values(), key=lambda g: (g["Дата"] or datetime.date(1, 1, 1), g["Номер"] or ""))


def doc_base(doc, amount):
    from beeone_app.money.amounts import base_amount

    return base_amount(amount, doc.get("exchange_rate"), doc.get("exchange_multiplicity"))


def _basis_text(g, info):
    """1С: `Контр. "<контрагент>" за "<призначення>" на підставі док. "<вид>" № <номер> від <дата>`."""
    text = f'Контр. "{info["ПолноеНаименование"].strip()}"' if info.get("ПолноеНаименование") else ""
    purpose = (g["Содержание"] or g["Номенклатура"]).strip()
    if purpose:
        text += f' за "{purpose}"'
    if g["ВидДок"] or g["Номер"] or g["Дата"]:
        text += " на підставі док. "
        text += f' "{g["ВидДок"]}"' if g["ВидДок"] else ""
        text += f' № {g["Номер"]}' if g["Номер"] else ""
        text += f' від {c.date_short(g["Дата"])}' if g["Дата"] else ""
    return text


def advance_report_parts(doc):
    """1С `ПечатьАвансовогоОтчетаБух`: «Заголовок» (титульна сторона), «ШапкаТаблицы», рядки «Строка»/«СтрокаСНДС»
    (з ПДВ — коли в рядку є ПДВ), «Итого», «Подвал». Параметри всіх макетів за датою (Вариант…) — один набір,
    зайве макет не читає."""
    name, v2014, v2016, v2023 = advance_report_variant(doc)
    currency = doc.get("currency") or NATIONAL_CURRENCY
    national = currency == NATIONAL_CURRENCY
    org = c.organization_info(doc.organization)
    holder = frappe.db.get_value("Employee", doc.advance_holder, ["individual", "department", "position"],
        as_dict=True) or frappe._dict()
    individual = (frappe.db.get_value("Individual", holder.individual, ["tax_id"], as_dict=True)
        if holder.get("individual") else None) or frappe._dict()
    spent = flt(doc.get("spent_total"), 2)
    issued = _advance_rows(doc)
    received = round(sum(a for _t, a in issued), 2)
    start = round(_holder_balance(doc) - received, 2)
    end = round(start + received - spent, 2)
    currency_text = "грн,коп." if national else currency

    p = {
        "НомерДокумента": number_for_print(doc),
        "ПредставлениеОрганизации": c.describe(org, "ПолноеНаименование,"),
        "ФИОПодотчетногоЛица": _full_name(doc.advance_holder),
        "ФИОПодотчетногоЛицаКратко": _employee_short(doc.advance_holder),
        "ВалютаДокументаРасписка": "грн,коп" if national else currency,
        "НазначениеАванса": doc.get("expense_purpose") or "",
        "КоличествоДокументов": doc.get("attachments_count") or 0,
        "ВалютаДокумента": c.currency_short(currency),
        "ИтогВсегоПолучено": received,
        "Израсходовано": spent,
        "СуммаОтчетПодтверждаю": c.amount_in_words(spent, currency),
        "СуммаСНДСЧислом": c.money(spent),
        "СуммаДокумента": c.money(spent),
        "ДатаКоротко": c.date_short(doc.posting_date),
        "Дата": getdate(doc.posting_date),
        "ВалютаЗаголовокКолонки": currency_text,
    }
    if not v2023:
        p["ПредставлениеПодразделения"] = (frappe.db.get_value("Business Unit", holder.department, "title")
            if holder.get("department") else "") or ""
        p["ДолжностьПодотчетногоЛицаПредставление"] = (frappe.db.get_value("Position", holder.position, "title")
            if holder.get("position") else "") or ""
    # залишок/перевитрата на початок і кінець: 1С виводить одне з двох
    p["НачальныйОстаток" if start >= 0 else "НачальныйПерерасход"] = abs(start)
    p["КонечныйОстаток" if end >= 0 else "КонечныйПерерасход"] = abs(end)
    # залишок повертається у валюті звіту, перевитрата — у гривнях
    p["ВалютаОстатокПерерасход"] = currency_text if end >= 0 else "грн,коп."
    for i, (text, amount) in enumerate(issued[:3], 1):
        p[f"Документ{i}"] = text
        p[f"Получено{i}"] = amount
    code = _organization_code(org)
    digits = 10 if org.get("КодПоДРФО") else 8  # організація-фізособа — ще дві комірки коду (ДРФО, 10 цифр)
    for i in range(1, 11):
        p[f"ЕДРПОУОрганизации_{i}"] = code[i - 1:i] if i <= digits else ""
        p[f"ДРФОПодотчетногоЛица_{i}"] = (individual.get("tax_id") or "")[i - 1:i]

    pairs = frappe.db.sql(f"""select d.code dr, k.code cr, sum({'e.amount' if national else 'e.currency_amount_cr'}) amount,
            min(e.line_no) line_no
        from `tabLedger Entry` e join `tabLedger Account` k on k.name = e.account_cr
        left join `tabLedger Account` d on d.name = e.account_dr
        where e.registrar_type = %s and e.registrar = %s and k.code like '372%%'
        group by d.code, k.code order by line_no""", (doc.doctype, doc.name), as_dict=True)
    if name == OLD_VARIANT:  # до 31.01.2011: окремо Дт (згорнуто за рахунком Дт) і Кт, по 5
        for side in ("dr", "cr"):
            sums = {}
            for r in pairs:
                sums[r[side]] = sums.get(r[side], 0.0) + flt(r.amount)
            for i, (account, amount) in enumerate(list(sums.items())[:5], 1):
                whole, kop = _kopecks(amount)
                suffix = "Дт" if side == "dr" else "Кт"
                p[f"Счет{suffix}{i}"], p[f"СуммаБезКопеек{suffix}{i}"], p[f"СуммаКопейки{suffix}{i}"] = account, whole, kop
    else:
        for i, r in enumerate(pairs[:10], 1):
            p[f"СчетДт{i}"], p[f"СчетКт{i}"] = r.dr, r.cr
            if v2016:
                p[f"Сумма{i}"] = round(flt(r.amount), 2)
            else:
                p[f"СуммаБезКопеек{i}"], p[f"СуммаКопейки{i}"] = _kopecks(r.amount)
    parts = [("Заголовок", p), ("ШапкаТаблицы", {"ВалютаЗаголовокКолонки": currency_text})]

    total = 0.0
    includes = bool(doc.get("amount_includes_vat"))
    for number, g in enumerate(_report_lines(doc), 1):
        info = c.counterparty_info(g["Контрагент"]) if g["Контрагент"] else {}
        vat = flt(g["СуммаНДС"], 2)
        by_report = flt(g["ПоОтчету"], 2)
        total += by_report + (0 if includes else vat)
        row = {"НомерСтроки": number, "Дата": g["Дата"] or "", "ОснованиеПлатежа": _basis_text(g, info),
            "СчетБу": g["Счет"], "СчетБУ": g["Счет"]}
        if vat > 0:
            row["СуммаБезНДС"] = row["СуммаБезНдс"] = by_report - (vat if includes else 0)
            row["СуммаНДС"], row["СчетНДС"] = vat, "644"
            parts.append(("СтрокаСНДС", row))
        else:
            row["СуммаБезНДС"] = row["СуммаБезНдс"] = by_report
            parts.append(("Строка", row))
    parts.append(("Итого", {"СуммаСНДС": round(total, 2)}))
    parts.append(("Подвал", {}))
    return parts


def render_advance_report(doc, form):
    name = advance_report_variant(doc)[0]
    return c.render(name, advance_report_parts(doc), None)


# ------------------------------------------------------------------ Заявка на витрачання коштів
PAYMENT_REQUEST = "zaiavka_na_vytrachannia_koshtiv.xml"


def payment_request_parts(doc):
    """1С `ЗаявкаНаРасходованиеСредств.ПечатьЗаявки` (вид операції «Оплата постачальнику»): Заголовок,
    ЗаголовокРасчеты + СтрокаРасчеты + ПодвалРасчеты, ЗаголовокРазмещениеЗаявки («Не розміщено» — таблиці розміщення
    у BeeOne немає), ОписаниеЗаявки (якщо не порожнє), Подвал."""
    if not doc.get("counterparty"):
        frappe.throw("Не заповнене значення реквізиту «Контрагент»")  # 1С СтруктураОбязательныхПолейШапка
    from beeone_app.company.currency_rates import get_rate
    from beeone_app.money.amounts import settlement_amount

    currency = doc.get("currency") or NATIONAL_CURRENCY
    amount = flt(doc.document_amount)
    cash = doc.get("cash_kind") == "cash"
    if cash:
        place = frappe.db.get_value("Cash Box", doc.get("cash_box"), "title") if doc.get("cash_box") else ""
    else:
        a = frappe.db.get_value("Bank Account", doc.get("bank_account"), ["title", "iban"], as_dict=True) if doc.get("bank_account") else None
        place = ((a.title or a.iban) if a else "") or ""
    contract = frappe.db.get_value("Counterparty Contract", doc.get("contract"), ["settlement_currency"], as_dict=True) \
        if doc.get("contract") else None
    s_currency = (contract.settlement_currency if contract else None) or currency
    rate, mult = flt(doc.get("exchange_rate")) or 1, doc.get("exchange_multiplicity") or 1
    if s_currency == currency:
        s_rate, s_mult = rate, mult
    else:
        found = get_rate(s_currency, doc.posting_date) or {"rate": 1, "multiplicity": 1}
        s_rate, s_mult = flt(found["rate"]), found["multiplicity"]
    s_amount = flt(settlement_amount(amount, rate, mult, s_rate, s_mult), 2)
    # ТекущийДолг: залишок розрахунків за договором (+ сума заявки, коли документ не проведений); регістра нема — сума
    rows = frappe.db.sql("""select coalesce(sum(amount_currency), 0) from `tabSupplier Settlements`
        where organization = %s and counterparty = %s and contract = %s and settlement_type = 'debt'
            and posting_date <= %s""", (doc.organization, doc.counterparty, doc.get("contract"), getdate(doc.posting_date)))
    balance = flt(rows[0][0], 2)
    debt = (balance + (0 if doc.docstatus == 1 else s_amount)) if balance else s_amount
    contract_title = ""
    if doc.get("contract"):
        contract_title = frappe.db.get_value("Counterparty Contract", doc.contract, "contract_name") or doc.contract
    basis = c.document_presentation(doc.basis_document_type, doc.basis_document) if doc.get("basis_document") else ""
    parts = [
        ("Заголовок", {
            "ЗаголовокЗаявки": c.document_title(doc, "Заявка на витрачання коштів") + "\nОплата постачальнику",
            "СуммаДокумента": amount, "ВалютаДокумента": c.currency_short(currency),
            "Ответственный": _full_name(doc.get("requester")),
            "ФормаОплаты": "Готівкова" if cash else "Безготівкова",
            "ДатаРасхода": getdate(doc.payment_date) if doc.get("payment_date") else "",
            "БанковскийСчетКасса": place}),
        ("ЗаголовокРасчеты", {"Контрагент": c.counterparty_info(doc.counterparty).get("Представление", "")}),
        ("СтрокаРасчеты", {"ДоговорКонтрагента": contract_title, "Сделка": basis, "СуммаПлатежа": amount,
            "ВалютаВзаиморасчетов": c.currency_short(s_currency), "КурсВзаиморасчетов": s_rate,
            "СуммаВзаиморасчетов": s_amount, "ТекущийДолг": debt}),
        ("ПодвалРасчеты", {}),
        ("ЗаголовокРазмещениеЗаявки", {"ТекстРазмещениеЗаявки": "Не розміщено"}),
    ]
    description = (doc.get("payment_purpose") or "").strip()
    if description:
        parts.append(("ОписаниеЗаявки", {"Описание": description}))
    parts.append(("Подвал", {}))
    return parts


# ------------------------------------------------------------------ платіжне доручення: стара версія, валюта, зарплата
PAYMENT_ORDER_OLD = "platizhne_doruchennia_stara_versiia.xml"
PAYMENT_ORDER_CURRENCY = "platizhne_doruchennia_valiuta.xml"
PAYROLL_LIST = "vidomist_pererakhuvannia_zarplaty.xml"


def _is_foreign_order(doc):
    """1С `Печать`: `ВалютаДокумента = мВалютаРегламентированногоУчета` — друк у гривні, інакше «ПлатежноеПоручениеВВалюте»."""
    return (doc.get("currency") or NATIONAL_CURRENCY) != NATIONAL_CURRENCY


def _bank_mfo(name):
    """МФО банку рахунку: ідентифікатор довідника «Банки» (як `_bank_presentation`) або його поле МФО."""
    bank = frappe.db.get_value("Bank Account", name, "bank") if name else None
    return (frappe.db.get_value("Bank", bank, "mfo") if bank else "") or bank or ""


def payment_order_old_parts(doc):
    """1С `ПечатьПлатежногоПоручения(Ложь)` (макет «ПлатежноеПоручение»): ті самі параметри + МФО банків."""
    parts = payment_order_parts(doc)
    for _area, params in parts:
        params["КодБанкаПлательщика"] = _bank_mfo(doc.get("bank_account"))
        params["КодБанкаПолучателя"] = _bank_mfo(doc.get("counterparty_bank_account"))
        params["получательЕДРПОУ"] = params["ПолучательЕДРПОУ"]
    return parts


def _bank_address(account):
    a = frappe.db.get_value("Bank Account", account, "bank") if account else None
    return (frappe.db.get_value("Bank", a, "address") if a else "") or ""


def payment_order_currency_parts(doc):
    """1С `ПечатьПлатежногоПорученияВВалюте` (макет «ПлатежноеПоручениеВВалюте»), 2 примірники."""
    if not doc.get("organization"):
        frappe.throw("Не зазначена організація.")
    if not doc.get("bank_account"):
        frappe.throw("Не зазначений розрахунковий рахунок.")
    org = c.organization_info(doc.organization, doc.bank_account)
    payer_iban, payer_bank = _account(doc.bank_account)
    receiver_iban, receiver_bank = _account(doc.get("counterparty_bank_account"))
    cp = (frappe.db.get_value("Counterparty", doc.counterparty, ["full_name", "counterparty_name", "legal_address",
        "is_nonresident"], as_dict=True) if doc.get("counterparty") else None) or frappe._dict()
    currency = frappe.db.get_value("Bank Account", doc.bank_account, "currency") or doc.get("currency")
    amount = flt(doc.document_amount)
    params = {
        "НомерПП": (doc.get("bank_document_number") or "").strip() or number_for_print(doc),
        "ДатаДокумента": getdate(doc.posting_date),
        "Плательщик": org.get("ПолноеНаименование", ""),
        "АдресПлательщика": org.get("ЮридическийАдрес", ""),
        "РезидентПлательщик": True,
        "НомерСчетаПлательщика": payer_iban,
        "БанкПлательщика": payer_bank,
        "АдресБанкаПлательщика": _bank_address(doc.bank_account),
        "СуммаПлатежа": _amount_digits(amount),
        "СуммаПрописью": c.amount_in_words(amount, currency),
        "КодВалюты": frappe.db.get_value("Currency", currency, "numeric_code") or currency,
        "Получатель": cp.get("full_name") or cp.get("counterparty_name") or doc.get("counterparty") or "",
        "АдресПолучателя": cp.get("legal_address") or "",
        "РезидентПолучатель": not cp.get("is_nonresident"),
        "НомерСчетаПолучателя": receiver_iban,
        "БанкПолучателя": receiver_bank,
        "АдресБанкаПолучателя": _bank_address(doc.get("counterparty_bank_account")),
        "НазначениеПлатежа": (doc.get("payment_purpose") or "").strip(),
        "КодПоЕДРПОУ": _organization_code(org),
    }
    return [("Шапка", {**params, "НомерЭкземпляра": 1}), ("Шапка", {**params, "НомерЭкземпляра": 2})]


def _render_order(national_parts, national_template):
    """Платіжне доручення: гривня — макет `national_template`, валюта — «ПлатежноеПоручениеВВалюте»."""
    def render(doc, form):
        if _is_foreign_order(doc):
            return c.render(PAYMENT_ORDER_CURRENCY, payment_order_currency_parts(doc), None)
        return c.render(national_template, national_parts(doc), None)

    return render


def _payroll_rows(doc):
    """1С `СформироватьЗапросДляПечати`: працівники виплаченої відомості (спосіб виплати «через банк»), за зростанням суми."""
    sheet = frappe.get_doc("Payroll Statement", doc.payroll_sheet)
    rows = []
    for r in sheet.get("employees") or []:
        if not r.get("paid") or sheet.get("payout_method") != "card":
            continue
        individual = frappe.db.get_value("Employee", r.employee, "individual")
        code = frappe.db.get_value("Individual", individual, "tax_id") if individual else ""
        rows.append({"ФИО": _full_name(r.employee), "КодПоДРФО": code or "", "НомерКарточки": r.get("iban") or "",
            "Сумма": flt(r.get("amount"), 2)})
    rows.sort(key=lambda x: x["Сумма"])
    return sheet, rows


def payroll_transfer_parts(doc):
    """1С `ПечатьОтчетаПоЗарплате`: Заголовок, ШапкаДокумента, Шапка, ВыплатаЗаработнойПлаты на працівника, Подвал,
    ОтветственныеЛица. Форма доступна для виду операції «Виплата зарплати» (1С `ПеречислениеЗП`)."""
    if doc.get("operation_kind") != "payroll" or not doc.get("payroll_sheet"):
        frappe.throw("Форма «Відомість перерахування зарплати» доступна для виду операції «Виплата зарплати» з розрахунковою відомістю.")
    if not doc.get("organization"):
        frappe.throw("Не зазначена організація.")
    if not doc.get("counterparty"):
        frappe.throw("Не зазначений контрагент.")
    if not doc.get("bank_account"):
        frappe.throw("Не зазначений розрахунковий рахунок.")
    org = c.organization_info(doc.organization)
    a = frappe.db.get_value("Bank Account", doc.bank_account, ["iban", "bank", "title"], as_dict=True)
    bank = frappe.db.get_value("Bank", a.bank, "title") if a.bank else ""
    sheet, rows = _payroll_rows(doc)
    # 1С: «Згідно розрахункової відомості » + « № <номер> від <дата>» + «. » (один документ ПП — одна відомість)
    text = f"Згідно розрахункової відомості  № {number_for_print(sheet)} від {sheet.posting_date.strftime('%d.%m.%Y')}. "
    parts = [
        ("Заголовок", {"Организация": org.get("ПолноеНаименование", ""),
            "СчетОрганизации": ", ".join(x for x in (f"п/р {a.iban}" if a.iban else "", f"у банку {bank}" if bank else "") if x),
            "НомерППИ": f" № {number_for_print(doc)}", "Дата": c.date_short(doc.posting_date),
            "ТекстПлатежнаяВедомость": text}),
        ("ШапкаДокумента", {"Контрагент": c.counterparty_info(doc.counterparty).get("ПолноеНаименование", "")}),
        ("Шапка", {}),
    ]
    for number, r in enumerate(rows, 1):
        parts.append(("ВыплатаЗаработнойПлаты", {**r, "НомерСтроки": number, "Сумма": f"{r['Сумма']:.2f}"}))
    parts.append(("Подвал", {"СуммаИтого": f"{flt(doc.document_amount)} грн."}))
    parts.append(("ОтветственныеЛица", {"ФИОБухгалтера": _responsible_full(doc, "chief_accountant"),
        "ФИОРуководителя": _responsible_full(doc, "head")}))
    return parts


# ------------------------------------------------------------------ реєстрація
def _att_income(doc):
    from beeone_app.onec_forms.sales import att_income_parts

    return att_income_parts(doc)


def _serial_list(doc):
    from beeone_app.onec_forms.stock_prints import serial_list_parts

    return serial_list_parts(doc)


FORMS = {
    "cash_receipt": (cash_receipt_parts, KO1, None),
    "cash_payment": (cash_payment_parts, KO2, None),
    "payment_order": (payment_order_parts, PAYMENT_ORDER, None),
    "payment_order_old": (payment_order_old_parts, PAYMENT_ORDER_OLD, None),
    "payroll_transfer": (payroll_transfer_parts, PAYROLL_LIST, None),
    "payment_request": (payment_request_parts, PAYMENT_REQUEST, None),
    "expense_report": (advance_report_parts, "avansovyi_zvit_2023.xml", None),
    "expense_report_serial_list": (_serial_list, "spysok_seriinykh_nomeriv.xml", None),
    "expense_report_att_income": (_att_income, "prykhid_vydatok_att.xml", None),
}
# форми з вибором макета за умовою: макет авансового звіту — за датою, платіжне доручення — за валютою рахунку
RENDERERS = {
    "expense_report": render_advance_report,
    "payment_order": _render_order(payment_order_parts, PAYMENT_ORDER),
    "payment_order_old": _render_order(payment_order_old_parts, PAYMENT_ORDER_OLD),
}


def print_main_formats():
    """Основна форма документів грошей (хук `print_main_formats`): нові форми «… (1С)» T-3067 не випереджають її за назвою."""
    return {
        "Expense Report": "Авансовий звіт (1С)",
        "Payment Request": "Заявка на витрачання коштів (1С)",
        "Payment Order": "Платіжна інструкція за дорученням (1С)",
        "Bank Payment": "Платіжна інструкція (1С)",
    }
