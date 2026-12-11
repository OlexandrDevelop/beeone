"""T-2790: регулярні платежі, налаштування прогнозу й сценарій касового розриву для звіту «Платіжний календар».

Усі дати рахуються від дня генерації, тож нічне скидання демо щодня дає розрив у майбутньому: перший розрив
через ~16 днів, після нього відновлення (надходження від покупця). Суми двох сценарних платежів підбираються за
фактичним прогнозом звіту (залишок, зарплата, податки, оплата за строками), тому розрив є за будь-якого масштабу демо.
"""

import frappe
from frappe.utils import add_days, add_months, getdate, nowdate

GAP_DAY = 16  # день великої виплати постачальникові: розрив починається в цей день
RECOVERY_DAY = 23  # день надходження від покупця: розрив закривається
HORIZON = 45
MARGIN = 25000

# (назва, стаття, сума, день першого платежу від дня генерації); щомісяця
REGULAR = (
    ("Оренда офісу й складу", "other_payments", 38000, 4),
    ("Комунальні послуги", "other_payments", 7200, 9),
    ("Підписка на хмарні сервіси й зв'язок", "other_payments", 2400, 12),
)


def regular(g, title, item, amount, day, direction="payment", periodicity="month", end=None):
    start = add_days(getdate(nowdate()), day)
    return g.insert("Recurring Payment", title=title, organization=g.demo.org, direction=direction,
        cash_flow_item=frappe.db.get_value("Cash Flow Item", {"predefined_id": item}), amount=amount,
        periodicity=periodicity, start_date=start, end_date=end, is_active=1, comment="Демо: сценарій платіжного календаря")


def balances(org):
    """Залишок на кінець кожного дня прогнозу: {дата: залишок}."""
    from beeone_app.money.cash_forecast import summary

    today = getdate(nowdate())
    return dict(summary.analysis([org], today, add_days(today, HORIZON))["series"])


def settings():
    """Усі джерела прогнозу ввімкнені; статті — предвизначені."""
    values = {"use_salary": 1, "salary_day": 10, "advance_day": 25, "use_taxes": 1, "use_loans": 1, "use_leases": 1,
        "lease_payment_day": 5, "use_recurring": 1, "use_customer_delays": 1, "max_delay_days": 30,
        "alert_enabled": 1, "alert_days": 30}
    for field, predefined in (("item_salary", "payroll"), ("item_taxes", "taxes"), ("item_loans", "loans"), ("item_leases", "lease_payments")):
        name = frappe.db.get_value("Cash Flow Item", {"predefined_id": predefined})
        if name:
            values[field] = name
    for field, value in values.items():
        frappe.db.set_single_value("Cash Forecast Settings", field, value)


def lowest(series, first, last):
    """Найнижчий залишок прогнозу в днях [first, last]."""
    return min(value for day, value in series.items() if first <= day <= last)


def generate(g):
    d, org, today = g.demo, g.demo.org, getdate(nowdate())
    settings()
    for title, item, amount, day in REGULAR:
        regular(g, title, item, amount, day)
    gap_date, recovery_date, end = add_days(today, GAP_DAY), add_days(today, RECOVERY_DAY), add_days(today, HORIZON)
    # 1. Передоплата покупця на початку періоду: залишок без сценарного платежу не падає нижче запасу до дня розриву
    need = MARGIN - lowest(balances(org), today, add_days(gap_date, -1))
    if need > 0:
        customer = d.customers[0]
        amount = round(need, 2)
        row = {**d.payment_row(customer.contract, amount), "settlement_type": "advance"}
        g.post("Bank Receipt", **{**g.header(40), "posting_time": "00:01:00"}, bank_account=d.c.bank_account, currency=d.currency,
            exchange_rate=1, exchange_multiplicity=1, counterparty=customer.name, document_amount=amount,
            operation_kind="customer_payment", cash_flow_item=d.cf_in, payment_details=[row])
    # 2. Велика передоплата постачальникові: у день GAP_DAY залишок стає від'ємним
    prepayment = regular(g, "Передоплата постачальнику за партію меду", "supplier_payments", 1, GAP_DAY,
        periodicity="year", end=gap_date)
    for _step in range(3):
        balance = balances(org)[gap_date]
        if balance < -MARGIN / 2:
            break
        # запобіжник «без подвоєння» міг зменшити суму, тож добираємо за фактичним прогнозом
        prepayment.amount = round(prepayment.amount + balance + MARGIN, 2)
        prepayment.db_set("amount", prepayment.amount, update_modified=False)
    # 3. Відновлення: оплата від покупця закриває розрив і тримає залишок додатним до кінця горизонту
    receipt = regular(g, "Оплата від мережі «Смачна крамниця» за прострочені відвантаження", "customer_receipts", 1,
        RECOVERY_DAY, direction="receipt", periodicity="year", end=recovery_date)
    for _step in range(3):
        low = lowest(balances(org), recovery_date, end)
        if low >= MARGIN / 2:
            break
        receipt.amount = round(receipt.amount + MARGIN - low, 2)
        receipt.db_set("amount", receipt.amount, update_modified=False)
