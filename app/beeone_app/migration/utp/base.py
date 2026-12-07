"""Спільне для завантаження: контекст, upsert запису за посиланням 1С, журнал помилок."""

import re

import frappe
from frappe.utils import cstr, flt

from beeone_app.migration.utp.mapping import Map
from beeone_app.migration.utp.package import Package, empty, enum, key


class Context:
	def __init__(self, path):
		self.pkg = Package(path)
		self.map = Map()
		self.errors = []
		self.stats = {}
		self.update = False
		# обмін з 1С (sync.py): об'єкти пакета змін {(тип, guid)}, їхні версії 1С, рішення про оновлення
		self.sync = None
		self.changed = None
		self.versions = {}
		self.skip_children = False
		# довідник 1С, який не пройшов перевірок BeeOne, пишеться «як є» з приміткою про криві дані (рішення
		# користувача 2026-12-07: потрібна повна копія 1С); `as_is_problem` — опис вади запису, що зараз пишеться
		self.as_is = True
		self.as_is_problem = None
		self.as_is_written = []

	# --- посилання ---
	def ref(self, v, doctype=None):
		return self.map.get(v, doctype) if not empty(v) else None

	def get(self, v):
		return self.pkg.get(v)

	def log(self, what, obj, err):
		msg = f"{what} {obj}: {cstr(err)[:500]}"
		self.errors.append(msg)
		print("ERR", msg)

	def count(self, what, n=1):
		self.stats[what] = self.stats.get(what, 0) + n


def text(v, length=None):
	s = cstr(v or "").strip()
	return s[:length] if length else s


def date(v):
	if empty(v) or not v:
		return None
	return v[:10]


def time(v):
	if empty(v) or not v:
		return "00:00:00"
	return v[11:19]


def num(v):
	return flt(v or 0)


def safe_code(code):
	return re.sub(r"\s+", "", cstr(code or ""))


AS_IS_NOTE = "Дані з 1С неповні або некоректні — перенесено як є: {0}"


def _mark_as_is(ctx, doc):
	"""Запис «як є»: перевірки BeeOne (коди, IBAN, обов'язкові поля, дублі) не діють, дані — точно як у 1С."""
	doc.flags.ignore_validate = True
	doc.flags.ignore_mandatory = True
	doc.flags.ignore_links = True
	note = AS_IS_NOTE.format(ctx.as_is_problem)
	if doc.meta.has_field("comment") and note not in (doc.get("comment") or ""):
		doc.comment = "\n".join(filter(None, [doc.get("comment"), note]))


def _note_as_is(ctx, doc):
	if not doc.meta.has_field("comment") and not frappe.db.exists("Comment", {"reference_doctype": doc.doctype,
			"reference_name": doc.name, "content": AS_IS_NOTE.format(ctx.as_is_problem)}):
		doc.add_comment("Comment", AS_IS_NOTE.format(ctx.as_is_problem))
	ctx.as_is_written.append((doc.doctype, doc.name, ctx.as_is_problem))


def upsert(ctx, src, doctype, values, name=None, children=None):
	"""Створює або оновлює запис BeeOne для об'єкта 1С `src` ({type, ref}); повертає ім'я."""
	existing = ctx.map.get(src, doctype)
	if existing and frappe.db.exists(doctype, existing):
		if ctx.sync is not None:
			# обмін з 1С: лише змінений у 1С і не змінений у BeeOne запис (інакше — питання обміну)
			ctx.skip_children = not ctx.sync.may_update(src, doctype, existing)
			if ctx.skip_children:
				return existing
		elif not ctx.update:
			return existing  # повторний запуск: уже перенесений запис не чіпаємо
		doc = frappe.get_doc(doctype, existing)
		if doc.docstatus == 0:
			autoname = frappe.get_meta(doctype).autoname or ""
			keep = {"code", "vat_code", "uom_code", "category_code", "customs_code", "item_code"}
			if autoname.startswith("field:"):
				keep.add(autoname[6:])
			values = {k: v for k, v in values.items() if k not in keep}
			doc.update(values)
			if children:
				for field, rows in children.items():
					doc.set(field, rows)
			doc.flags.ignore_permissions = True
			if ctx.as_is_problem:
				_mark_as_is(ctx, doc)
			doc.save()
			if ctx.as_is_problem:
				_note_as_is(ctx, doc)
		if ctx.sync is not None:
			ctx.sync.done(src, doctype, existing, "catalogs_updated")
		return existing
	if ctx.sync is not None:
		ctx.skip_children = False
	doc = frappe.get_doc({"doctype": doctype, **values})
	if children:
		for field, rows in children.items():
			doc.set(field, rows)
	if name and frappe.db.exists(doctype, name):
		name = unique_name(doctype, name)
	if ctx.as_is_problem:
		_mark_as_is(ctx, doc)
	doc.insert(ignore_permissions=True, set_name=name)
	if ctx.as_is_problem:
		_note_as_is(ctx, doc)
	ctx.map.set(src, doctype, doc.name)
	if ctx.sync is not None:
		ctx.sync.done(src, doctype, doc.name, "catalogs_created")
	return doc.name


def unique_name(doctype, name):
	i = 2
	while frappe.db.exists(doctype, f"{name}-{i}"):
		i += 1
	return f"{name}-{i}"


__all__ = ["Context", "text", "date", "time", "num", "safe_code", "upsert", "empty", "enum", "key"]
