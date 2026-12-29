"""Reader and HTML renderer for 1C:Enterprise 8 spreadsheet templates (MOXCEL).

A 1C template ("макет", *.mxl) stored inside a configuration or an external
data processor is the binary magic ``MOXCEL`` + a few header bytes followed by
the 1C "brace" serialization (``{8,1,11,{...},...}``) in UTF-8.  There is no
public specification; the meaning of every field used here was reverse
engineered from real templates and is documented in
``beeone_app/inventory/print_templates/README.md``.

Public API::

    tpl = parse(path_or_bytes)
    html = render_area(tpl, "Заголовок", {"ТекстЗаголовка": "..."})
    doc = render_areas(tpl, [("Шапка", {...}), ("Строка", {...}), ...])

``render_area`` returns a ``<table>`` fragment, ``render_areas`` a complete
HTML document with A4 print CSS.  Pure Python, no dependencies.
"""

from __future__ import annotations

import datetime as _dt
import decimal
import html as _html
import os
import re
from dataclasses import dataclass, field

__all__ = [
	"parse",
	"render_area",
	"render_areas",
	"render_fragment",
	"page_css",
	"format_value",
	"Template",
	"Cell",
	"Format",
	"Font",
	"Line",
	"Area",
	"ColumnSet",
	"Page",
]

# ---------------------------------------------------------------------------
# Units
# ---------------------------------------------------------------------------
# Row height is stored in 1/4 pt (a 12 pt row is stored as 48).
ROW_UNITS_PER_PT = 4.0
# Column width is stored in 1/8 of 1C's "standard character width" (the
# width shown in the designer is stored/8).  One standard character of the
# default spreadsheet font is taken as 7 px at 96 dpi (Arial 10 digit width),
# i.e. 1 stored unit = 7/8 px = 0.875 px = 0.2315 mm.  See README.md for the
# reasoning.
PX_PER_WIDTH_UNIT = 7.0 / 8.0
MM_PER_PX = 25.4 / 96.0
# Columns without an explicit width use 1C's default column width.
DEFAULT_COLUMN_WIDTH = 80
DEFAULT_FONT = ("Arial", 10.0)

NBSP = "\u00a0"


def width_mm(units: float) -> float:
	return units * PX_PER_WIDTH_UNIT * MM_PER_PX


def height_pt(units: float) -> float:
	return units / ROW_UNITS_PER_PT


# ---------------------------------------------------------------------------
# Brace tree
# ---------------------------------------------------------------------------


def _brace_parse(text: str):
	"""Parse 1C brace serialization into nested lists of strings."""
	n = len(text)
	i = 0
	stack: list[list] = []
	root = None
	while i < n:
		ch = text[i]
		if ch == "{":
			node: list = []
			if stack:
				stack[-1].append(node)
			else:
				root = node
			stack.append(node)
			i += 1
		elif ch == "}":
			stack.pop()
			i += 1
			if not stack:
				break
		elif ch in " \r\n\t,":
			i += 1
		elif ch == '"':
			j = i + 1
			parts = []
			while True:
				k = text.index('"', j)
				parts.append(text[j:k])
				if k + 1 < n and text[k + 1] == '"':
					parts.append('"')
					j = k + 2
					continue
				i = k + 1
				break
			stack[-1].append(_Str("".join(parts)))
		else:
			j = i
			while j < n and text[j] not in ",}\r\n":
				j += 1
			stack[-1].append(text[i:j].strip())
			i = j
	return root


class _Str(str):
	"""A quoted string literal (distinguishes "" from bare tokens)."""


def _load_root(data: bytes):
	if not data.startswith(b"MOXCEL"):
		raise ValueError("not a 1C MOXCEL spreadsheet template")
	start = data.index(b"{")
	text = data[start:].decode("utf-8-sig")
	return _brace_parse(text)


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------

# Line types (first number of a line record); 1C's ТипЛинииЯчейкиТабличногоДокумента.
LINE_CSS = {0: "none", 1: "solid", 2: "dotted", 3: "dashed", 4: "dashed", 5: "dashed", 6: "double"}


@dataclass
class Line:
	kind: int  # 0 none, 1 solid, 2 dotted, 3..5 dashes, 6 double
	width: int  # px

	def css(self) -> str:
		style = LINE_CSS.get(self.kind, "solid")
		if style == "none" or self.width <= 0:
			return "none"
		width = self.width
		if style == "double":
			width = max(3, width * 3)
		return f"{width}px {style} #000"


@dataclass
class Font:
	name: str = DEFAULT_FONT[0]
	size: float = DEFAULT_FONT[1]  # pt
	bold: bool = False
	italic: bool = False
	underline: bool = False
	strike: bool = False
	scale: int = 100
	raw: list = field(default_factory=list, repr=False)

	def css(self) -> str:
		family = self.name.replace('"', "")
		parts = [f"font-family:'{family}',Arial,'Liberation Sans',Helvetica,sans-serif", f"font-size:{_num(self.size)}pt"]
		parts.append("font-weight:bold" if self.bold else "font-weight:normal")
		if self.italic:
			parts.append("font-style:italic")
		deco = [d for d, on in (("underline", self.underline), ("line-through", self.strike)) if on]
		if deco:
			parts.append("text-decoration:" + " ".join(deco))
		return ";".join(parts)


# Format record bits (bit -> attribute).  Each record is {mask, v1, v2, ...}
# with one value per set bit, in ascending bit order.
FORMAT_BITS = {
	0: "font",
	1: "border_left",
	2: "border_top",
	3: "border_right",
	4: "border_bottom",
	6: "height",
	7: "width",
	8: "h_align",
	9: "v_align",
	10: "text_color",
	11: "back_color",
	14: "placement",
	15: "fill",
	20: "joined",
	24: "number_format",
}

H_ALIGN = {0: "left", 2: "right", 4: "justify", 6: "center"}
V_ALIGN = {0: "top", 8: "bottom", 24: "middle"}
PLACEMENT = {0: "auto", 1: "cut", 2: "block", 3: "wrap"}
FILL = {0: "text", 1: "parameter", 2: "template"}


@dataclass
class Format:
	raw: dict = field(default_factory=dict)  # bit -> int value (all bits)

	def get(self, name):
		for bit, attr in FORMAT_BITS.items():
			if attr == name:
				return self.raw.get(bit)
		return None

	def merged(self, other: "Format | None") -> "Format":
		if other is None:
			return self
		raw = dict(self.raw)
		raw.update(other.raw)
		return Format(raw)

	@property
	def fill(self) -> str:
		return FILL.get(self.get("fill") or 0, "text")

	@property
	def placement(self) -> str:
		return PLACEMENT.get(self.get("placement") or 0, "auto")


