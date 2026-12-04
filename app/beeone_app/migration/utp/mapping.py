"""Відповідність об'єктів 1С (тип + GUID) записам HiveFirm. Повторний запуск оновлює ті самі записи."""

import frappe

TABLE = "utp_map"


def ensure_table():
	frappe.db.sql(
		f"""create table if not exists {TABLE} (
			onec_type varchar(200) not null,
			onec_ref varchar(80) not null,
			doctype varchar(140) not null,
			docname varchar(200) not null,
			primary key (onec_type, onec_ref))"""
	)
	frappe.db.sql(f"alter table {TABLE} alter column onec_ref type varchar(80)")
	frappe.db.commit()


class Map:
	def __init__(self):
		ensure_table()
		self.data = {}
		for t, r, dt, dn in frappe.db.sql(f"select onec_type, onec_ref, doctype, docname from {TABLE}"):
			self.data[(t, r)] = (dt, dn)

	def get(self, v, doctype=None):
		"""Ім'я запису HiveFirm за посиланням 1С ({type, ref}) або None."""
		if not isinstance(v, dict) or "ref" not in v:
			return None
		hit = self.data.get((v["type"], v["ref"]))
		if not hit:
			return None
		if doctype and hit[0] != doctype:
			return None
		return hit[1]

	def target(self, v):
		if not isinstance(v, dict) or "ref" not in v:
			return None
		return self.data.get((v["type"], v["ref"]))

	def set(self, v, doctype, docname):
		k = (v["type"], v["ref"])
		if self.data.get(k) == (doctype, docname):
			return
		frappe.db.sql(f"delete from {TABLE} where onec_type=%s and onec_ref=%s", k)
		frappe.db.sql(
			f"insert into {TABLE} (onec_type, onec_ref, doctype, docname) values (%s, %s, %s, %s)",
			(k[0], k[1], doctype, docname),
		)
		self.data[k] = (doctype, docname)
