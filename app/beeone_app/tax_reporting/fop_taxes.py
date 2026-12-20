"""Taxes of the sole proprietor: the single tax, the military levy and the ESV for oneself, counted on the fly (T-2882).

Nothing is stored: the amounts come from the dated policy, the dated tax parameters, the Tax Book Entry income and the
posted SSC Self Calculation; the paid part comes from the Budget Settlement register.
"""

import calendar
from datetime import date

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

GROUP_OF = {"simplified_1": 1, "simplified_2": 2, "simplified_3": 3}
MONTHS = ("січень", "лютий", "березень", "квітень", "травень", "червень", "липень", "серпень", "вересень", "жовтень",
          "листопад", "грудень")
QUARTERS = ("I", "II", "III", "IV")
LABELS = {"single_tax": "Єдиний податок", "military_levy": "Військовий збір", "ssc_self": "ЄСВ за себе"}

BASIS_EP3 = "п. 293.3, п. 295.3 ПКУ"
BASIS_EP12 = "п. 293.2, п. 295.1 ПКУ"
BASIS_LEVY3 = "пп. 16¹ розд. XX ПКУ"
BASIS_LEVY12 = "пп. 16¹ розд. XX ПКУ"
BASIS_SSC = "ч. 8 ст. 9 Закону 2464-VI"
EXCESS_RATE = 15  # the income over the limit of the group 3 (п. 293.4 ПКУ)
LEVY_FROM_YEAR = 2025  # no levy lines before it (as xml_forms/ep_fop.military_levy)


def _working_day(day):
    from beeone_app.tax_reporting.fill import _working_day as shift

    return shift(day)


def _month_end(year, month):
    return date(year, month, calendar.monthrange(year, month)[1])


def _parameter(name, organization, on):
    from beeone_app.company.tax_parameters import tax_parameter

    value = tax_parameter(name, organization, on)
    if value is None:
        frappe.throw(_("Не задано параметр „{0}“ на {1}").format(name, getdate(on).strftime("%d.%m.%Y")))
    return flt(value)


def _paid(organization, charge_kind, period):
    rows = frappe.get_all("Budget Settlement", filters={
        "organization": organization, "charge_kind": charge_kind, "tax_period": period,
    }, fields=["paid"], limit_page_length=0, ignore_permissions=True)
    return flt(sum(flt(r.paid) for r in rows), 2)


def _row(organization, charge_kind, period, label, base, rate, amount, deadline, basis, group, source=None):
    paid = _paid(organization, charge_kind, period)
    amount = flt(amount, 2)
    return {
        "charge_kind": charge_kind, "tax_period": period, "period_label": label, "base": flt(base, 2),
        "rate": flt(rate), "amount": amount, "deadline": deadline, "paid": paid, "due": max(flt(amount - paid, 2), 0),
        "basis": basis, "group": group, "source": source,
    }


def _quarter_label(year, quarter):
    return f"{QUARTERS[quarter - 1]} кв. {year}"


def _policies(organization, year):
    from beeone_app.company.policy import policy_on_date

    return {m: policy_on_date(organization, _month_end(year, m)) for m in range(1, 13)}


def _income(organization, first, last):
    rows = frappe.get_all("Tax Book Entry", filters={
        "organization": organization, "entry_kind": "income", "entry_date": ["between", [first, last]],
    }, fields=["entry_date", "amount"], limit_page_length=0, ignore_permissions=True)
    return rows


def split_by_limit(months, limit):
    """{section: [income at the rate, income over the limit]} of the incomes [(section, income)] taken in the order of
    the months. The limit of the group 3 is one for the whole calendar year (п. 291.4 ПКУ), so the income of all the
    rates counts together: what exceeds the limit from the beginning of the year is taxed at 15 % (п. 293.4 ПКУ)."""
    left, out = flt(limit), {}
    for key, income in months:
        base = min(income, max(left, 0))
        left -= base
        part = out.setdefault(key, [0.0, 0.0])
        part[0], part[1] = flt(part[0] + base, 2), flt(part[1] + income - base, 2)
    return out


def _accrued(split, rates):
    """Tax of the split income: the income over the limit at 15 % (ПКУ п. 293.4), the rest at the rate of its section —
    as the declaration does (blanks/forms/ep_fop)."""
    tax, excess = 0.0, 0.0
    for key, (base, over) in split.items():
        tax += round(base * rates[key] / 100, 2)
        excess += over
    return round(tax + round(excess * EXCESS_RATE / 100, 2), 2)