@dataclass
class Cell:
	row: int
	col: int
	format_index: int
	text: dict = field(default_factory=dict)  # lang -> text ('' lang = untranslated)
	details: str | None = None  # "Расшифровка" parameter

	def get_text(self, lang: str = "uk", default_lang: str = "ru") -> str:
		if not self.text:
			return ""
		for key in (lang, "", default_lang):
			if key in self.text:
				return self.text[key]
		return next(iter(self.text.values()))


@dataclass
class Row:
	index: int
	format_index: int
	cells: dict = field(default_factory=dict)  # col -> Cell


@dataclass
class ColumnSet:
	id: str  # uuid; all-zero uuid = default set
	count: int
	formats: dict = field(default_factory=dict)  # col (-1 = default) -> format index
	widths: list = field(default_factory=list)  # stored units per column


@dataclass
class Area:
	name: str
	kind: int  # 1 = rows area
	top: int
	bottom: int
	left: int  # -1 = whole width
	right: int
	column_set: str


@dataclass
class Page:
	paper: int = 9  # DMPAPER_A4
	orientation: str = "portrait"
	scale: int = 100
	fit_to_width: bool = False
	margins_mm: tuple = (10.0, 10.0, 10.0, 10.0)  # left, top, right, bottom
	header_mm: float = 10.0
	footer_mm: float = 10.0
	printer: str = ""
	raw: dict = field(default_factory=dict)


ZERO_UUID = "00000000-0000-0000-0000-000000000000"


@dataclass
class Template:
	languages: list
	default_lang: str
	lines: list
	rows: dict  # index -> Row
	row_count: int
	column_sets: dict  # uuid -> ColumnSet
	row_column_set: dict  # row -> uuid (rows not listed use the default set)
	merges: list  # (left, top, right, bottom) in the row's column set
	areas: dict  # name -> Area
	formats: list  # 1-based: formats[i - 1]
	fonts: list
	number_formats: list  # index -> dict lang -> format string
	colors: list
	page: Page

	# -- lookups -----------------------------------------------------------
	def format(self, index: int) -> Format | None:
		if index and 0 < index <= len(self.formats):
			return self.formats[index - 1]
		return None

	def column_set_for_row(self, row: int) -> ColumnSet:
		return self.column_sets[self.row_column_set.get(row, ZERO_UUID)]

	def cell(self, row: int, col: int) -> Cell | None:
		r = self.rows.get(row)
		return r.cells.get(col) if r else None

	def effective_format(self, row: int, col: int) -> Format:
		"""Cell format, falling back to the row and then the column format."""
		r = self.rows.get(row)
		cell = r.cells.get(col) if r else None
		if cell is not None and cell.format_index:
			fmt = self.format(cell.format_index)
			if fmt is not None:
				return fmt
		if r is not None and r.format_index:
			fmt = self.format(r.format_index)
			if fmt is not None:
				return fmt
		cs = self.column_set_for_row(row)
		idx = cs.formats.get(col, cs.formats.get(-1))
		return self.format(idx) or Format()

	def row_height(self, row: int) -> float | None:
		"""Row height in stored units, None = automatic."""
		r = self.rows.get(row)
		if r is None or not r.format_index:
			return None
		fmt = self.format(r.format_index)
		h = fmt.get("height") if fmt else None
		return h or None

	def parameters(self, area: str | None = None) -> list:
		"""Parameter names used by an area (or the whole template), in order."""
		rows = range(self.row_count)
		if area is not None:
			a = self.areas[area]
			rows = range(a.top, a.bottom + 1)
		out = []
		for ri in rows:
			r = self.rows.get(ri)
			if not r:
				continue
			for ci in sorted(r.cells):
				cell = r.cells[ci]
				fill = self.effective_format(ri, ci).fill
				names = []
				if fill == "parameter" and cell.text:
					names = [cell.get_text("", self.default_lang)]
				elif fill == "template":
					names = _TEMPLATE_RE.findall(cell.get_text("uk", self.default_lang))
				for n in names:
					if n and n not in out:
						out.append(n)
		return out


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def _parse_format(rec: list) -> Format:
	mask = int(rec[0])
	values = rec[1:]
	raw = {}
	k = 0
	for bit in range(32):
		if mask >> bit & 1:
			v = values[k] if k < len(values) else None
			k += 1
			try:
				raw[bit] = int(v)
			except (TypeError, ValueError):
				raw[bit] = v
	return Format(raw)


def _parse_font(rec: list) -> Font:
	# {7, kind, mask, height, width, escapement, orientation, weight, italic,
	#  underline, strikeout, charset, out_precision, clip_precision, quality,
	#  pitch_and_family, "FaceName", ?, scale}  (kind 0 = explicit LOGFONT)
	# {7, 2, 0, {style}, 0, scale}               (kind 2 = style font)
	# The older record version {6, 0, ...} has no "?" before the scale (18 fields instead of 19).
	if len(rec) >= 18 and rec[1] == "0" and rec[0] in ("6", "7"):
		return Font(
			name=str(rec[16]) or DEFAULT_FONT[0],
			size=int(rec[3]) / 10.0 or DEFAULT_FONT[1],
			bold=int(rec[7]) >= 600,
			italic=rec[8] != "0",
			underline=rec[9] != "0",
			strike=rec[10] != "0",
			scale=int(rec[-1]),
			raw=rec,
		)
	return Font(raw=rec)


def _parse_text(node: list) -> dict:
	# {1, count, {lang, text}, ...}
	out = {}
	for item in node[2:]:
		if isinstance(item, list) and len(item) >= 2:
			out[str(item[0])] = str(item[1])
	return out


def _parse_cell(row: int, col: int, node: list) -> Cell:
	flags = int(node[0])
	cell = Cell(row=row, col=col, format_index=int(node[1]))
	k = 2
	if flags & 8:  # details ("Расшифровка") parameter name
		cell.details = str(node[k])
		k += 1
	if flags & 16:  # text / parameter name / template
		cell.text = _parse_text(node[k])
		k += 1
	return cell


def _parse_column_set(node: list) -> ColumnSet:
	count = int(node[0])
	pairs = node[4:4 + 2 * int(node[3])]
	formats = {int(a): int(b) for a, b in zip(pairs[::2], pairs[1::2])}
	return ColumnSet(id=str(node[2]), count=count, formats=formats)


