"""XML reader of 1C spreadsheet templates (Template.xml of the Configurator dump) in beeone_app.core.mxl (T-3063).

Pure unit tests: no Frappe site needed.  The XML fixtures in ``mxl_xml/`` are copies of
ref/1c-utp-1.2.76.1/.../Template.xml (1C UTP 1.2.76.1); the binary twins are the ``onec_forms/templates/*.mxl``.
Run with ``python3 -m unittest beeone_app.tests.core.test_mxl_xml``.
"""

import os
import unittest

from beeone_app.core import mxl

HERE = os.path.dirname(__file__)
XML = os.path.join(HERE, "mxl_xml")
MXL = os.path.join(HERE, "..", "..", "onec_forms", "templates")

# (name of the fixture / of the binary template, areas that must exist, parameters of the first of them)
PAIRS = {
	"realizatsiia_nakladna": "РеализацияТоваровУслуг/Накладная",
	"ko1_2018": "КО1_2018",
	"nadkhodzhennia_nakladna": "ПоступлениеТоваровУслуг/Накладная",
}


def _norm(text):
	return text.replace("\r\n", "\n").replace("\r", "\n")  # XML parsers fold CRLF to LF; the renderer does too


def _texts(tpl):
	out = {}
	for ri, row in tpl.rows.items():
		for ci, cell in row.cells.items():
			if cell.text or cell.details:
				out[(ri, ci)] = ({k: _norm(v) for k, v in cell.text.items()}, cell.details)
	return out


class TestXmlEqualsBinary(unittest.TestCase):
	"""The same template in both formats gives the same model and the same HTML (AC1, AC2)."""

	@classmethod
	def setUpClass(cls):
		cls.pairs = {
			name: (mxl.parse(os.path.join(MXL, name + ".mxl")), mxl.parse(os.path.join(XML, name + ".xml")))
			for name in PAIRS
		}

	def test_areas_incl_column_set_and_bounds(self):
		for name, (b, x) in self.pairs.items():
			with self.subTest(name):
				self.assertEqual(b.areas, x.areas)
				self.assertTrue(b.areas)

	def test_parameters(self):
		for name, (b, x) in self.pairs.items():
			with self.subTest(name):
				self.assertEqual(b.parameters(), x.parameters())
				for area in b.areas:
					self.assertEqual(b.parameters(area), x.parameters(area), area)

	def test_cell_texts_and_details(self):
		for name, (b, x) in self.pairs.items():
			with self.subTest(name):
				self.assertEqual(_texts(b), _texts(x))

	def test_merges(self):
		for name, (b, x) in self.pairs.items():
			with self.subTest(name):
				self.assertEqual(sorted(b.merges), sorted(x.merges))

	def test_columns_and_rows(self):
		for name, (b, x) in self.pairs.items():
			with self.subTest(name):
				self.assertEqual(b.row_count, x.row_count)
				self.assertEqual(b.row_column_set, x.row_column_set)
				self.assertEqual({k: s.widths for k, s in b.column_sets.items()}, {k: s.widths for k, s in x.column_sets.items()})
				self.assertEqual(b.default_lang, x.default_lang)
				self.assertEqual(sorted(b.languages), sorted(x.languages))

	def test_rendered_html_is_equal(self):
		for name, (b, x) in self.pairs.items():
			for area in b.areas:
				params = {p: "Знач" for p in b.parameters(area)}
				with self.subTest(name, area=area):
					self.assertEqual(
						mxl.render_area(b, area, params).replace("\r", ""),
						mxl.render_area(x, area, params),
					)

	def test_render_areas_document_and_page(self):
		b, x = self.pairs["realizatsiia_nakladna"]
		parts = [("Заголовок", {"ТекстЗаголовка": "Накладна № 5"}), ("Подписи", {})]
		self.assertEqual(mxl.render_areas(b, parts), mxl.render_areas(x, parts))
		self.assertIn("Накладна № 5", mxl.render_areas(x, parts))
		# left/right margin 0, top/bottom 10 mm: printSettings order is top, left, bottom, right
		self.assertEqual(x.page.margins_mm, (0.0, 10.0, 0.0, 10.0))
		self.assertEqual(b.page.margins_mm, x.page.margins_mm)
		self.assertEqual((x.page.paper, x.page.orientation, x.page.scale), (9, "portrait", 100))

	def test_known_values(self):
		_, x = self.pairs["realizatsiia_nakladna"]
		self.assertEqual(x.row_count, 93)
		self.assertEqual(len(x.column_sets[mxl.ZERO_UUID].widths), 38)
		self.assertEqual((x.areas["Заголовок"].top, x.areas["Заголовок"].bottom), (1, 3))
		self.assertIn((1, 2, 37, 2), x.merges)  # <merge><r>2</r><c>1</c><w>36</w>: columns 1..37 of row 2
		self.assertIn("ТекстЗаголовка", x.parameters("Заголовок"))
		self.assertEqual(x.cell(4, 6).details, "Поставщик")  # <detailParameter>
		self.assertEqual(x.cell(4, 1).get_text("uk"), "Постачальник:")
		self.assertEqual(x.cell(4, 1).get_text("ru"), "Поставщик:")

	def test_ko1_column_sets(self):
		b, x = self.pairs["ko1_2018"]
		self.assertEqual(len(x.column_sets), 5)  # <columns><id> sets with their own grids
		self.assertEqual(sorted(s.count for s in x.column_sets.values()), sorted(s.count for s in b.column_sets.values()))

	def test_binary_font_version_6(self):
		# the .mxl made by an older 1C (font record {6,0,...}) used to fall back to Arial 10 for every font
		tpl = mxl.parse(os.path.join(MXL, "nadkhodzhennia_nakladna.mxl"))
		self.assertEqual((tpl.fonts[0].size, tpl.fonts[0].bold), (14.0, True))
		self.assertTrue(tpl.fonts[1].underline)