def _third_group(organization, year, quarter, policies, rows):
    months = range(quarter * 3 - 2, quarter * 3 + 1)
    own = [m for m in months if policies[m] and policies[m].tax_system == "simplified_3"]
    if not own:
        return
    end = _month_end(year, quarter * 3)
    first = date(year, quarter * 3 - 2, 1)
    entries = _income(organization, date(year, 1, 1), end)
    income = flt(sum(flt(e.amount) for e in entries if e.entry_date.month in own and e.entry_date >= first), 2)
    deadline = _working_day(add_days(_working_day(add_days(end, 40)), 10))
    label = _quarter_label(year, quarter)
    limit = _parameter("ep3_income_limit", organization, date(year, 1, 1))
    # a section is a rate: the months of the year of the 3rd group with the same VAT-payer sign (as the declaration);
    # the limit is counted on the income of all the sections together from the beginning of the year (п. 291.4 ПКУ)
    monthly, earlier = [], []
    for m in range(1, quarter * 3 + 1):
        if not (policies[m] and policies[m].tax_system == "simplified_3"):
            continue
        item = (bool(policies[m].vat_payer), flt(sum(flt(e.amount) for e in entries if e.entry_date.month == m), 2))
        monthly.append(item)
        if m < quarter * 3 - 2:
            earlier.append(item)
    sections, before = split_by_limit(monthly, limit), split_by_limit(earlier, limit)
    rates = {key: _parameter("ep3_rate_vat" if key else "ep3_rate_no_vat", organization, end) for key in sections}
    amount = flt(_accrued(sections, rates) - _accrued(before, rates), 2)
    # the income of this quarter by the rate it was taxed with
    parts = _quarter_parts(sections, before, rates)
    if len(parts) == 1:
        rate = parts[0][1]
    elif parts:
        rate = flt(amount / income * 100, 4)
    else:
        rate = rates[bool(policies[own[-1]].vat_payer)]
    row = _row(organization, "single_tax", first, label, income, rate, amount, deadline, BASIS_EP3, 3)
    row["parts"] = parts
    rows.append(row)
    if year >= LEVY_FROM_YEAR:
        levy = _parameter("military_levy_ep3_rate", organization, end)
        rows.append(_row(organization, "military_levy", first, label, income, levy, round(income * levy / 100, 2),
                         deadline, BASIS_LEVY3, 3))


def _quarter_parts(sections, before, rates):
    """[(income, rate)] of the quarter: cumulative parts less the parts of the previous periods (15 % for the excess)."""
    now, then = {}, {}
    for target, split in ((now, sections), (then, before)):
        for key, (base, over) in split.items():
            target[rates[key]] = target.get(rates[key], 0) + base
            target[EXCESS_RATE] = target.get(EXCESS_RATE, 0) + over
    out = [(flt(now[r] - then.get(r, 0), 2), r) for r in now]
    return [(i, r) for i, r in out if i]


def _advance(organization, year, month, group, rows):
    january = date(year, 1, 1)
    first = date(year, month, 1)
    deadline = _working_day(date(year, month, 20))
    label = f"{MONTHS[month - 1]} {year}"
    if group == 1:
        base, rate = _parameter("living_wage", organization, january), _parameter("ep1_rate", organization, january)
    else:
        base, rate = _parameter("min_wage", organization, january), _parameter("ep2_rate", organization, january)
    rows.append(_row(organization, "single_tax", first, label, base, rate, round(rate * base / 100, 2), deadline,
                     BASIS_EP12, group))
    if year >= LEVY_FROM_YEAR:
        wage = _parameter("min_wage", organization, january)
        share = _parameter("military_levy_ep12_share", organization, january)
        rows.append(_row(organization, "military_levy", first, label, wage, share, round(wage * share / 100, 2),
                         deadline, BASIS_LEVY12, group))