def parse(source) -> Template:
	"""Parse a template from a path, bytes or a binary file object.

	Binary MOXCEL (``*.mxl``) and the Configurator's XML dump (``Template.xml``, ``<document xmlns=".../spreadsheet">``)
	give the same model; the format is detected by the first byte.
	"""
	if isinstance(source, (bytes, bytearray)):
		data = bytes(source)
	elif hasattr(source, "read"):
		data = source.read()
	else:
		with open(os.fspath(source), "rb") as fh:
			data = fh.read()
	if data.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<"):
		return _parse_xml(data)
	root = _load_root(data)

	# [3] languages: {default, default, ?, count, (code, name, name)*, ?}
	lang_node = root[3]
	default_lang = str(lang_node[0])
	nlang = int(lang_node[3])
	languages = [str(lang_node[4 + 3 * i]) for i in range(nlang)]

	# [5] line styles: {count, (1, {4,0,{0},type,width,0,uuid,0}, 0)*}
	lines = [Line(int(x[3]), int(x[4])) for x in root[5] if isinstance(x, list)]

	# rows: after the six {0,1} entries come "1, 2, <row entries>" then rows
	i = 6
	while not (isinstance(root[i], str) and root[i] == "1" and root[i + 1] == "2" and not isinstance(root[i + 2], list)):
		i += 1
	nrows = int(root[i + 2])
	i += 3
	rows = {}
	for _ in range(nrows):
		ri, rf, nc = int(root[i]), int(root[i + 1]), int(root[i + 2])
		i += 3
		row = Row(ri, rf)
		for _ in range(nc):
			ci = int(root[i])
			row.cells[ci] = _parse_cell(ri, ci, root[i + 1])
			i += 2
		rows[ri] = row

	# default column set, sheet height, extra column sets, row -> set map
	default_set = _parse_column_set(root[i])
	i += 1
	row_count = int(root[i])
	nsets = int(root[i + 1])
	i += 2
	sets = [default_set]
	for _ in range(nsets):
		sets.append(_parse_column_set(root[i]))
		i += 1
	nmap = int(root[i])
	i += 1
	row_column_set = {}
	for _ in range(nmap):
		row_column_set[int(root[i])] = sets[1 + int(root[i + 1])].id
		i += 2
	# skip scalars up to the merge list
	while not isinstance(root[i], list):
		i += 1
	merges = []
	for m in root[i][1:]:
		# {left, top, right, bottom, kind}; kind 0 = merged cells.  Other
		# kinds duplicate/overlap real merges and are not drawn by 1C.
		if len(m) >= 5 and m[4] == "0":
			merges.append((int(m[0]), int(m[1]), int(m[2]), int(m[3])))
	i += 1
	# two grouping lists (row groups, column groups) then the named areas
	while not (isinstance(root[i], list) and len(root[i]) > 1 and isinstance(root[i][1], _Str)):
		i += 1
		if i >= len(root):
			raise ValueError("named areas not found")
	areas = {}
	names = root[i]
	for k in range(1, 1 + 2 * int(names[0]), 2):
		name = str(names[k])
		d = names[k + 1][1]
		areas[name] = Area(name, int(d[0]), int(d[2]), int(d[4]), int(d[1]), int(d[3]), str(d[5]))
	i += 1
	# "" (?), print settings
	page = Page()
	while i < len(root) and not isinstance(root[i], list):
		i += 1
	ps = root[i]
	if ps and isinstance(ps[0], list):
		node = ps[0]
		cnt = int(node[1])
		raw = {}
		for k in range(cnt):
			key = int(node[2 + 2 * k])
			val = node[3 + 2 * k]
			raw[key] = str(val[1]) if val[0] == "S" else int(val[1])
		page = _page_from_settings(raw)
	i += 1
	# {0,-1,-1,-1,-1,uuid} (print area), scalars, <format count>, formats
	i += 1
	while not isinstance(root[i + 1], list):
		i += 1
	nfmt = int(root[i])
	formats = [_parse_format(x) for x in root[i + 1:i + 1 + nfmt]]
	i += 1 + nfmt
	nfont = int(root[i])
	fonts = [_parse_font(x) for x in root[i + 1:i + 1 + nfont]]
	i += 1 + nfont
	nnum = int(root[i])
	number_formats = [_parse_text(x) for x in root[i + 1:i + 1 + nnum]]
	i += 1 + nnum
	# value types list, pictures/uuids list, colors
	colors = []
	ntypes = int(root[i])
	i += 1 + ntypes
	nuuid = int(root[i])
	i += 1 + nuuid
	ncol = int(root[i])
	for x in root[i + 1:i + 1 + ncol]:
		colors.append(_parse_color(x))

	tpl = Template(
		languages=languages,
		default_lang=default_lang,
		lines=lines,
		rows=rows,
		row_count=row_count,
		column_sets={s.id: s for s in sets},
		row_column_set=row_column_set,
		merges=merges,
		areas=areas,
		formats=formats,
		fonts=fonts,
		number_formats=number_formats,
		colors=colors,
		page=page,
	)
	# [4] the sheet's default format: its width is the width of the columns without their own
	sheet = _parse_format(root[4]) if isinstance(root[4], list) and root[4] else None
	return _finish(tpl, sets, sheet)


def _finish(tpl: Template, sets: list, sheet: Format | None) -> Template:
	"""Column widths of every set (the sheet's default format gives the width of columns without their own)."""
	default_width = (sheet.get("width") if sheet else None) or DEFAULT_COLUMN_WIDTH
	for s in sets:
		s.widths = []
		for c in range(s.count):
			idx = s.formats.get(c, s.formats.get(-1))
			fmt = tpl.format(idx)
			w = fmt.get("width") if fmt else None
			s.widths.append(w if w else default_width)
		_trim_columns(tpl, s)
	return tpl


TRIM_FROM_MM = 190.0  # printable width of A4 with 1C default margins


def _trim_columns(tpl: Template, cs: ColumnSet):
	"""Drop the empty columns to the right of the last used one when the set is wider than the page.

	1C prints only the used cells; with the empty tail (105 columns, 1.7 m in П-1 of 1995) the form would be scaled
	down to an unreadable size."""
	if width_mm(sum(cs.widths)) <= TRIM_FROM_MM:
		return
	last = -1
	borders = ("border_left", "border_top", "border_right", "border_bottom")
	rows = {ri for ri in range(tpl.row_count) if tpl.column_set_for_row(ri).id == cs.id}
	for ri in rows & set(tpl.rows):
		for ci, cell in tpl.rows[ri].cells.items():
			fmt = tpl.effective_format(ri, ci)
			if cell.text or fmt.get("joined") == 1 or any(fmt.get(b) is not None for b in borders):
				last = max(last, ci)
	for left, top, right, _bottom in tpl.merges:
		if top in rows and left <= last:
			last = max(last, right)
	if 0 <= last < cs.count - 1:
		cs.count = last + 1
		del cs.widths[last + 1 :]


