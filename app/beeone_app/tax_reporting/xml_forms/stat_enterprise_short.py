# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of № 1-підприємництво (річна) «Структурне обстеження підприємства» for Держстат through the gateway of ДПС:
S0400124 (наказ Держстату від 20.06.2025 № 96, from the report for 2025; СКЗ 1.34.9.0) and S0400123 (наказ № 72 від
29.03.2024, the report for 2024; СКЗ 1.34.0.0).

The values are those of the printed form (blanks/forms/_official_forms.enterprise_annual, one source
`_enterprise_values`), the elements are `A<row>_<graph>`:

- Розділ 3, row 300 «Усього» and one row of the main КВЕД of the organization (tables T1 / T2: G1S the code; the
  name of the activity, T1 G2S, is not kept in HiveFirm):
  гр.1 the average number (A300_1, T1 G3), гр.2 the revenue (A300_2, T1 G4), гр.5 the capital investments in the
  material assets (A300_5, T1 G7); гр.8–17 (A300_9…A300_18, T2 G4…G13): the depreciation, the wages, the social
  contributions, the stocks of the work in progress / the finished products / the goods at the beginning and at the end
  of the year, the goods bought for resale. The elements of the graphs 6–17 of row 300 keep the numbers of the form of
  2020 (S0400120 had 18 graphs, the graph 6 was dropped from S0400121): гр.N → A300_{N+1}; T2 counts from гр.6 (G2).
  Тис. грн with one decimal.
- Розділ 6: A600 the average number in full-time equivalent, A601 the hours worked.
- Розділ 7: A700_1 / A700_2 the production stocks at the beginning / the end of the year.
- Розділ 8 (тис. грн, whole): A<row>_<graph> for the rows 1000…1500 and the graphs HiveFirm counts (1, 3, 5, 9–13).
- Розділ 9: гр.1 of the rows 2000 (all), 2100 (material), 2300 (intangible).

Not filled (HiveFirm has no data): Розділи 1, 2, 4, 5, 9.2, 10, the graphs 3, 4, 6, 7 of Розділ 3.
"""

from decimal import ROUND_HALF_UP, Decimal

from frappe import _
from frappe.utils import flt, getdate

from beeone_app.tax_reporting import xml_export
from beeone_app.tax_reporting.blanks.forms import _official_forms
from beeone_app.tax_reporting.blanks.forms import _staff_common as staff
from beeone_app.tax_reporting.xml_forms import fin_statement as fs
from beeone_app.tax_reporting.xml_forms import statistics_2026

C_DOC, SUB = "S04", "001"
# (first year of the report, version)
VERSIONS = ((2024, "23"), (2025, "24"))
SECTION8_GRAPHS = (1, 3, 5, 9, 10, 11, 12, 13)


def version_of(year):
    found = None
    for first, version in VERSIONS:
        if year >= first:
            found = version
    if not found:
        raise xml_export.XmlExportError(_("XML 1-підприємництво формується зі звіту за 2024 рік"))
    return found


def _k(value, digits):
    """Hryvnias → thousands (one decimal for Розділи 3, 7; whole for 8, 9)."""
    return Decimal(str(flt(value) / 1000)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)


def values(doc):
    """{element: value} of the form (without the zero cells)."""
    v = _official_forms._enterprise_values(doc)
    kved = (staff.org_info(doc.organization).kved or "").strip()[:5]
    k1 = lambda x: _k(x, 1)  # noqa: E731
    section3 = {1: v.employees, 2: k1(v.revenue), 5: k1(v.capital_material), 8: k1(v.depreciation), 9: k1(v.wages),
                10: k1(v.social), 11: k1(v.wip[0]), 12: k1(v.wip[1]), 13: k1(v.finished[0]), 14: k1(v.finished[1]),
                15: k1(v.goods[0]), 16: k1(v.goods[1]), 17: k1(v.goods_bought)}
    out = {}
    for graph, value in section3.items():
        out[f"A300_{graph if graph <= 5 else graph + 1}"] = value
    if kved:
        # the row of the main activity: T1 гр.1–5 (G3…G7), T2 гр.6–17 (G2…G13)
        out["T1RXXXXG1S"], out["T2RXXXXG1S"] = {1: kved}, {1: kved}
        for graph, value in section3.items():
            out[f"T1RXXXXG{graph + 2}" if graph <= 5 else f"T2RXXXXG{graph - 4}"] = {1: value}
    out.update({"A600": v.employees, "A601": v.hours, "A700_1": k1(v.stock[0]), "A700_2": k1(v.stock[1])})
    for row, graphs in v.assets.items():
        for graph in SECTION8_GRAPHS:
            out[f"A{row}_{graph}"] = _k(graphs.get(graph), 0) if graphs.get(graph) is not None else None
    out.update({"A2000_1": _k(v.capital_all, 0), "A2100_1": _k(v.capital_material, 0),
                "A2300_1": _k(v.capital_intangible, 0)})
    return out


def _empty(value):
    if isinstance(value, dict):
        return all(_empty(x) for x in value.values())
    return value in (None, "") or (not isinstance(value, str) and not flt(value))


def body(doc, xsd):
    names = fs.body_names(xsd)
    out = statistics_2026.respondent(doc, names)
    data = {k: v for k, v in values(doc).items() if k in names and not _empty(v)}
    if not any(k.startswith("T1RXXXXG") and k != "T1RXXXXG1S" for k in data):
        data.pop("T1RXXXXG1S", None)
    if not any(k.startswith("T2RXXXXG") and k != "T2RXXXXG1S" for k in data):
        data.pop("T2RXXXXG1S", None)
    out.update(data)
    if not data:
        out["ZERO_ZVIT"] = 1
    return out


def documents(doc):
    if (doc.periodicity or "year") != "year":
        raise xml_export.XmlExportError(_("1-підприємництво (річна) подається за рік"))
    version = version_of(getdate(doc.period_to).year)
    xsd = f"{C_DOC}{SUB}{version}.xsd"
    return [fs.document(C_DOC, SUB, version, body(doc, xsd), "1-підприємництво (річна)")]
