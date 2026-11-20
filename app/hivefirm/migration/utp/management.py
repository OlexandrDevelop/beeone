"""Документи УТП без управлінського обліку: рухи лише в регістрах ПДВ і бухобліку.

В УТП документ з «Отражать в управленческом учете» = Ложь (так ведуться документи серії БМ, бухгалтерські копії
управлінських УО) і платіжне доручення без позначки «Оплачено» не пишуть ТоварыНаСкладах, ВзаиморасчетыСКонтрагентами,
ДенежныеСредства, Продажи, ЗаказыПокупателей тощо — лише податкові регістри й бухгалтерські проводки. У HiveFirm один
набір регістрів, і проведений документ пише всі свої регістри. Тому такий документ переноситься проведеним (його
проводки 1С, ПДВ, податкові накладні й повернення на його підставі лишаються), а рухи управлінських регістрів після
проведення знімаються.
"""

import frappe

BANK_TYPES = ("Документ.ПлатежноеПоручениеВходящее", "Документ.ПлатежноеПоручениеИсходящее")


def off(r):
	"""Документ 1С проведено без управлінського обліку."""
	if not r.get("Проведен"):
		return False
	if r.get("ОтражатьВУправленческомУчете") is False:
		return True
	return r.get("_type") in BANK_TYPES and r.get("Оплачено") is False


def keep(register):
	"""Регістри, які документ без управлінського обліку пише і в УТП: ПДВ і бухгалтерські проводки."""
	return register == "Ledger Entry" or register.startswith("VAT ")


def strip(doc):
	"""Знімає рухи управлінських регістрів проведеного документа; повертає кількість знятих рядків."""
	from frappe.beeone.registers import meta as reg_meta
	from frappe.beeone.registers import posting
	from frappe.beeone.registers.record_set import RecordSet, register_write

	if doc.docstatus != 1:
		return 0
	moment = posting.document_moment(doc)
	n = 0
	with register_write():
		for register in reg_meta.movement_registers(doc.doctype):
			if keep(register):
				continue
			rows = frappe.db.count(register, {"registrar_type": doc.doctype, "registrar": doc.name})
			if rows:
				RecordSet(register, doc.doctype, doc.name, moment).replace([])
				n += rows
	return n


def off_documents(ctx):
	"""{(doctype, name)} документів HiveFirm, перенесених з документів 1С без управлінського обліку."""
	from hivefirm.migration.utp.documents import MAPPERS

	refs = set()
	for onec_type in MAPPERS:
		for r in ctx.pkg.records(onec_type):
			if off(r):
				refs.add((onec_type, r["Ссылка"]["ref"]))
	# один документ 1С може дати кілька документів HiveFirm: ключ відповідності — guid із суфіксом «:n»
	return {target for (t, ref), target in ctx.map.data.items() if (t, ref.split(":", 1)[0]) in refs}