# ---------------------------------------------------------------------------
# XML (Configurator dump, Template.xml)
# ---------------------------------------------------------------------------

_XML_LINE = {"None": 0, "Solid": 1, "Dotted": 2, "Dashed": 3, "ThinDashed": 4, "DashDotted": 5, "Double": 6}
_XML_H_ALIGN = {"Left": 0, "Right": 2, "Justify": 4, "Center": 6}  # Auto = no value
_XML_V_ALIGN = {"Top": 0, "Bottom": 8, "Center": 24}
_XML_PLACEMENT = {"Auto": 0, "Cut": 1, "Block": 2, "Wrap": 3}
_XML_FILL = {"Text": 0, "Parameter": 1, "Template": 2}
# integer format children -> format bit (see FORMAT_BITS); the borders hold an index into the line list
_XML_FORMAT_INT = {"font": 0, "leftBorder": 1, "topBorder": 2, "rightBorder": 3, "bottomBorder": 4, "height": 6, "width": 7}  # name -> bit
_XML_AREA_KIND = {"Rows": 1, "Columns": 2, "Rectangle": 3}


def _local(e) -> str:
	return e.tag.rsplit("}", 1)[-1]


def _kids(e, name: str) -> list:
	return [k for k in e if _local(k) == name]


def _kid(e, name: str):
	for k in e:
		if _local(k) == name:
			return k
	return None


def _kid_text(e, name: str, default: str | None = None) -> str | None:
	k = _kid(e, name)
	return (k.text or "").strip() if k is not None else default


def _xml_text(node) -> dict:
	# <tl><v8:item><v8:lang>ru</v8:lang><v8:content>text</v8:content></v8:item>...</tl>
	out = {}
	for item in node:
		if _local(item) == "item":
			content = _kid(item, "content")  # not stripped: spaces in the text are significant
			out[_kid_text(item, "lang", "")] = (content.text or "") if content is not None else ""
	return out


def _xml_color(text: str):
	text = (text or "").strip()
	if re.fullmatch(r"#[0-9A-Fa-f]{6}", text):
		return text.lower()
	return None  # style:* colors: auto (as for binary style colors)


def _parse_xml(data: bytes) -> Template:
	import xml.etree.ElementTree as ET

	doc = ET.fromstring(data)
	if _local(doc) != "document":
		raise ValueError("not a 1C spreadsheet XML document")

	ls = _kid(doc, "languageSettings")
	languages, default_lang = [], "ru"
	if ls is not None:
		default_lang = _kid_text(ls, "defaultLanguage", "ru") or "ru"
		languages = [_kid_text(li, "id", "") for li in _kids(ls, "languageInfo")]

	lines = []
	for ln in _kids(doc, "line"):
		style = _kid(ln, "style")
		lines.append(Line(_XML_LINE.get((style.text or "").strip() if style is not None else "Solid", 1), int(ln.get("width", "1"))))

	fonts = []
	for fn in _kids(doc, "font"):
		if fn.get("kind") == "Absolute":
			fonts.append(Font(
				name=fn.get("faceName") or DEFAULT_FONT[0],
				size=float(fn.get("height") or 0) or DEFAULT_FONT[1],
				bold=fn.get("bold") == "true",
				italic=fn.get("italic") == "true",
				underline=fn.get("underline") == "true",
				strike=fn.get("strikeout") == "true",
				scale=int(fn.get("scale", "100")),
			))
		else:  # a style font (style:TextFont ...): the default font, with the explicit flags if any
			fonts.append(Font(
				bold=fn.get("bold") == "true", italic=fn.get("italic") == "true",
				underline=fn.get("underline") == "true", strike=fn.get("strikeout") == "true",
			))

	colors: list = []
	number_formats: list = [{}]  # index 0 = no format, as in the binary template

	def color_index(text: str) -> int:
		c = _xml_color(text)
		if c not in colors or c is None:
			colors.append(c)
			return len(colors) - 1
		return colors.index(c)

	formats = []
	for fm in _kids(doc, "format"):
		raw = {}
		for ch in fm:
			name, val = _local(ch), (ch.text or "").strip()
			if name in _XML_FORMAT_INT:
				raw[_XML_FORMAT_INT[name]] = int(val)
			elif name == "border":  # one line for all four sides
				for bit in (1, 2, 3, 4):
					raw.setdefault(bit, int(val))
			elif name == "horizontalAlignment" and val in _XML_H_ALIGN:
				raw[8] = _XML_H_ALIGN[val]
			elif name == "verticalAlignment" and val in _XML_V_ALIGN:
				raw[9] = _XML_V_ALIGN[val]
			elif name == "textColor":
				raw[10] = color_index(val)
			elif name == "backColor":
				raw[11] = color_index(val)
			elif name == "textPlacement" and val in _XML_PLACEMENT:
				raw[14] = _XML_PLACEMENT[val]
			elif name == "fillType" and val in _XML_FILL:
				raw[15] = _XML_FILL[val]
			elif name == "bySelectedColumns":
				raw[20] = 1 if val == "true" else 0
			elif name == "format":  # the number format ("Формат"), per language
				nf = _xml_text(ch)
				if nf:
					if nf not in number_formats:
						number_formats.append(nf)
					raw[24] = number_formats.index(nf)
		formats.append(Format(dict(sorted(raw.items()))))

	# column sets: <columns> without <id> is the default one
	sets, by_id = [], {}
	for col in _kids(doc, "columns"):
		cid = _kid_text(col, "id", ZERO_UUID) or ZERO_UUID
		cformats = {}
		default_fi = _kid_text(col, "formatIndex")
		if default_fi:
			cformats[-1] = int(default_fi)
		for item in _kids(col, "columnsItem"):
			c = _kid(item, "column")
			fi = _kid_text(c, "formatIndex") if c is not None else None
			if fi:
				cformats[int(_kid_text(item, "index"))] = int(fi)
		cs = ColumnSet(id=cid, count=int(_kid_text(col, "size", "0")), formats=cformats)
		sets.append(cs)
		by_id[cid] = cs
	if ZERO_UUID not in by_id:
		raise ValueError("default column set not found")
	sets.sort(key=lambda s: s.id != ZERO_UUID)

	rows, row_column_set = {}, {}
	for ri_node in _kids(doc, "rowsItem"):
		first = int(_kid_text(ri_node, "index"))
		last = int(_kid_text(ri_node, "indexTo", str(first)))
		rnode = _kid(ri_node, "row")
		fmt_index = int(_kid_text(rnode, "formatIndex", "0") or 0)
		set_id = _kid_text(rnode, "columnsID")
		for ri in range(first, last + 1):
			row = Row(ri, fmt_index)
			ci = -1
			for cnode in _kids(rnode, "c"):
				idx = _kid_text(cnode, "i")
				ci = int(idx) if idx else ci + 1
				row.cells[ci] = _parse_xml_cell(ri, ci, _kid(cnode, "c"), formats)
			rows[ri] = row
			if set_id:
				row_column_set[ri] = set_id

	merges = []
	for m in _kids(doc, "merge"):
		r, c = int(_kid_text(m, "r")), int(_kid_text(m, "c"))
		if r < 0 or c < 0:
			continue
		merges.append((c, r, c + int(_kid_text(m, "w", "0")), r + int(_kid_text(m, "h", "0"))))

	areas = {}
	for ni in _kids(doc, "namedItem"):
		area = _kid(ni, "area")
		kind = _XML_AREA_KIND.get(_kid_text(area, "type", "")) if area is not None else None
		if kind is None:  # drawings etc. have no cell area
			continue
		name = _kid_text(ni, "name")
		top, bottom = int(_kid_text(area, "beginRow")), int(_kid_text(area, "endRow"))
		if top > bottom:  # the dump of some areas (П-4: 42..0) has the bounds reversed
			top, bottom = bottom, top
		areas[name] = Area(
			name, kind, top, bottom,
			int(_kid_text(area, "beginColumn")), int(_kid_text(area, "endColumn")),
			_kid_text(area, "columnsID", ZERO_UUID) or ZERO_UUID,
		)

	page = Page()
	ps = _kid(doc, "printSettings")
	if ps is not None:
		def num(name):
			v = _kid_text(ps, name)
			try:
				return int(v) if v not in (None, "") else None
			except ValueError:
				return None
		raw = {}
		for key, name in ((0, "paper"), (2, "scale"), (6, "topMargin"), (7, "leftMargin"), (8, "bottomMargin"), (9, "rightMargin"),
				(10, "headerSize"), (11, "footerSize")):
			if num(name) is not None:
				raw[key] = num(name)
		raw[1] = 2 if _kid_text(ps, "pageOrientation") == "Landscape" else 1
		raw[12] = 1 if _kid_text(ps, "fitToPage") == "true" else 0
		raw[14] = _kid_text(ps, "printerName", "") or ""
		page = _page_from_settings(raw)

	tpl = Template(
		languages=languages,
		default_lang=default_lang,
		lines=lines,
		rows=rows,
		row_count=int(_kid_text(doc, "height", "0") or 0),
		column_sets={s.id: s for s in sets},
		row_column_set=row_column_set,
		merges=merges,
		areas=areas,
		formats=formats,
		fonts=fonts,
		number_formats=number_formats,
		colors=colors,
		page=page,
	)
	dfi = int(_kid_text(doc, "defaultFormatIndex", "0") or 0)
	return _finish(tpl, sets, tpl.format(dfi))


