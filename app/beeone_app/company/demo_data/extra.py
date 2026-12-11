"""Решта довідників і рідкісних документів демо: класифікатори, нормативні, податкові, зарплатні, торгові (T-2785).

Звичайний insert/submit без обходу перевірок і без звернень до зовнішніх сервісів: підписання, відправлення,
банківські файли й фіскалізація тут не виконуються.
"""

import frappe
from frappe.utils import add_days, add_months, add_to_date, now_datetime, get_first_day, get_last_day, getdate, nowdate

DOCUMENTS = []
CATALOGS = ["Economic Activity", "Counterparty Access Group", "Mailing Opt Out", "Consumer Price Index",
    "Counterparty Price Type", "Customs Code", "Local Tax Object", "Reporting Matrix", "Writ of Execution",
    "Salary Project", "Automatic Discount", "Period Lock", "Currency Rate"]


def generate(g):
    for step in (classifiers, access_and_mailing, tax_and_payroll_settings, discounts_and_prices):
        print(f"Демо (додатково): {step.__name__}", flush=True)
        step(g)


def classifiers(g):
    d = g.demo
    tree = (("A", "Сільське господарство, лісове господарство та рибне господарство", None),
        ("01", "Сільське господарство, мисливство та пов'язані послуги", "A"), ("01.4", "Тваринництво", "01"),
        ("01.49", "Розведення інших тварин (бджільництво)", "01.4"), ("01.5", "Змішане сільське господарство", "01"),
        ("01.50", "Змішане сільське господарство", "01.5"),
        ("C", "Переробна промисловість", None), ("10", "Виробництво харчових продуктів", "C"),
        ("10.8", "Виробництво інших харчових продуктів", "10"),
        ("10.89", "Виробництво інших харчових продуктів, н.в.і.у.", "10.8"),
        ("G", "Оптова та роздрібна торгівля", None), ("46", "Оптова торгівля", "G"),
        ("46.3", "Оптова торгівля продуктами харчування", "46"),
        ("46.38", "Оптова торгівля іншими харчовими продуктами", "46.3"),
        ("47", "Роздрібна торгівля", "G"), ("47.2", "Роздрібна торгівля продуктами харчування", "47"),
        ("47.29", "Роздрібна торгівля іншими харчовими продуктами", "47.2"))
    for code, title, parent in tree:
        g.insert("Economic Activity", code=code, title=title, parent_kved=parent,
            is_group=0 if len(code) == 5 else 1)
    groups = {}
    for code, title in (("04", "Молочні продукти; яйця птиці; натуральний мед"), ("0409", "Натуральний мед"),
            ("15", "Жири та олії тваринного або рослинного походження"), ("1521", "Віск рослинний і бджолиний"),
            ("12", "Насіння та плоди олійних рослин; лікарські рослини"), ("1212", "Рослинні продукти, н.в.і.у."),
            ("22", "Напої, спирти та оцет"), ("2206", "Інші сброджені напої"),
            ("21", "Різні харчові продукти"), ("2106", "Харчові продукти, н.в.і.у.")):
        parent = groups.get(code[:2]) if len(code) == 4 else None
        groups[code] = g.insert("Customs Code", customs_code=code, customs_name=title, is_group=1,
            parent_code=parent).name
    for code, title in (("0409000000", "Мед натуральний"), ("1521900000", "Віск бджолиний"),
            ("1212990000", "Пилок квітковий та продукти бджільництва"), ("2206000000", "Медовуха"),
            ("2106909800", "Харчові добавки та прополісні препарати")):
        g.insert("Customs Code", customs_code=code, customs_name=title, uom=d.items[0].uom,
            parent_code=groups[code[:4]])
    for i, (object_kind, title) in enumerate((("land", "Земельна ділянка під пасіку"), ("land", "Земельна ділянка складу"),
            ("real_estate", "Складське приміщення"), ("vehicle", "Вантажний автомобіль"), ("real_estate", "Офіс"))):
        g.insert("Local Tax Object", organization=d.org, object_kind=object_kind, title=f"{title} {i + 1}",
            katottg=f"UA460100100{i + 1}000000", valid_from=d.start, **({"land_right": "own"} if object_kind == "land" else {}))
    kinds = frappe.get_all("Report Kind", pluck="name", limit_page_length=5)
    for i, kind in enumerate(kinds):
        g.insert("Reporting Matrix", tax_system=("general_tax", "ep_group_1", "ep_group_2", "ep_group_3_3pct", "ep_group_3_5pct")[i % 5],
            report_kind=kind)