SMALL = """﻿<?xml version="1.0" encoding="UTF-8"?>
<document xmlns="http://v8.1c.ru/8.2/data/spreadsheet" xmlns:v8="http://v8.1c.ru/8.1/data/core" xmlns:v8ui="http://v8.1c.ru/8.1/data/ui" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
	<languageSettings><currentLanguage>ru</currentLanguage><defaultLanguage>ru</defaultLanguage>
		<languageInfo><id>ru</id></languageInfo><languageInfo><id>uk</id></languageInfo></languageSettings>
	<columns><formatIndex>1</formatIndex><size>3</size>
		<columnsItem><index>0</index><column><formatIndex>2</formatIndex></column></columnsItem></columns>
	<rowsItem><index>0</index><row>
		<c><c><f>3</f><tl><v8:item><v8:lang>ru</v8:lang><v8:content>Сумма</v8:content></v8:item><v8:item><v8:lang>uk</v8:lang><v8:content> Сума </v8:content></v8:item></tl></c></c>
		<c><i>2</i><c><f>4</f><parameter>Итого</parameter></c></c>
	</row></rowsItem>
	<rowsItem><index>1</index><indexTo>2</indexTo><row><formatIndex>1</formatIndex><empty>true</empty></row></rowsItem>
	<rowsItem><index>3</index><row><c><c><f>5</f><tl><v8:item><v8:lang>ru</v8:lang><v8:content>Всего: [Итого] грн</v8:content></v8:item></tl></c></c></row></rowsItem>
	<printSettings><pageOrientation>Landscape</pageOrientation><scale>90</scale><topMargin>500</topMargin><leftMargin>1500</leftMargin>
		<bottomMargin>700</bottomMargin><rightMargin>900</rightMargin><fitToPage>true</fitToPage><collate>true</collate><paper>9</paper></printSettings>
	<line width="2" gap="false"><v8ui:style xsi:type="v8ui:SpreadsheetDocumentCellLineType">Solid</v8ui:style></line>
	<font faceName="Times New Roman" height="12" bold="true" italic="false" underline="false" strikeout="false" kind="Absolute"/>
	<format><width>10</width></format>
	<format><width>20</width></format>
	<format><font>0</font><border>0</border><backColor>#EEEEEE</backColor><horizontalAlignment>Center</horizontalAlignment></format>
	<format><horizontalAlignment>Right</horizontalAlignment><fillType>Parameter</fillType>
		<format><v8:item><v8:lang>ru</v8:lang><v8:content>ЧДЦ=2</v8:content></v8:item></format></format>
	<format><fillType>Template</fillType></format>
	<defaultFormatIndex>1</defaultFormatIndex>
	<height>4</height>
	<merge><r>0</r><c>0</c><w>1</w></merge>
	<namedItem xsi:type="NamedItemCells"><name>Шапка</name><area><type>Rows</type><beginRow>0</beginRow><endRow>0</endRow><beginColumn>-1</beginColumn><endColumn>-1</endColumn></area></namedItem>
	<namedItem xsi:type="NamedItemCells"><name>Итог</name><area><type>Rows</type><beginRow>3</beginRow><endRow>3</endRow><beginColumn>-1</beginColumn><endColumn>-1</endColumn></area></namedItem>
	<namedItem xsi:type="NamedItemDrawing"><name>Картинка</name></namedItem>
</document>
"""


class TestSmallXml(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.tpl = mxl.parse(SMALL.encode("utf-8"))

	def test_model(self):
		t = self.tpl
		self.assertEqual(sorted(t.areas), ["Итог", "Шапка"])  # a drawing is not an area
		self.assertEqual(t.row_count, 4)
		self.assertEqual(t.column_sets[mxl.ZERO_UUID].widths, [20, 10, 10])  # column 0 has format 2 (20), the others the default format 1 (10)
		self.assertEqual(t.merges, [(0, 0, 1, 0)])
		# a cell without <i> follows the previous one, <i> sets the column; the text keeps its spaces
		self.assertEqual(t.cell(0, 0).text, {"ru": "Сумма", "uk": " Сума "})
		self.assertEqual(t.cell(0, 2).text, {"": "Итого"})
		self.assertEqual(t.parameters(), ["Итого"])
		self.assertEqual(t.format(4).fill, "parameter")
		self.assertEqual(t.number_formats, [{}, {"ru": "ЧДЦ=2"}])  # index 0 = no format
		self.assertEqual(sorted(t.rows), [0, 1, 2, 3])  # <indexTo> repeats the row

	def test_page(self):
		p = self.tpl.page
		self.assertEqual((p.orientation, p.scale, p.fit_to_width, p.paper), ("landscape", 90, True, 9))
		self.assertEqual(p.margins_mm, (15.0, 5.0, 9.0, 7.0))  # left, top, right, bottom

	def test_render_with_amounts(self):
		html = mxl.render_area(self.tpl, "Шапка", {"Итого": 1234.5}, "uk")
		self.assertIn("Сума", html)
		self.assertIn("1 234,50", html)  # ЧДЦ=2, group separator NBSP
		self.assertIn("border-left:2px solid #000", html)
		self.assertIn("background:#eeeeee", html)
		self.assertIn("font-family:'Times New Roman'", html)
		self.assertIn('colspan="2"', html)
		self.assertIn("Всего: 99,5 грн", mxl.render_area(self.tpl, "Итог", {"Итого": 99.5}, "ru"))

	def test_invalid_input(self):
		with self.assertRaises(ValueError):
			mxl.parse(b"garbage")
		with self.assertRaises(ValueError):
			mxl.parse(b"<root/>")


if __name__ == "__main__":
	unittest.main()