def _parse_xml_cell(row: int, col: int, node, formats: list) -> Cell:
	cell = Cell(row=row, col=col, format_index=0)
	if node is None:
		return cell
	f = _kid_text(node, "f")
	cell.format_index = int(f) if f else 0
	fmt = formats[cell.format_index - 1] if 0 < cell.format_index <= len(formats) else Format()
	param, tl = _kid_text(node, "parameter"), _kid(node, "tl")
	if param and (fmt.fill == "parameter" or tl is None):
		cell.text = {"": param}
	elif tl is not None:
		cell.text = _xml_text(tl)
	cell.details = _kid_text(node, "detailParameter")
	return cell


def _parse_color(node: list):
	# {3, kind, {value}}: kind 0 = RGB as 0xBBGGRR, kind 3 = style/system color (negative id)
	kind = int(node[1])
	value = int(node[2][0])
	if kind == 0:
		r, g, b = value & 0xFF, value >> 8 & 0xFF, value >> 16 & 0xFF
		return f"#{r:02x}{g:02x}{b:02x}"
	return None  # style colors: auto (black text / no background)


def _page_from_settings(raw: dict) -> Page:
	mm = lambda k, d: raw.get(k, d * 100) / 100.0  # noqa: E731 (1/100 mm)
	return Page(
		paper=raw.get(0, 9),
		orientation="landscape" if raw.get(1) == 2 else "portrait",
		scale=raw.get(2, 100) or 100,
		fit_to_width=bool(raw.get(12, 0)),  # key 3 is "collate" (Разобрать по копиям), 12 is fitToPage
		# keys 6..9 are top, left, bottom, right (the order of printSettings in the XML); margins_mm is left, top, right, bottom
		margins_mm=(mm(7, 10), mm(6, 10), mm(9, 10), mm(8, 10)),
		header_mm=mm(10, 10),
		footer_mm=mm(11, 10),
		printer=str(raw.get(14, "")),
		raw=raw,
	)


# ---------------------------------------------------------------------------
# Value formatting (1C "Формат" strings)
# ---------------------------------------------------------------------------

_TEMPLATE_RE = re.compile(r"\[([^\[\]]+)\]")


def _parse_format_string(fmt: str) -> dict:
	out = {}
	for part in (fmt or "").split(";"):
		if "=" not in part:
			continue
		k, v = part.split("=", 1)
		v = v.strip()
		if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
			v = v[1:-1]
		out[k.strip().upper()] = v
	return out


_MONTHS_GEN = {
	"uk": ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня", "вересня", "жовтня", "листопада", "грудня"],
	"ru": ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"],
}


def _format_date(value, pattern: str, lang: str) -> str:
	if not isinstance(value, _dt.datetime):
		value = _dt.datetime(value.year, value.month, value.day)
	tokens = re.findall(r"'[^']*'|d{1,4}|M{1,4}|y{1,4}|H{1,2}|h{1,2}|m{1,2}|s{1,2}|.", pattern)
	out = []
	for t in tokens:
		if t.startswith("'"):
			out.append(t[1:-1])
		elif t == "dd":
			out.append(f"{value.day:02d}")
		elif t == "d":
			out.append(str(value.day))
		elif t == "MMMM":
			out.append(_MONTHS_GEN.get(lang, _MONTHS_GEN["uk"])[value.month - 1])
		elif t == "MM":
			out.append(f"{value.month:02d}")
		elif t == "M":
			out.append(str(value.month))
		elif t == "yyyy":
			out.append(f"{value.year:04d}")
		elif t == "yy":
			out.append(f"{value.year % 100:02d}")
		elif t == "HH":
			out.append(f"{value.hour:02d}")
		elif t == "H":
			out.append(str(value.hour))
		elif t == "mm":
			out.append(f"{value.minute:02d}")
		elif t == "ss":
			out.append(f"{value.second:02d}")
		else:
			out.append(t)
	return "".join(out)