def access_and_mailing(g):
    d = g.demo
    for title in ("Відділ продажів", "Відділ закупівель", "Регіон Захід", "Регіон Схід", "Ключові клієнти"):
        g.insert("Counterparty Access Group", access_group_name=title)
    for i, channel in enumerate(("email", "sms", "viber", "email", "email")):
        address = f"unsubscribe{i + 1}@example.com" if channel == "email" else f"+3805000{i + 1:05d}"
        g.insert("Mailing Opt Out", channel=channel, address=address, opted_out_at=add_to_date(now_datetime(), hours=-1),
            source=("unsubscribe_link", "stop_reply", "manual")[i % 3])


def tax_and_payroll_settings(g):
    d = g.demo
    start = getdate(d.start)
    for month in range(12):
        g.insert("Consumer Price Index", month=get_first_day(add_months(nowdate(), month - 11)),
            index_value=round(1.002 + month * 0.0005, 4))
    # Заборона змін минулих періодів: лише до початку обліку, тож поточні документи демо не зачіпає
    accounting_start = get_first_day(add_months(nowdate(), -3))
    for months in (1, 2, 3):
        g.insert("Period Lock", organization_type="Organization", organization=d.org,
            lock_date=add_days(accounting_start, -30 * months), roles=[{"role": "Керівник"}])
    # Курси валют, введені вручну (завантаження з НБУ в демо вимкнено)
    for code, base in (("USD", 41.2), ("EUR", 44.6)):
        currency = frappe.get_doc("Currency", code)
        if not currency.enabled:
            currency.enabled = 1
            currency.save(ignore_permissions=True)
        for back in range(0, 30, 3):
            g.insert("Currency Rate", rate_date=add_days(nowdate(), -back), currency=code,
                rate=round(base + back * 0.01, 4), multiplicity=1, source="manual")
    for i in range(5):
        g.insert("Salary Project", title=f"Зарплатний проєкт {i + 1}", organization=d.org,
            bank="mono" if i % 2 else "privat", contract_number=f"ДЕМО-ЗП-{i + 1:03}", file_format="privat_mono_csv",
            bank_account=d.c.bank_account, cash_flow_item=d.cf_out)
    for i, employee in enumerate(d.staff[:5]):
        payee = d.suppliers[i % len(d.suppliers)].name
        g.insert("Writ of Execution", organization=d.org, employee=employee.name,
            document_number=f"ДЕМО-ВД-{i + 1:03}", document_date=add_days(nowdate(), -60 - i),
            authority="Приватний виконавець (демонстраційний запис)", received_date=add_days(nowdate(), -50 - i),
            writ_kind=("alimony_percent", "alimony_fixed", "other")[i % 3], date_from=d.start,
            rate_percent=25 if i % 3 == 0 else 0, monthly_amount=0 if i % 3 == 0 else 2000 + i * 500,
            total_debt=30000 + i * 5000 if i % 3 == 2 else 0, priority=1 + i % 5,
            payee=payee, payee_bank_account=payee_account(g, payee, i))


def discounts_and_prices(g):
    d = g.demo
    price_type = frappe.db.get_single_value("BeeOne Settings", "default_sales_price_type")
    from .extra_docs import partners
    for i, supplier in enumerate(partners("with_supplier", 5)):
        g.insert("Counterparty Price Type", title=f"Прайс постачальника {i + 1}", counterparty=supplier.name,
            currency=d.currency)
    for i in range(5):
        g.insert("Automatic Discount", title=f"Знижка при замовленні від {(i + 1) * 5000} грн",
            code=f"ДЕМО-АЗ-{i + 1}", assignment="percent", percent=i + 2, scope_kind="all_items",
            start_date=d.start, conditions_match="all",
            conditions=[{"condition_kind": "document_amount", "comparison": "ge", "value": (i + 1) * 5000}],
            schedule=[{"weekday": day} for day in ("mon", "tue", "wed", "thu", "fri")[: i + 1]])


def payee_account(g, counterparty, index):
    """Гривневий рахунок стягувача: наявний або новий із коректним IBAN."""
    from .commercial import iban
    found = frappe.db.get_value("Bank Account", {"owner_type": "counterparty", "owner": counterparty}, "name")
    if found:
        return found
    return g.insert("Bank Account", owner_type="counterparty", owner=counterparty,
        bank=frappe.db.get_value("Bank Account", g.demo.c.bank_account, "bank"), iban=iban(500 + index),
        currency=g.demo.currency, title=f"Рахунок стягувача {index + 1}").name
