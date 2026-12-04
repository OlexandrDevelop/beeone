# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""The XML of the consolidated financial statements for ДПС (НП(С)БО 2, СКЗ 1.34.0.0): J0901703 Ф1-к «Консолідований
баланс» — the main document — with J0901801 Ф2-к, J0901902 Ф3-к (the direct method) and J0902102 Ф4-к linked.

The values are those of the printed form (blanks/forms/fin_consolidated: the group added, the intragroup items
excluded, a line changed by hand wins) in whole thousands. A line is `R<line>G3` / `R<line>G4` as in the single forms
(xml_forms/fin_statement); the lines the consolidated forms have and HiveFirm does not count (the non-controlling
share 1490, 2470, 2480, the column 11 of Ф4-к …) stay empty. Ф1-к has the КАТОТТГ of the parent (HKATOTTG) in place
of the КОАТУУ of Ф1 and the average headcount of the group (HKIL). Ф4-к: the columns 3–9 the kinds of the equity, 10
«належить власникам материнської компанії» and 12 «разом» the total."""

from beeone_app.tax_reporting.blanks.forms import fin_common as fc
from beeone_app.tax_reporting.blanks.forms import fin_consolidated as blank
from beeone_app.tax_reporting.forms import common as c
from beeone_app.tax_reporting.forms import fin_consolidated as fk
from beeone_app.tax_reporting.xml_forms import fin_statement as fs
from beeone_app.tax_reporting.xml_forms.tax_calc_pit import katottg

F1, F2, F3, F4 = ("017", "03"), ("018", "01"), ("019", "02"), ("021", "02")


def _xsd(form):
    return f"J09{form[0]}{form[1]}.xsd"


def headcount(doc):
    start, end = fc.report_period(doc)
    return int(sum(c.average_headcount(m, start, end) for m in fk.group(doc.organization))) or None


def documents(doc):
    xsd1, xsd2, xsd3, xsd4 = (_xsd(f) for f in (F1, F2, F3, F4))
    head1 = fs.header(doc, xsd1)
    head1.update({"HKATOTTG": katottg(doc), "H01": 1, "HKIL": headcount(doc)})
    body1 = {**{k: v for k, v in head1.items() if v is not None}, **fs.lines(xsd1, blank.balance(doc))}
    body2 = {**fs.header(doc, xsd2), **fs.lines(xsd2, blank.results(doc), negate={"2300"})}
    body3 = {**fs.header(doc, xsd3), **fs.lines(xsd3, blank.cash_flows(doc))}
    keys = sorted(blank.EQUITY_COLUMNS, key=blank.EQUITY_COLUMNS.get)
    columns = (*(blank.EQUITY_COLUMNS[k] for k in keys), blank.TOTAL_COLUMN)
    data = {code: (*(row.get(k) for k in keys), row.get("total")) for code, row in blank.equity_matrix(doc).items()}
    body4 = {**fs.header(doc, xsd4), **fs.lines(xsd4, data, columns=columns)}
    return [fs.document("J09", *F1, body1, "Ф1-к «Консолідований баланс»"),
            fs.document("J09", *F2, body2, "Ф2-к «Консолідований звіт про фінансові результати»"),
            fs.document("J09", *F3, body3, "Ф3-к «Консолідований звіт про рух грошових коштів»"),
            fs.document("J09", *F4, body4, "Ф4-к «Консолідований звіт про власний капітал»")]
