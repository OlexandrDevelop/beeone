"""Convert the HTML of a print format into an .xlsx workbook.

Tables become cells (colspan/rowspan merges, bold, alignment, borders); text outside
tables becomes one row per line; numbers written in the system number format become
real numbers.
"""

import re
from io import BytesIO

from bs4 import BeautifulSoup, NavigableString, Tag
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter

SKIP_TAGS = {"script", "style", "head", "title", "meta", "link", "img", "svg", "noscript", "button", "input"}
BLOCK_TAGS = {
	"div", "p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "section", "header", "footer",
	"article", "address", "blockquote", "pre", "hr", "form", "fieldset", "dl", "dt", "dd", "main",
}  # fmt: skip
BOLD_TAGS = {"b", "strong", "th", "h1", "h2", "h3", "h4", "h5", "h6"}
MIN_WIDTH = 6
MAX_WIDTH = 60
THIN = Side(style="thin")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
SPACES = str.maketrans({" ": " ", " ": " ", " ": " ", "−": "-"})


def html_to_xlsx(html: str, decimal_separator: str = ".", thousands_separator: str = ",") -> bytes:
	"""Return the bytes of an .xlsx workbook built from the HTML of a print format."""
	return _Converter(html, decimal_separator, thousands_separator).build()


def parse_number(text: str, decimal_separator: str = ".", thousands_separator: str = ","):
	"""Return `(value, number_format)` when `text` is a plain number, else `None`.

	The given (system) format is tried first. The print forms of the app write sums in the Ukrainian way
	(«4 000,00») whatever the site default is, so an unambiguous number in another notation is read too:
	«space groups, comma fraction» needs a fraction, «comma groups, dot fraction» needs a group and a fraction.
	"""
	parsed = _parse(text, decimal_separator, thousands_separator)
	if parsed or not (text or "").strip():
		return parsed
	for dec, group, need_group in ((",", " ", False), (".", ",", True)):
		if (dec, group) == (decimal_separator, thousands_separator):
			continue
		parsed = _parse(text, dec, group)
		if parsed and "." in parsed[1] and (not need_group or "," in text):
			return parsed
	return None


def _parse(text: str, decimal_separator: str, thousands_separator: str):
	s = text.translate(SPACES).strip()
	if not s or len(s) > 30:
		return None

	groups = {" "}
	if thousands_separator and thousands_separator.strip():
		groups.add(thousands_separator.strip())
	group = "[" + "".join(re.escape(g) for g in groups) + "]"
	dec = re.escape(decimal_separator) if decimal_separator else None

	match = re.fullmatch(rf"(-?)(\d{{1,3}}(?:{group}\d{{3}})+|\d+)" + (rf"(?:{dec}(\d+))?" if dec else ""), s)
	if not match:
		return None

	sign, integer, fraction = match.group(1), match.group(2), match.group(3) if dec else None
	digits = re.sub(r"\D", "", integer)
	grouped = digits != integer
	if len(digits) > 15 or (len(digits) > 1 and digits.startswith("0") and not grouped and not fraction):
		return None

	if fraction:
		value = float(f"{sign}{digits}.{fraction}")
		number_format = ("#,##0." if grouped or len(digits) > 3 else "0.") + "0" * len(fraction)
		return value, number_format
	return int(f"{sign}{digits}"), "#,##0" if grouped else "0"


def _style(tag: Tag) -> dict[str, str]:
	result = {}
	for part in (tag.get("style") or "").split(";"):
		if ":" in part:
			key, value = part.split(":", 1)
			result[key.strip().lower()] = value.strip().lower()
	return result


def _is_hidden(tag: Tag) -> bool:
	style = _style(tag)
	return style.get("display") == "none" or style.get("visibility") == "hidden" or tag.has_attr("hidden")


def _is_bold(tag: Tag) -> bool:
	weight = _style(tag).get("font-weight", "")
	if weight in ("bold", "bolder") or (weight.isdigit() and int(weight) >= 600):
		return True
	return tag.name in BOLD_TAGS


def _align(tag: Tag) -> str | None:
	value = _style(tag).get("text-align") or (tag.get("align") or "").lower()
	if value in ("left", "center", "right"):
		return value
	classes = tag.get("class") or []
	for name, align in (("text-right", "right"), ("text-center", "center"), ("text-left", "left")):
		if name in classes:
			return align
	return None


def _has_border(tag: Tag) -> bool:
	style = _style(tag)
	for key, value in style.items():
		if key.startswith("border") and not key.endswith(("radius", "spacing", "collapse")):
			if value and not value.startswith(("none", "0")) and "hidden" not in value:
				return True
	return False


def _table_has_border(table: Tag) -> bool:
	border = str(table.get("border") or "").strip()
	if border.isdigit() and int(border) > 0:
		return True
	classes = table.get("class") or []
	return any("bordered" in c for c in classes) or _has_border(table)


def _clean(text: str) -> str:
	text = ILLEGAL_CHARACTERS_RE.sub("", text.translate({0xA0: " "}))
	return re.sub(r"[ \t\r\f\v]+", " ", re.sub(r"[ \t\r\f\v]*\n[ \t\r\f\v\n]*", "\n", text)).strip()


