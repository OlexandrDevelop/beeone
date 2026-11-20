# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-252: registry of tax difference kinds (docs/бухоблік/звіт-податкові-різниці.md › Види різниць).

A kind has the PKU article and three functions over (organization, date_from, date_to): `book_amount`, `tax_amount`
and `adjustment(book, tax)` (+ increases, − decreases the financial result). `components` lists the rows under the
kind (asset, provision, counterparty). The amounts are calculated by the following tasks of the report; until then
every kind returns zero amounts and no components.
"""

import frappe
from frappe.utils import flt, get_first_day, getdate


def _zero(organization, date_from, date_to):
    return 0.0


def _no_components(organization, date_from, date_to):
    return []


def _book_minus_tax(book, tax):
    return flt(book - tax, 2)


def _minus_tax(book, tax):
    return flt(-tax, 2)


def _manual(book, tax):
    return 0.0


# ---------------------------------------------------------------- amortization (BUH-253, ПКУ ст. 138)

# minimum useful life in months by the asset group (ПКУ ст. 138.3.3); the data of the register «Asset Group Norm»
# win when the register exists, these are its initial values of docs/майно/необоротні-активи.md › А1
DEFAULT_MIN_LIFE = {"buildings": 240, "machinery": 60, "vehicles": 60, "tools_furniture": 48, "other_fixed": 144}
# minimum useful life of an intangible by the group of ПКУ ст. 138.3.4 (groups 1, 2 follow the term of the right)
INTANGIBLE_MIN_LIFE = {
    "natural_resources": 0,
    "property_use": 0,
    "trademarks": 24,
    "industrial_property": 24,
    "copyright": 24,
    "other_intangible": 24,
}
NORM_DOCTYPE = "Asset Group Norm"


def _group_min_life(asset_group, on_date):
    if frappe.db.exists("DocType", NORM_DOCTYPE):
        found = frappe.db.get_all(
            NORM_DOCTYPE,
            filters={"asset_group": asset_group, "valid_from": ("<=", on_date)},
            fields=["min_life_months"],
            order_by="valid_from desc",
            limit_page_length=1,
        )
        if found:
            return int(found[0].min_life_months or 0)
    return DEFAULT_MIN_LIFE.get(asset_group, 0)


def _params_on(organization, asset, month):
    """The latest depreciation parameters of the register valid in the month, else the catalog defaults."""
    from hivefirm.assets.doctype.depreciation.depreciation import parameters

    values = dict(parameters(organization, asset, month))
    values["non_production"] = (
        frappe.db.get_value(
            "Asset Depreciation Params",
            {"organization": organization, "asset": asset, "valid_from": ("<=", month)},
            "non_production",
            order_by="valid_from desc",
        )
        or 0
    )
    return values


def _book_rows(organization, date_from, date_to):
    """Rows of the posted «Нарахування амортизації» of the period (НА-1: Дт витрат, Кт 131 / 132 / 133)."""
    return frappe.db.sql(
        """select d.period_month, r.asset, r.cost, r.amount
        from "tabDepreciation Row" r join "tabDepreciation" d on d.name = r.parent
        where d.docstatus = 1 and d.deletion_mark = 0 and d.organization = %s
          and d.period_month >= %s and d.period_month <= %s""",
        (organization, get_first_day(getdate(date_from)), getdate(date_to)),
        as_dict=True,
    )


def _disposal_residuals(organization, date_from, date_to):
    """Residual value of the assets disposed in the period (СМ-2, СМ-3), by asset."""
    rows = frappe.db.sql(
        """select i.asset, sum(i.residual_value) as residual
        from "tabAsset Disposal Item" i join "tabAsset Disposal" d on d.name = i.parent
        where d.docstatus = 1 and d.deletion_mark = 0 and d.organization = %s
          and d.posting_date >= %s and d.posting_date <= %s
        group by i.asset""",
        (organization, getdate(date_from), getdate(date_to)),
        as_dict=True,
    )
    return {row.asset: flt(row.residual, 2) for row in rows}


def _tax_amortization(organization, asset, date_from, date_to):
    """Tax depreciation of the asset for the period: the same method, the term not below the minimum, the straight line
    instead of the production method, 0 for a non-production asset. The months before the period only feed the
    accumulated amount."""
    from hivefirm.assets.doctype.depreciation.depreciation import calculate_amount, money, months_between

    months = frappe.db.sql(
        """select d.period_month, r.cost
        from "tabDepreciation Row" r join "tabDepreciation" d on d.name = r.parent
        where d.docstatus = 1 and d.deletion_mark = 0 and d.organization = %s and r.asset = %s
          and d.period_month <= %s order by d.period_month""",
        (organization, asset, getdate(date_to)),
        as_dict=True,
    )
    if not months:
        return 0.0
    asset_group, tax_group = frappe.db.get_value("Fixed Asset", asset, ["asset_group", "intangible_tax_group"])
    first = getdate(months[0].period_month)
    accumulated, year_start, year, total = money(0), money(0), first.year, money(0)
    for row in months:
        month = getdate(row.period_month)
        if month.year != year:
            year, year_start = month.year, accumulated
        values = _params_on(organization, asset, month)
        if values.get("non_production"):
            continue
        if asset_group == "intangible":
            minimum = INTANGIBLE_MIN_LIFE.get(tax_group, 0)
        else:
            minimum = _group_min_life(asset_group, month)
        method = values.get("depreciation_method")
        if method == "production":
            method = "straight_line"
        life = max(int(values.get("useful_life_months") or 0), minimum)
        amount = calculate_amount(
            method,
            money(row.cost),
            accumulated,
            liquidation_value=values.get("liquidation_value"),
            life_months=life,
            elapsed_months=months_between(first, month),
            year_start_accumulated=year_start,
        )
        accumulated += amount
        if month >= get_first_day(getdate(date_from)):
            total += amount
    return flt(total, 2)


_CACHE = {}


def _amortization_by_asset(organization, date_from, date_to):
    key = (organization, str(date_from), str(date_to))
    if key not in _CACHE:
        _CACHE[key] = _calculate_amortization(organization, date_from, date_to)
    return _CACHE[key]


def _calculate_amortization(organization, date_from, date_to):
    book = {}
    for row in _book_rows(organization, date_from, date_to):
        book[row.asset] = book.get(row.asset, 0) + flt(row.amount, 2)
    for asset, residual in _disposal_residuals(organization, date_from, date_to).items():
        book[asset] = book.get(asset, 0) + residual
    return {
        asset: {"book_amount": flt(amount, 2), "tax_amount": _tax_amortization(organization, asset, date_from, date_to)}
        for asset, amount in book.items()
    }


def amortization_book(organization, date_from, date_to):
    return flt(sum(v["book_amount"] for v in _amortization_by_asset(organization, date_from, date_to).values()), 2)


def amortization_tax(organization, date_from, date_to):
    return flt(sum(v["tax_amount"] for v in _amortization_by_asset(organization, date_from, date_to).values()), 2)


def amortization_components(organization, date_from, date_to):
    """A component per asset: book and tax amortization (the breakdown of the row «Амортизація»)."""
    result = []
    for asset, values in sorted(_amortization_by_asset(organization, date_from, date_to).items()):
        title = frappe.db.get_value("Fixed Asset", asset, "title") or asset
        result.append({"component": title, **values})
    return result


TAX_DIFFERENCE_KINDS = [
    {
        "kind": "Амортизація необоротних активів",
        "article": "ст. 138.1, 138.2",
        "book_amount": amortization_book,
        "tax_amount": amortization_tax,
        "adjustment": _book_minus_tax,
        "components": amortization_components,
    },
    {
        "kind": "Резерви і забезпечення",
        "article": "ст. 139.1",
        "book_amount": _zero,
        "tax_amount": _zero,
        "adjustment": _book_minus_tax,
        "components": _no_components,
    },
    {
        "kind": "Сумнівні та безнадійні борги",
        "article": "ст. 139.2",
        "book_amount": _zero,
        "tax_amount": _zero,
        "adjustment": _book_minus_tax,
        "components": _no_components,
    },
    {
        "kind": "Збитки минулих років",
        "article": "ст. 140.4.2",
        "book_amount": _zero,
        "tax_amount": _zero,
        "adjustment": _minus_tax,
        "components": _no_components,
    },
    {
        "kind": "Трансфертне ціноутворення, платежі нерезидентам, у юрисдикції з низьким рівнем оподаткування",
        "article": "ст. 39, 140.5.4, 140.5.7",
        "book_amount": _zero,
        "tax_amount": _zero,
        "adjustment": _manual,
        "components": _no_components,
    },
]

AMORTIZATION_KIND = TAX_DIFFERENCE_KINDS[0]["kind"]


def kind_rows(organization, date_from, date_to, only_kind=None):
    """Report rows: a row per kind (`indent` 0) followed by its components (`indent` 1)."""
    _CACHE.clear()  # the amounts of one report run are calculated once
    rows = []
    for entry in TAX_DIFFERENCE_KINDS:
        if only_kind and entry["kind"] != only_kind:
            continue
        book = flt(entry["book_amount"](organization, date_from, date_to), 2)
        tax = flt(entry["tax_amount"](organization, date_from, date_to), 2)
        rows.append(
            {
                "kind": entry["kind"],
                "article": entry["article"],
                "book_amount": book,
                "tax_amount": tax,
                "adjustment": entry["adjustment"](book, tax),
                "indent": 0,
            }
        )
        for part in entry["components"](organization, date_from, date_to):
            rows.append(
                {
                    "kind": part["component"],
                    "article": entry["article"],
                    "book_amount": flt(part.get("book_amount"), 2),
                    "tax_amount": flt(part.get("tax_amount"), 2),
                    "adjustment": entry["adjustment"](flt(part.get("book_amount"), 2), flt(part.get("tax_amount"), 2)),
                    "indent": 1,
                }
            )
    return rows
