from io import BytesIO

from openpyxl import load_workbook

import frappe
from beeone_app.tests.base import BeeOneTestCase
from frappe.utils.print_format import download_xlsx
from frappe.utils.print_xlsx import html_to_xlsx, parse_number

HTML = """
<html><head><style>td{color:red}</style></head><body>
<div><b>Invoice 1</b><br>Seller: ACME</div>
<table class="table table-bordered">
<thead><tr><th colspan="2">Item</th><th rowspan="2">Total</th></tr><tr><th>Qty</th><th>Price</th></tr></thead>
<tbody>
<tr><td>Bolt</td><td>10</td><td>1 234,56</td></tr>
<tr><td colspan="2" style="text-align:right"><b>Sum</b></td><td>=SUM(A1)</td></tr>
</tbody></table>
<p>Signed</p>
</body></html>
"""


def _load(content: bytes):
	return load_workbook(BytesIO(content)).active


class TestPrintXlsx(BeeOneTestCase):
	def test_parse_number(self):
		self.assertEqual(parse_number("1 234,56", ",", " "), (1234.56, "#,##0.00"))
		self.assertEqual(parse_number("1 234,56", ",", " "), (1234.56, "#,##0.00"))
		self.assertEqual(parse_number("1,234.50", ".", ","), (1234.5, "#,##0.00"))
		self.assertEqual(parse_number("-12", ".", ","), (-12, "0"))
		self.assertEqual(parse_number("0,5", ",", " "), (0.5, "0.0"))
		self.assertIsNone(parse_number("007", ".", ","))
		self.assertIsNone(parse_number("12 UAH", ".", ","))
		self.assertIsNone(parse_number("1.2.3", ".", ","))
		self.assertIsNone(parse_number("", ".", ","))

	def test_parse_number_ukrainian_notation_under_other_system_format(self):
		self.assertEqual(parse_number("4 000,00", ".", ","), (4000.0, "#,##0.00"))
		self.assertEqual(parse_number("200,00", ".", ","), (200.0, "0.00"))
		self.assertEqual(parse_number("1,234.56", ",", " "), (1234.56, "#,##0.00"))
		self.assertIsNone(parse_number("1.5", ",", " "))  # no group: ambiguous
		self.assertIsNone(parse_number("UA21 3223 1300 0002 6007 2335 6600 1", ".", ","))
		self.assertIsNone(parse_number("0012 345,67 ab", ".", ","))
		self.assertIsNone(parse_number("1" * 16 + ",00", ".", ","))

	def test_html_with_ukrainian_sums_and_comma_system_format(self):
		html = "<table><tr><td>4 000,00</td><td>200,00</td><td>00123</td></tr></table>"
		ws = _load(html_to_xlsx(html, ".", ","))
		self.assertEqual(ws["A1"].value, 4000.0)
		self.assertEqual(ws["A1"].number_format, "#,##0.00")
		self.assertEqual(ws["B1"].value, 200.0)
		self.assertEqual(ws["C1"].value, "00123")

	def test_table_merges_bold_borders_and_numbers(self):
		ws = _load(html_to_xlsx(HTML, ",", " "))
		self.assertEqual(ws["A1"].value, "Invoice 1")
		self.assertTrue(ws["A1"].font.bold)
		self.assertEqual(ws["A2"].value, "Seller: ACME")

		# the table starts after the text rows and one blank row
		self.assertEqual(ws["A4"].value, "Item")
		merged = {str(r) for r in ws.merged_cells.ranges}
		self.assertIn("A4:B4", merged)  # colspan
		self.assertIn("C4:C5", merged)  # rowspan
		self.assertIn("A7:B7", merged)
		self.assertTrue(ws["A4"].font.bold)
		self.assertIsNotNone(ws["B4"].border.right.style)  # border reaches the merged area

		self.assertEqual(ws["B6"].value, 10)
		self.assertEqual(ws["C6"].value, 1234.56)
		self.assertEqual(ws["C6"].number_format, "#,##0.00")
		self.assertEqual(ws["A7"].alignment.horizontal, "right")
		self.assertTrue(ws["A7"].font.bold)
		self.assertEqual(ws["A9"].value, "Signed")

	def test_text_is_never_a_formula(self):
		ws = _load(html_to_xlsx(HTML, ",", " "))
		self.assertEqual(ws["C7"].data_type, "s")
		self.assertEqual(ws["C7"].value, "=SUM(A1)")

	def test_nested_layout_table_is_flattened(self):
		html = "<table><tr><td><table><tr><td>Inner</td></tr></table>Tail</td></tr></table>"
		ws = _load(html_to_xlsx(html))
		self.assertEqual([ws["A1"].value, ws["A3"].value], ["Inner", "Tail"])

	def test_endpoint_returns_xlsx(self):
		todo = frappe.get_doc(doctype="ToDo", description="xlsx export 1 234", allocated_to="Administrator").insert()
		download_xlsx("ToDo", todo.name)
		self.assertEqual(frappe.local.response.type, "download")
		self.assertTrue(frappe.local.response.filename.endswith(".xlsx"))
		ws = _load(frappe.local.response.filecontent)
		self.assertGreater(ws.max_row, 0)

	def test_endpoint_checks_print_permission(self):
		todo = frappe.get_doc(doctype="ToDo", description="private", allocated_to="Administrator").insert()
		frappe.local.response.pop("filecontent", None)
		frappe.set_user("Guest")
		try:
			with self.assertRaises(frappe.PermissionError):
				download_xlsx("ToDo", todo.name)
		finally:
			frappe.set_user("Administrator")
		self.assertNotIn("filecontent", frappe.local.response)


class TestPrintXlsxOfDocuments(BeeOneTestCase):
    """The 1C forms of a receipt, a shipment and an invoice for payment export to a readable workbook."""

    def _export(self, doctype, doc, print_format):
        frappe.local.response.pop("filecontent", None)
        download_xlsx(doctype, doc.name, format=print_format)
        self.assertEqual(frappe.local.response.type, "download")
        html = frappe.get_print(doctype, doc.name, print_format, doc=doc)
        self.has_bold_in_form = "font-weight:bold" in html
        return _load(frappe.local.response.filecontent)

    def _check(self, ws):
        numbers = [c.value for row in ws.iter_rows() for c in row if isinstance(c.value, (int, float))]
        self.assertTrue(numbers, "no numeric cells")
        self.assertTrue(ws.merged_cells.ranges, "no merged cells")
        if self.has_bold_in_form:
            self.assertTrue(any(c.font.bold for row in ws.iter_rows() for c in row if c.value), "no bold cells")
        self.assertTrue(any(c.border.left.style for row in ws.iter_rows() for c in row), "no borders")

    def test_purchase_receipt(self):
        from beeone_app.tests.factories.purchases import make_purchase_receipt

        self._check(self._export("Purchase Receipt", make_purchase_receipt(), "Прибуткова накладна (1С)"))

    def test_sales_shipment(self):
        from beeone_app.tests.factories.sales import make_sales_shipment

        self._check(self._export("Sales Shipment", make_sales_shipment(), "Видаткова накладна (1С)"))

    def test_invoice_for_payment(self):
        from beeone_app.tests.factories.sales import make_invoice_for_payment

        self._check(self._export("Sales Invoice for Payment", make_invoice_for_payment(), "Рахунок на оплату (1С)"))