def _ssc(organization, year, quarter, policies, rows):
    months = range(quarter * 3 - 2, quarter * 3 + 1)
    if not (policies[quarter * 3] and policies[quarter * 3].ssc_self_payer):
        return
    first = date(year, quarter * 3 - 2, 1)
    label = _quarter_label(year, quarter)
    doc = frappe.get_all("SSC Self Calculation", filters={
        "organization": organization, "year": year, "quarter": quarter, "docstatus": 1,
    }, fields=["name", "total_amount", "payment_deadline", "rate"], order_by="posting_date desc, creation desc",
        limit=1, ignore_permissions=True)
    if doc:
        doc = doc[0]
        base = sum(flt(m.base) for m in frappe.get_doc("SSC Self Calculation", doc.name).months)
        rows.append(_row(organization, "ssc_self", first, label, base, doc.rate, doc.total_amount,
                         getdate(doc.payment_deadline) if doc.payment_deadline else _ssc_deadline(year, quarter),
                         f"{BASIS_SSC}; {_('розрахунок')} {doc.name}", None, source=doc.name))
        return
    rate = _parameter("ssc_rate", organization, first)
    amount = 0.0
    base = 0.0
    for month in months:
        wage = _parameter("min_wage", organization, date(year, month, 1))
        base += wage
        amount += round(wage * rate / 100, 2)
    rows.append(_row(organization, "ssc_self", first, label, base, rate, round(amount, 2),
                     _ssc_deadline(year, quarter), BASIS_SSC, None))


def _ssc_deadline(year, quarter):
    month = quarter * 3 + 1
    return _working_day(date(year + month // 13, month if month < 13 else 1, 20))


def obligations(organization, year, on=None):
    """The single tax, military levy and ESV of the sole proprietor for the year, counted on the date `on`.

    The 3rd group and the ESV rows are for the quarters ended by `on`; the advances of groups 1–2 are up to and
    including the month of `on`. Each row has charge_kind, tax_period, period_label, base, rate, amount, deadline, paid,
    due and basis (the norm); `group` and `source` help explain().
    """
    on = getdate(on or nowdate())
    year = cint(year)
    policies = _policies(organization, year)
    rows = []
    for quarter in (1, 2, 3, 4):
        quarter_end = _month_end(year, quarter * 3)
        for month in range(quarter * 3 - 2, quarter * 3 + 1):
            policy = policies[month]
            group = GROUP_OF.get(policy.tax_system) if policy else None
            if group in (1, 2) and date(year, month, 1) <= on:
                _advance(organization, year, month, group, rows)
        if quarter_end <= on:
            _third_group(organization, year, quarter, policies, rows)
            _ssc(organization, year, quarter, policies, rows)
    return rows


def explain(row):
    """«How it is counted» of an obligation row."""
    kind, group = row["charge_kind"], row.get("group")
    amount = f"{flt(row['amount']):,.2f}".replace(",", " ").replace(".", ",")
    base = f"{flt(row['base']):,.2f}".replace(",", " ").replace(".", ",")
    rate = f"{flt(row['rate']):g}"
    title = f"{LABELS.get(kind, kind)} за {row['period_label']}"
    if kind == "ssc_self" and row.get("source"):
        how = f"сума проведеного розрахунку {row['source']}: {amount} грн"
    elif kind == "ssc_self":
        how = (f"сума мінімальних зарплат трьох місяців {base} грн × {rate} % (єдиний соціальний внесок) = "
               f"{amount} грн (кожен місяць округлено до копійок)")
    elif group == 3:
        what = "дохід із книги обліку за квартал"
        parts = row.get("parts") or []
        if len(parts) > 1 and kind == "single_tax":
            split = " + ".join(f"{flt(i):,.2f}".replace(",", " ").replace(".", ",") + f" грн × {flt(r):g} %"
                               for i, r in parts)
            how = f"{what} {base} грн: {split} = {amount} грн (понад ліміт — 15 %, п. 293.4 ПКУ)"
        else:
            how = f"{what} {base} грн × {rate} % = {amount} грн"
    else:
        what = "прожитковий мінімум на 1 січня" if group == 1 and kind == "single_tax" else "мінімальна зарплата на 1 січня"
        how = f"{what} {base} грн × {rate} % = {amount} грн"
    deadline = getdate(row["deadline"]).strftime("%d.%m.%Y")
    paid, due = (f"{flt(row[k]):,.2f}".replace(",", " ").replace(".", ",") for k in ("paid", "due"))
    return f"{title}: {how}. Строк сплати {deadline}. Сплачено {paid} грн, до сплати {due} грн. Норма: {row['basis']}."