def format_value(value, fmt: str = "", lang: str = "uk") -> str:
	"""Present a value like 1C's Формат() (subset: ЧЦ ЧДЦ ЧРД ЧРГ ЧГ ЧН ЧВН ДФ ДЛФ БЛ БИ).

	Numbers: group separator U+00A0, decimal comma -> ``1 234,56``; without
	ЧДЦ the decimals are printed as needed (``2,5``, ``10``); ``ЧГ=0`` (or
	empty ``ЧГ=``) disables grouping.  Zero with ЧН prints the ЧН text.
	"""
	opts = _parse_format_string(fmt)
	if value is None:
		return ""
	if isinstance(value, bool):
		if "БИ" in opts or "БЛ" in opts:
			return opts.get("БИ" if value else "БЛ", "")
		return {"uk": "Так", "ru": "Да"}.get(lang, "Так") if value else {"uk": "Ні", "ru": "Нет"}.get(lang, "Ні")
	if isinstance(value, (_dt.date, _dt.datetime)):
		if "ДФ" in opts:
			return _format_date(value, opts["ДФ"], lang)
		dlf = opts.get("ДЛФ", "")
		if dlf.upper().startswith("D") or not isinstance(value, _dt.datetime):
			return _format_date(value, "dd.MM.yyyy", lang)
		return _format_date(value, "dd.MM.yyyy H:mm:ss", lang)
	if isinstance(value, (int, float, decimal.Decimal)):
		return _format_number(decimal.Decimal(str(value)), opts)
	return str(value)


def _format_number(d: decimal.Decimal, opts: dict) -> str:
	if d == 0 and "ЧН" in opts:
		return opts["ЧН"]
	frac = opts.get("ЧДЦ")
	if frac not in (None, ""):
		q = decimal.Decimal(1).scaleb(-int(frac))
		d = d.quantize(q, rounding=decimal.ROUND_HALF_UP)
		digits = int(frac)
	else:
		d = d.normalize() if d != d.to_integral_value() else d.quantize(decimal.Decimal(1))
		digits = max(0, -d.as_tuple().exponent)
	neg = d < 0
	s = f"{abs(d):.{digits}f}"
	ip, _, fp = s.partition(".")
	group = opts.get("ЧГ")
	sep = opts.get("ЧРГ", NBSP) or NBSP
	if group is None or group not in ("", "0"):
		parts = []
		while len(ip) > 3:
			parts.insert(0, ip[-3:])
			ip = ip[:-3]
		parts.insert(0, ip)
		ip = sep.join(parts)
	dec = opts.get("ЧРД", ",") or ","
	out = ip + (dec + fp if fp else "")
	if neg:
		out = "-" + out
	return out


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def _num(x: float) -> str:
	s = f"{x:.3f}".rstrip("0").rstrip(".")
	return s or "0"


def _cell_value(tpl: Template, cell: Cell, fmt: Format, params: dict, lang: str):
	"""Return (text, is_number)."""
	fill = fmt.fill
	numfmt = ""
	nf = fmt.get("number_format")
	if nf and nf < len(tpl.number_formats):
		numfmt = Cell(0, 0, 0, tpl.number_formats[nf]).get_text(lang, tpl.default_lang)
	if fill == "parameter":
		name = cell.get_text("", tpl.default_lang)
		value = params.get(name)
		is_num = isinstance(value, (int, float, decimal.Decimal)) and not isinstance(value, bool)
		return format_value(value, numfmt, lang), is_num
	text = cell.get_text(lang, tpl.default_lang)
	if fill == "template":
		def sub(m):
			name = m.group(1)
			if name in params:
				return format_value(params[name], "", lang)
			return ""
		return _TEMPLATE_RE.sub(sub, text), False
	return text, False


def _escape(text: str) -> str:
	text = text.replace("\r\n", "\n").replace("\r", "\n")
	return _html.escape(text, quote=False).replace("\n", "<br>")


def _h_align(fmt: Format, is_num: bool) -> str:
	h = fmt.get("h_align")
	if h is None:  # Авто: numbers right, text left
		return "right" if is_num else "left"
	return H_ALIGN.get(h, "left")


def _cell_style(tpl: Template, fmt: Format, borders: dict, is_num: bool) -> str:
	parts = []
	fi = fmt.get("font")
	font = tpl.fonts[fi] if fi is not None and 0 <= fi < len(tpl.fonts) else Font()
	parts.append(font.css())
	align = _h_align(fmt, is_num)
	if align != "left":
		parts.append(f"text-align:{align}")
	v = fmt.get("v_align")
	parts.append("vertical-align:" + V_ALIGN.get(v, "top") if v is not None else "vertical-align:top")
	placement = fmt.placement
	if placement == "wrap":
		parts.append("white-space:pre-wrap;overflow-wrap:break-word")
	elif placement in ("cut", "block"):
		parts.append("white-space:pre;overflow:hidden")
	else:
		parts.append("white-space:pre")
	for side in ("left", "top", "right", "bottom"):
		li = borders.get(side)
		if li is not None and 0 <= li < len(tpl.lines):
			css = tpl.lines[li].css()
			if css != "none":
				parts.append(f"border-{side}:{css}")
	bc = fmt.get("back_color")
	if bc is not None and 0 <= bc < len(tpl.colors) and tpl.colors[bc]:
		parts.append(f"background:{tpl.colors[bc]}")
	tc = fmt.get("text_color")
	if tc is not None and 0 <= tc < len(tpl.colors) and tpl.colors[tc]:
		parts.append(f"color:{tpl.colors[tc]}")
	return ";".join(parts)


def _has_text(tpl: Template, ri: int, ci: int, ncols: int, params: dict, lang: str) -> bool:
	cell = tpl.cell(ri, ci) if ci < ncols else None
	if cell is None or not cell.text:
		return False
	return bool(_cell_value(tpl, cell, tpl.effective_format(ri, ci), params, lang)[0].strip())


def _fit_first_cell(css: str, text: str, width: float) -> str:
	"""A centred text of the first column that is longer than its cell (a full name of the organization) loses its first
	letters behind the edge of the form: its font gets smaller, but not less than 6 pt."""
	size = float(re.search(r"font-size:([\d.]+)pt", css).group(1))
	need = sum(0.72 if ch.isupper() else 0.54 for ch in text) * size * 25.4 / 72
	if need <= width:
		return css
	return re.sub(r"font-size:[\d.]+pt", f"font-size:{_num(max(6.0, size * width / need))}pt", css, count=1)


