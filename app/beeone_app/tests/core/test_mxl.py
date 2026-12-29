"""1C MOXCEL template reader/renderer (beeone_app.core.mxl).

Pure unit tests: no Frappe site needed, only the two templates stored in
beeone_app/inventory/print_templates.  Run with
``python3 -m unittest beeone_app.tests.core.test_mxl``.
"""

import datetime
import decimal
import os
import unittest

from beeone_app.core import mxl

TEMPLATES = os.path.join(os.path.dirname(__file__), "..", "..", "inventory", "print_templates")
SKLADSKA = os.path.join(TEMPLATES, "skladska_vydatkova.mxl")
ONEC_FORMS = os.path.join(os.path.dirname(__file__), "..", "..", "onec_forms", "templates")
TTN = os.path.join(TEMPLATES, "ttn_2026.mxl")


class TestParse(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.skl = mxl.parse(SKLADSKA)
		cls.ttn = mxl.parse(TTN)

	def test_bytes_and_path_give_same_template(self):
		with open(SKLADSKA, "rb") as fh:
			tpl = mxl.parse(fh.read())
		self.assertEqual(sorted(tpl.areas), sorted(self.skl.areas))

	def test_not_moxcel_is_rejected(self):
		with self.assertRaises(ValueError):
			mxl.parse(b"{1,2,3}")

	def test_area_names(self):
		for name in ("Заголовок", "Поставщик", "Покупатель", "ДопИнформация", "ШапкаТаблицы", "Строка", "Итого", "Подписи", "ПодписиДоп"):
			self.assertIn(name, self.skl.areas)
		self.assertEqual(set(self.ttn.areas), {"Шапка", "ЗаголовокТаблицы", "Строка", "Всего", "Подписи", "ПогрузочныеОперации"})
		self.assertEqual((self.skl.areas["Заголовок"].top, self.skl.areas["Заголовок"].bottom), (1, 2))
		self.assertEqual((self.ttn.areas["Шапка"].top, self.ttn.areas["Шапка"].bottom), (1, 40))

	def test_known_cells(self):
		label = self.skl.cell(3, 1)
		self.assertEqual(label.get_text("uk"), "Постачальник:")
		self.assertEqual(label.get_text("ru"), "Поставщик:")
		value = self.skl.cell(3, 6)
		self.assertEqual(value.get_text(), "ПредставлениеПоставщика")
		self.assertEqual(value.details, "Поставщик")
		self.assertEqual(self.skl.effective_format(3, 6).fill, "parameter")
		self.assertEqual(self.skl.effective_format(3, 1).fill, "text")
		template = self.ttn.cell(7, 10)
		self.assertEqual(self.ttn.effective_format(7, 10).fill, "template")
		self.assertEqual(template.get_text(), "[НомерДокумента] [ДатаДокумента]")

	def test_parameters(self):
		self.assertEqual(self.skl.parameters("Строка"), ["НомерСтроки", "Товар", "Количество", "ЕдиницаЦены"])
		self.assertIn("НомерДокумента", self.ttn.parameters("Шапка"))
		self.assertIn("ДокументыСопровождения", self.ttn.parameters("Строка"))

	def test_column_widths(self):
		for tpl in (self.skl, self.ttn):
			for cs in tpl.column_sets.values():
				self.assertEqual(len(cs.widths), cs.count)
				self.assertTrue(all(w > 0 for w in cs.widths))
				self.assertGreater(sum(cs.widths), 0)
		self.assertEqual(len(self.ttn.column_sets), 6)
		self.assertEqual(self.ttn.column_set_for_row(47).count, 12)

	def test_sheet_default_column_width(self):
		"""A column without its own width takes the sheet's default format width (ОприходованиеТоваров: 24)."""
		tpl = mxl.parse(os.path.join(os.path.dirname(__file__), "..", "..", "onec_forms", "templates", "oprybutkuvannia.mxl"))
		cs = tpl.column_sets[mxl.ZERO_UUID]
		self.assertEqual(cs.widths[0], 24)
		self.assertLess(mxl.width_mm(sum(cs.widths)), 190)

	def test_merges_inside_grid(self):
		for tpl in (self.skl, self.ttn):
			self.assertTrue(tpl.merges)
			for left, top, right, bottom in tpl.merges:
				self.assertLessEqual(left, right)
				self.assertLessEqual(top, bottom)
				self.assertGreaterEqual(left, 0)
				self.assertLess(bottom, tpl.row_count)
				self.assertLess(right, tpl.column_set_for_row(top).count)

	def test_fonts_lines_and_page(self):
		title = self.skl.effective_format(1, 1)
		font = self.skl.fonts[title.get("font")]
		self.assertEqual((font.name, font.size, font.bold), ("Arial", 14.0, True))
		self.assertTrue(self.skl.fonts[self.skl.effective_format(3, 1).get("font")].underline)
		self.assertEqual(self.skl.lines[0], mxl.Line(1, 2))
		self.assertEqual(self.skl.page.orientation, "portrait")
		self.assertEqual(self.ttn.page.orientation, "landscape")
		# the template itself is not "fit to page" (key 3 of the print settings is "collate", fitToPage is key 12): the
		# module passes fit_to_width=True; margins: top/bottom 10, left/right 0 for the warehouse form (T-3063)
		self.assertFalse(self.ttn.page.fit_to_width)
		self.assertEqual(self.skl.page.margins_mm, (0.0, 10.0, 0.0, 10.0))


class TestRender(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.skl = mxl.parse(SKLADSKA)
		cls.ttn = mxl.parse(TTN)

	def test_page_margins_are_not_smaller_than_a_printer_can_print(self):
		page = mxl.Page(margins_mm=(0, 0, 7, 10))
		self.assertEqual(mxl.print_margins(page), (5.0, 5.0, 7.0, 10.0))

	def test_empty_columns_on_the_right_of_a_wide_form_are_dropped(self):
		# П-1 of 1995: 105 columns, 1.7 m with the empty ones — the print was scaled down to 0.8 pt
		tpl = mxl.parse(os.path.join(ONEC_FORMS, "p1_1995.xml"))
		self.assertLess(max(mxl.width_mm(sum(cs.widths)) for cs in tpl.column_sets.values()), 400)

	def test_rows_of_empty_boxes_have_the_height_of_a_line(self):
		# П-5 of 1995: 40 empty rows of two tables had no height, their borders made a black strip
		tpl = mxl.parse(os.path.join(ONEC_FORMS, "p5_1995.xml"))
		row = tpl.areas["Форма"].bottom
		self.assertIn('<tr style="height:', mxl._render_rows(tpl, row, row, {}, "uk")[0])

	def test_text_is_cut_at_the_next_filled_cell_and_right_text_spills_to_the_left(self):
		html = mxl.page_css(self.skl)
		self.assertIn(".mxl-r{direction:rtl", html)
		self.assertNotIn("flex", html)

	def test_long_name_in_the_first_column_fits_its_cell(self):
		css = "font-size:9pt;font-weight:bold"
		self.assertEqual(mxl._fit_first_cell(css, "ТОВ", 60), css)
		self.assertIn("font-size:6pt", mxl._fit_first_cell(css, "ТОВАРИСТВО З ОБМЕЖЕНОЮ ВІДПОВІДАЛЬНІСТЮ" * 2, 60))

	def test_area_fragment(self):
		html = mxl.render_area(self.skl, "Заголовок", {"ТекстЗаголовка": "Складська видаткова № 1"})
		self.assertTrue(html.startswith('<table class="mxl"'))
		self.assertIn("<colgroup>", html)
		self.assertIn("Складська видаткова № 1", html)
		self.assertIn("font-size:14pt", html)
		self.assertIn("height:21pt", html)

	def test_render_escapes_html(self):
		html = mxl.render_area(self.skl, "Строка", {"Товар": '<script>alert("x")</script> & Co', "НомерСтроки": 1})
		self.assertNotIn("<script>", html)
		self.assertIn("&lt;script&gt;", html)
		self.assertIn("&amp; Co", html)

	def test_number_format_applied(self):
		html = mxl.render_area(self.skl, "СтрокаСкидка", {"Цена": decimal.Decimal("1234.5"), "Количество": 2.5})
		self.assertIn("1 234,50", html)
		self.assertIn(">2,5<", html)

	def test_template_cell_substitution(self):
		html = mxl.render_area(self.ttn, "Шапка", {"НомерДокумента": "77", "ДатаДокумента": "1 грудня"})
		self.assertIn("77 1 грудня", html)

	def test_merges_become_spans(self):
		html = mxl.render_area(self.skl, "ШапкаТаблицы")
		self.assertIn('rowspan="2"', html)
		self.assertIn('colspan="22"', html)

	def test_areas_with_other_column_set_get_own_table(self):
		html = mxl.render_fragment(self.ttn, [("ЗаголовокТаблицы", {}), ("Строка", {}), ("Всего", {})])
		self.assertEqual(html.count("<table"), 2)  # 9-column title row, then the 12-column grid

	def test_document(self):
		doc = mxl.render_areas(self.ttn, [("Шапка", {}), "\f", ("ЗаголовокТаблицы", {})])
		self.assertIn("@page{size:297mm 210mm", doc)
		self.assertIn("mxl-page-break", doc)
		self.assertTrue(doc.startswith("<!DOCTYPE html>"))


class TestFormatValue(unittest.TestCase):
	def test_numbers(self):
		self.assertEqual(mxl.format_value(decimal.Decimal("1234567.891"), "ЧЦ=15; ЧДЦ=2"), "1 234 567,89")
		self.assertEqual(mxl.format_value(10), "10")
		self.assertEqual(mxl.format_value(2.50), "2,5")
		self.assertEqual(mxl.format_value(1234.5, "ЧГ="), "1234,5")
		self.assertEqual(mxl.format_value(-5, "ЧДЦ=3"), "-5,000")
		self.assertEqual(mxl.format_value(0, "ЧДЦ=2; ЧН=-"), "-")
		self.assertEqual(mxl.format_value(None, "ЧДЦ=2"), "")

	def test_dates(self):
		day = datetime.date(2026, 11, 3)
		self.assertEqual(mxl.format_value(day, "ДФ=dd.MM.yyyy"), "03.11.2026")
		self.assertEqual(mxl.format_value(day, "ДФ='\"dd\" MMMM yyyy'"), '"03" листопада 2026')
		self.assertEqual(mxl.format_value(day), "03.11.2026")


if __name__ == "__main__":
	unittest.main()