class _Converter:
	def __init__(self, html: str, decimal_separator: str, thousands_separator: str):
		self.soup = BeautifulSoup(html or "", "html.parser")
		self.decimal_separator = decimal_separator
		self.thousands_separator = thousands_separator
		self.wb = Workbook()
		self.ws = self.wb.active
		self.row = 1
		self.widths: dict[int, int] = {}
		self.buffer: list[tuple[str, bool]] = []
		self.after_text = False

	def build(self) -> bytes:
		self.walk(self.soup)
		self.flush()
		for col, width in self.widths.items():
			self.ws.column_dimensions[get_column_letter(col)].width = min(max(width + 2, MIN_WIDTH), MAX_WIDTH)
		with BytesIO() as out:
			self.wb.save(out)
			return out.getvalue()

	# text outside tables

	def walk(self, node: Tag, bold: bool = False):
		for child in list(node.children):
			if isinstance(child, NavigableString):
				if type(child).__name__ in ("Comment", "Doctype", "CData", "ProcessingInstruction"):
					continue
				self.buffer.append((str(child), bold))
			elif not isinstance(child, Tag) or child.name in SKIP_TAGS or _is_hidden(child):
				continue
			elif child.name == "br":
				self.buffer.append(("\n", bold))
			elif child.name == "table":
				self.flush()
				self.write_table(child)
			elif child.name in BLOCK_TAGS:
				self.flush()
				self.walk(child, bold or _is_bold(child))
				self.flush()
			else:
				self.walk(child, bold or _is_bold(child))

	def flush(self):
		pieces, self.buffer = self.buffer, []
		lines: list[list[tuple[str, bool]]] = [[]]
		for text, bold in pieces:
			for index, part in enumerate(text.split("\n")):
				if index:
					lines.append([])
				lines[-1].append((part, bold))
		for line in lines:
			text = _clean("".join(p[0] for p in line)).replace("\n", " ")
			if not text:
				continue
			meaningful = [p for p in line if p[0].strip()]
			cell = self.ws.cell(row=self.row, column=1)
			self.set_value(cell, text)
			if all(p[1] for p in meaningful):
				cell.font = Font(bold=True)
			self.row += 1
			self.after_text = True

	# tables

	def write_table(self, table: Tag):
		if table.find("table"):
			# a layout table: its cells are written one after another as text and nested tables
			for cell in table.find_all(["td", "th"]):
				if cell.find_parent("table") is table and not _is_hidden(cell):
					self.walk(cell, _is_bold(cell))
					self.flush()
			return

		if self.after_text:
			self.row += 1
		self.after_text = False
		bordered = _table_has_border(table)
		occupied: set[tuple[int, int]] = set()
		start = self.row
		max_row = start - 1
		for row_index, tr in enumerate(table.find_all("tr")):
			if _is_hidden(tr):
				continue
			r = start + row_index
			col = 1
			for cell in tr.find_all(["td", "th"], recursive=False):
				if _is_hidden(cell):
					continue
				while (r, col) in occupied:
					col += 1
				colspan = max(1, min(self._span(cell, "colspan"), 100))
				rowspan = max(1, min(self._span(cell, "rowspan"), 1000))
				for dr in range(rowspan):
					for dc in range(colspan):
						occupied.add((r + dr, col + dc))
				self.write_cell(cell, r, col, rowspan, colspan, bordered or _has_border(cell))
				max_row = max(max_row, r + rowspan - 1)
				col += colspan
		self.row = max_row + 2 if max_row >= start else self.row

	@staticmethod
	def _span(cell: Tag, attr: str) -> int:
		try:
			return int(cell.get(attr) or 1)
		except ValueError:
			return 1

	def write_cell(self, cell: Tag, r: int, c: int, rowspan: int, colspan: int, bordered: bool):
		for br in cell.find_all("br"):
			br.replace_with("\n")
		text = _clean(cell.get_text())
		target = self.ws.cell(row=r, column=c)
		is_number = self.set_value(target, text)

		align = _align(cell) or ("right" if is_number else None)
		target.alignment = Alignment(horizontal=align, vertical="top", wrap_text=True)
		bold_part = cell.find(["b", "strong"])
		if _is_bold(cell) or (bold_part and text and _clean(bold_part.get_text()) == text):
			target.font = Font(bold=True)

		if bordered:
			for rr in range(r, r + rowspan):
				for cc in range(c, c + colspan):
					self.ws.cell(row=rr, column=cc).border = BORDER
		if rowspan > 1 or colspan > 1:
			self.ws.merge_cells(start_row=r, start_column=c, end_row=r + rowspan - 1, end_column=c + colspan - 1)

		if colspan == 1 and text:
			longest = max(len(line) for line in text.split("\n"))
			self.widths[c] = max(self.widths.get(c, 0), longest)

	def set_value(self, cell, text: str) -> bool:
		parsed = parse_number(text, self.decimal_separator, self.thousands_separator)
		if parsed:
			cell.value, cell.number_format = parsed
			return True
		cell.value = text
		if cell.data_type == "f":  # never let printed text turn into a formula
			cell.data_type = "s"
		return False