def _blank_row_height(tpl: Template, ri: int, c0: int, ncols: int, params: dict, lang: str) -> int:
	"""Height of a row of empty boxes without a height of its own: one line of its font, as in 1C (an HTML row without a
	text has no height, the borders of such rows made a black strip); 0 for the other rows."""
	size, boxes = 0.0, False
	for ci in range(c0, ncols):
		if _has_text(tpl, ri, ci, ncols, params, lang):
			return 0
		fmt = tpl.effective_format(ri, ci)
		boxes = boxes or fmt.get("border_bottom") is not None
		fi = fmt.get("font")
		size = max(size, (tpl.fonts[fi] if fi is not None and 0 <= fi < len(tpl.fonts) else Font()).size)
	return round(size * 1.25 * ROW_UNITS_PER_PT) if boxes else 0


def _render_cells(tpl: Template, top: int, bottom: int, params: dict, lang: str, c0: int = 0, c1: int | None = None) -> list:
	"""Render the columns [c0, c1] of template rows [top, bottom]: a list of (row style attribute, [td strings])."""
	cs = tpl.column_set_for_row(top)
	ncols = cs.count if c1 is None else c1 + 1
	# merges clipped to the area
	spans = {}
	covered = set()
	for (l, t, r, b) in tpl.merges:
		if b < top or t > bottom or tpl.column_set_for_row(t).id != cs.id:
			continue
		t2, b2 = max(t, top), min(b, bottom)
		l2, r2 = max(l, c0), min(r, ncols - 1)
		if r2 < l2:
			continue
		if (t2, l2) in covered or (t2, l2) in spans:
			continue
		spans[(t2, l2)] = (r2 - l2 + 1, b2 - t2 + 1, (l, t, r, b))
		for rr in range(t2, b2 + 1):
			for cc in range(l2, r2 + 1):
				if (rr, cc) != (t2, l2):
					covered.add((rr, cc))
	# format bit 20 = 1 marks a horizontal run of cells joined into one (a cell with the text and the empty cells to
	# its right, e.g. the payer of a payment order, the title of КО-2): the text spans the whole run, as in 1C
	for ri in range(top, bottom + 1):
		ci = c0
		while ci < ncols:
			if (ri, ci) in covered or (ri, ci) in spans or tpl.effective_format(ri, ci).get("joined") != 1:
				ci += 1
				continue
			end = ci
			while (end + 1 < ncols and (ri, end + 1) not in covered and (ri, end + 1) not in spans
					and tpl.effective_format(ri, end + 1).get("joined") == 1
					and not getattr(tpl.cell(ri, end + 1), "text", None)):
				end += 1
			if end > ci:
				spans[(ri, ci)] = (end - ci + 1, 1, None)
				for cc in range(ci + 1, end + 1):
					covered.add((ri, cc))
			ci = end + 1
	out = []
	for ri in range(top, bottom + 1):
		h = tpl.row_height(ri) or _blank_row_height(tpl, ri, c0, ncols, params, lang)
		style = f' style="height:{_num(height_pt(h))}pt"' if h else ""
		tds = []
		for ci in range(c0, ncols):
			if (ri, ci) in covered:
				continue
			colspan, rowspan, full = spans.get((ri, ci), (1, 1, None))
			fmt = tpl.effective_format(ri, ci)
			borders = {s: fmt.get("border_" + s) for s in ("left", "top", "right", "bottom")}
			if full:
				l, t, r, b = full
				# outer edges of a merged block may be stored on the edge cells
				if borders["right"] is None:
					borders["right"] = tpl.effective_format(t, min(r, ncols - 1)).get("border_right")
				if borders["bottom"] is None:
					borders["bottom"] = tpl.effective_format(b, l).get("border_bottom")
			cell = tpl.cell(ri, ci)
			text, is_num = ("", False)
			if cell is not None and cell.text:
				text, is_num = _cell_value(tpl, cell, fmt, params, lang)
			attrs = ""
			if colspan > 1:
				attrs += f' colspan="{colspan}"'
			if rowspan > 1:
				attrs += f' rowspan="{rowspan}"'
			inner = _escape(text)
			align = _h_align(fmt, is_num)
			if text and fmt.placement == "auto" and align in ("right", "center"):
				# 1C lets unwrapped right/centre aligned text spill to the left
				# (or both sides); a flex box overflows the same way.
				inner = f'<div class="mxl-{align[0]}"><span>{inner}</span></div>'
			css = _cell_style(tpl, fmt, borders, is_num)
			if text and ci == c0 and fmt.placement == "auto" and align == "center" and "\n" not in text:
				css = _fit_first_cell(css, text, width_mm(sum(cs.widths[ci : ci + colspan])))
			if text and fmt.placement == "auto" and align == "left" and _has_text(tpl, ri, ci + colspan, ncols, params, lang):
				css += ";overflow:hidden"  # 1C cuts a text at the next cell that is not empty
			tds.append(f'<td{attrs} style="{css}">{inner}</td>')
		out.append((style, tds))
	return out


def _render_rows(tpl: Template, top: int, bottom: int, params: dict, lang: str) -> list:
	"""Render template rows [top, bottom] as <tr> strings (one column set)."""
	return [f"<tr{style}>{''.join(tds)}</tr>" for style, tds in _render_cells(tpl, top, bottom, params, lang)]


def _table(tpl: Template, cs: ColumnSet, rows_html: list) -> str:
	total = sum(cs.widths)
	cols = "".join(f'<col style="width:{_num(width_mm(w))}mm">' for w in cs.widths)
	return (
		f'<table class="mxl" style="width:{_num(width_mm(total))}mm">'
		f"<colgroup>{cols}</colgroup><tbody>{''.join(rows_html)}</tbody></table>"
	)


def _row_runs(tpl: Template, top: int, bottom: int):
	"""Split rows [top, bottom] into runs that share one column set."""
	start = top
	for ri in range(top + 1, bottom + 2):
		if ri > bottom or tpl.column_set_for_row(ri).id != tpl.column_set_for_row(start).id:
			yield tpl.column_set_for_row(start), start, ri - 1
			start = ri


def render_joined(tpl: Template, plans: list, lang: str = "uk") -> str:
	"""One table of column slices placed side by side (1C `Присоединить` of areas «Имя|Колонка»).

	``plans`` is a list of ``(top, bottom, slices, merge_rows)``: the rows [top, bottom] built from ``slices``, a list of
	``(first column, last column, params)`` in the output order (the same slice may repeat with other params, e.g. one
	column per kind of accrual); the rows listed in ``merge_rows`` print a run of equal repeated slices as one cell
	spanning the run (1C `Объединить` of the header). Plans with fewer columns than the widest one are padded with an
	empty cell, the table takes its widths from the widest plan.
	"""
	cs = tpl.column_set_for_row(plans[0][0])
	widths = max(([cs.widths[c0 + i] for c0, c1, _p in plan[2] for i in range(c1 - c0 + 1)] for plan in plans), key=len)
	rows_html = []
	for top, bottom, slices, merge_rows in plans:
		rendered = [_render_cells(tpl, top, bottom, params, lang, c0, c1) for c0, c1, params in slices]
		columns = sum(c1 - c0 + 1 for c0, c1, _p in slices)
		for index in range(bottom - top + 1):
			tds, style, i = [], rendered[0][index][0], 0
			while i < len(slices):
				run = 1
				if top + index in merge_rows:
					while i + run < len(slices) and slices[i + run][:2] == slices[i][:2]:
						run += 1
				cells = list(rendered[i][index][1])
				if run > 1 and cells:
					cells[0] = cells[0].replace("<td", f'<td colspan="{run}"', 1) if "colspan=" not in cells[0][:40] else cells[0]
				tds += cells
				i += run
			if columns < len(widths):
				tds.append(f'<td colspan="{len(widths) - columns}"></td>')
			rows_html.append(f"<tr{style}>{''.join(tds)}</tr>")
	total = sum(widths)
	cols = "".join(f'<col style="width:{_num(width_mm(w))}mm">' for w in widths)
	return (f'<table class="mxl" style="width:{_num(width_mm(total))}mm"><colgroup>{cols}</colgroup>'
		f"<tbody>{''.join(rows_html)}</tbody></table>")


def render_area(tpl: Template, area_name: str, params: dict | None = None, lang: str = "uk") -> str:
	"""Render one named area as HTML: a ``<table>`` per column-set run (usually one)."""
	return render_fragment(tpl, [(area_name, params or {})], lang)


def render_fragment(tpl: Template, parts, lang: str = "uk") -> str:
	"""Stack areas; consecutive rows with the same column set share one table."""
	html_parts = []
	cur_set = None
	cur_rows: list = []

	def flush():
		nonlocal cur_set, cur_rows
		if cur_set is not None:
			html_parts.append(_table(tpl, cur_set, cur_rows))
		cur_set, cur_rows = None, []

	for item in parts:
		if item is None:
			continue
		if isinstance(item, str):
			name, params = item, {}
		else:
			name, params = item[0], (item[1] if len(item) > 1 else {}) or {}
		if name == "\\j":  # columns joined side by side: params = the plans of `render_joined`
			flush()
			html_parts.append(render_joined(tpl, params, lang))
			continue
		if name == "\f":  # page break
			flush()
			html_parts.append('<div class="mxl-page-break"></div>')
			continue
		area = tpl.areas[name]
		for cs, top, bottom in _row_runs(tpl, area.top, area.bottom):
			if cur_set is not None and cs.id != cur_set.id:
				flush()
			cur_set = cs
			cur_rows.extend(_render_rows(tpl, top, bottom, params, lang))
	flush()
	return "".join(html_parts)


# a printer cannot print closer to the edge of the sheet; 1C templates with a zero margin rely on the 1C print driver
MIN_MARGIN_MM = 5.0


def print_margins(page: Page) -> tuple:
	"""Margins of the page (left, top, right, bottom), none is smaller than the area a printer can print."""
	return tuple(max(float(m), MIN_MARGIN_MM) for m in page.margins_mm)


PAPER_MM = {9: (210.0, 297.0), 8: (297.0, 420.0), 11: (148.0, 210.0)}


def page_css(tpl: Template, page: Page | None = None, content_width_mm: float | None = None) -> str:
	"""CSS for printing: @page size/margins and table defaults. The browser and the server PDF both take the page from
	`@page` (frappe.utils.pdf.get_page_rule_options).

	With ``fit_to_width`` (1C АвтоМасштаб) or a scale other than 100 % the
	content is zoomed so that it fits the printable width like 1C does.
	"""
	page = page or tpl.page
	w, h = PAPER_MM.get(page.paper, PAPER_MM[9])
	if page.orientation == "landscape":
		w, h = h, w
	left, top, right, bottom = print_margins(page)
	printable = w - left - right
	if content_width_mm is None:
		content_width_mm = max(width_mm(sum(cs.widths)) for cs in tpl.column_sets.values())
	zoom = page.scale / 100.0
	if page.fit_to_width and content_width_mm > 0:
		zoom = printable / content_width_mm
	elif content_width_mm * zoom > printable + 0.01:
		zoom = printable / content_width_mm  # 1C would split columns; we shrink instead
	return (
		f"@page{{size:{_num(w)}mm {_num(h)}mm;margin:{_num(top)}mm {_num(right)}mm {_num(bottom)}mm {_num(left)}mm}}"
		"html,body{margin:0;padding:0;background:#fff;color:#000}"
		f".mxl-doc{{zoom:{_num(zoom)};width:{_num(content_width_mm)}mm}}"
		"@media screen{.mxl-doc{margin:8mm}}"
		"table.mxl{table-layout:fixed;border-collapse:collapse;border-spacing:0;margin:0}"
		"table.mxl td{padding:0 1px;overflow:visible;line-height:normal;"
		"font-family:Arial,'Liberation Sans',Helvetica,sans-serif;font-size:10pt;box-sizing:border-box}"
		"table.mxl tr{page-break-inside:avoid;break-inside:avoid}"
		# no flex: the server PDF (wkhtmltopdf) does not know it, and its old boxes spill only to the right. A line of
		# right-to-left direction spills to the left; negative margins keep a text wider than its cell in the centre
		".mxl-r{direction:rtl;text-align:right}.mxl-r>span{display:inline-block;direction:ltr;text-align:right}"
		".mxl-c{text-align:center}.mxl-c>span{display:inline-block;margin:0 -100%}"
		".mxl-page-break{break-after:page;page-break-after:always;height:0}"
	)


def render_areas(tpl: Template, parts, lang: str = "uk", page: Page | None = None, title: str = "") -> str:
	"""Render a full HTML document: areas stacked in order, A4 print CSS.

	``parts`` is a list of ``(area_name, params)`` tuples (or bare names);
	the name ``"\\f"`` inserts a page break.  ``page`` overrides the
	template's page settings (orientation, margins, scale/fit-to-width).
	"""
	body = render_fragment(tpl, parts, lang)
	used = []
	for item in parts:
		name = item if isinstance(item, str) else item[0]
		if name in tpl.areas:
			a = tpl.areas[name]
			used.extend(width_mm(sum(cs.widths)) for cs, _t, _b in _row_runs(tpl, a.top, a.bottom))
	css = page_css(tpl, page, max(used) if used else None)
	return (
		'<!DOCTYPE html><html><head><meta charset="utf-8">'
		f"<title>{_html.escape(title)}</title><style>{css}</style></head>"
		f'<body><div class="mxl-doc">{body}</div></body></html>'
	)
