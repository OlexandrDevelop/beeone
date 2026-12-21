import frappe

import beeone_app.products.doctype.serial_number.serial_number_form  # noqa: F401


def _unit(item_name, field):
	"""The unit of an item chosen in `field` («Одиниця для документів» / «Одиниця для звітів»).

	Returns {"uom_doctype", "uom", "conversion_factor", "uom_label"}: «UOM» + the base unit with the factor 1 when the field
	is empty (or its packing is disabled), otherwise «Item UOM» + the packing with its factor. Registers stay in the base unit.
	"""
	if not item_name:
		return {"uom_doctype": "UOM", "uom": None, "conversion_factor": 1.0, "uom_label": None}
	item = frappe.db.get_value("Item", item_name, ["stock_uom", field], as_dict=True)
	if not item:
		return {"uom_doctype": "UOM", "uom": None, "conversion_factor": 1.0, "uom_label": None}
	base = {"uom_doctype": "UOM", "uom": item.stock_uom, "conversion_factor": 1.0, "uom_label": item.stock_uom}
	packing = item.get(field)
	if not packing:
		return base
	values = frappe.db.get_value(
		"Item UOM", packing, ["item", "uom", "uom_name", "conversion_factor", "disabled"], as_dict=True
	)
	if not values or values.disabled or values["item"] != item_name or not values.conversion_factor:
		return base
	return {
		"uom_doctype": "Item UOM",
		"uom": packing,
		"conversion_factor": float(values.conversion_factor),
		"uom_label": values.uom_name or values.uom,
	}


def get_document_uom(item_name):
	"""The unit for the rows of documents (НП(С)БО: quantity is kept in the unit of the document, registers in the base one)."""
	return _unit(item_name, "document_uom")


def get_report_uom(item_name):
	"""The unit for the reports; the quantity of a register is divided by its `conversion_factor`."""
	return _unit(item_name, "report_uom")


def get_places_unit(item_name):
	"""«Одиниця місць» of the item: {"uom": Item UOM name, "conversion_factor"}, or None when empty (or its packing is unusable)."""
	if not item_name:
		return None
	packing = frappe.db.get_value("Item", item_name, "places_uom")
	if not packing:
		return None
	values = frappe.db.get_value("Item UOM", packing, ["item", "conversion_factor", "disabled"], as_dict=True)
	if not values or values.disabled or values["item"] != item_name or not values.conversion_factor:
		return None
	return {"uom": packing, "conversion_factor": float(values.conversion_factor)}


def count_places(qty, row_factor, places_factor):
	"""Number of places: quantity in the base unit (`qty` × `row_factor`) / factor of the places unit, rounded up.

	Example: 25 шт, a place = «Коробка» of 12 шт → ceil(25 / 12) = 3 (the last box is not full but is a whole place).
	"""
	from decimal import ROUND_CEILING, Decimal

	if not places_factor:
		return 0
	base = (Decimal(str(qty or 0)) * Decimal(str(row_factor or 1))).quantize(Decimal("0.000001"))  # float noise is not a place
	return float((base / Decimal(str(places_factor))).to_integral_value(rounding=ROUND_CEILING))


def _row_get(row, field):
	return row.get(field) if isinstance(row, dict) else getattr(row, field, None)


def _row_set(row, field, value):
	if isinstance(row, dict):
		row[field] = value
	else:
		setattr(row, field, value)


def fill_places(row, *, reset_unit=False):
	"""The fields «Одиниця місць» (`places_uom`) and «Кількість місць» (`places_qty`) of a document row of «Запаси».

	`reset_unit` (the item changed): the unit is taken from the item. Then the count is recalculated from the quantity of the row;
	without a places unit both stay empty. The user may correct `places_qty` by hand afterwards (in the next change of the
	quantity or unit it is recalculated again).
	"""
	item = _row_get(row, "item")
	if reset_unit:
		unit = get_places_unit(item)
		_row_set(row, "places_uom", unit["uom"] if unit else None)
	packing = _row_get(row, "places_uom")
	if not packing:
		_row_set(row, "places_qty", 0)
		return
	factor = frappe.db.get_value("Item UOM", packing, "conversion_factor")
	_row_set(row, "places_qty", count_places(_row_get(row, "qty"), _row_get(row, "conversion_factor"), factor))


def report_units(items):
	"""{item: (conversion_factor, unit label)} of «Одиниця для звітів» for the items; the base unit (1, stock_uom) when empty.

	A report in this mode divides the quantity of a register (kept in the base unit) by the factor.
	"""
	items = list(items)
	if not items:
		return {}
	result = {}
	for item in frappe.get_all(
		"Item", filters={"name": ["in", items]}, fields=["name", "stock_uom", "report_uom"], limit_page_length=0
	):
		result[item.name] = (1.0, item.stock_uom)
		if not item.report_uom:
			continue
		packing = frappe.db.get_value(
			"Item UOM", item.report_uom, ["uom", "uom_name", "conversion_factor", "disabled", "item"], as_dict=True
		)
		if packing and not packing.disabled and packing["item"] == item.name and packing.conversion_factor:
			result[item.name] = (float(packing.conversion_factor), packing.uom_name or packing.uom)
	return result


DESK = {
    "sales": [
        "Item",
        "UOM",
        "VAT Rate",
        "Item Category",
    ],
    "purchases": [
        "Item",
        "UOM",
        "VAT Rate",
        "Item Category",
    ],
    "inventory": [
        "Item",
        "UOM",
        "Item Category",
        "Item UOM",
        "Item Variant",
        "Item Barcode",
        "Customs Code",
        "Item Bundle",
        "Item Catalog",
        {"doctype": "Item Bulk Edit", "subsection": "Сервісні обробки"},
        {"doctype": "Serial Number", "subsection": "Комірки і серійні номери", "functional_option": "use_serial_numbers"},
    ],
}


def mark_serial_numbers(doc, method=None):
    import frappe

    if doc.disabled and doc.has_value_changed("disabled"):
        for name in frappe.get_all("Serial Number", filters={"item": doc.name}, pluck="name"):
            frappe.db.set_value("Serial Number", name, "disabled", 1)


def delete_serial_numbers(doc, method=None):
    import frappe

    for name in frappe.get_all("Serial Number", filters={"item": doc.name}, pluck="name"):
        frappe.delete_doc("Serial Number", name, ignore_permissions=True)


DOC_EVENTS = {"Item": {
    "on_update": "beeone_app.products.platform.mark_serial_numbers",
}}


def ensure_uom_catalog():
    """Register the UOM predefined field without replacing existing metadata."""
    import frappe
    from frappe.beeone import catalog_meta

    matches = frappe.get_all(
        "Catalog", filters={"catalog_doctype": "UOM"}, pluck="name"
    )
    if len(matches) > 1:
        raise RuntimeError("Multiple Catalog records found for UOM")
    if matches:
        catalog = frappe.get_doc("Catalog", matches[0])
        if catalog.has_groups or catalog.predefined_field not in (
            None,
            "",
            "predefined_id",
        ):
            raise RuntimeError("UOM Catalog has incompatible predefined configuration")
        if not catalog.predefined_field:
            catalog.predefined_field = "predefined_id"
            catalog.save(ignore_permissions=True)
    else:
        frappe.get_doc(
            {
                "doctype": "Catalog",
                "catalog_doctype": "UOM",
                "has_groups": 0,
                "predefined_field": "predefined_id",
            }
        ).insert(ignore_permissions=True)
    catalog_meta.clear_cache()

import beeone_app.products.doctype.item.item_form  # noqa: E402,F401  (NOM-022)

DOC_EVENTS["Item"]["before_validate"] = "beeone_app.products.doctype.item.item_form.check_returnable_packaging"

# ADM-02: change log for the nomenclature (docs/адміністрування/журнал-змін.md)
CHANGE_LOG = ["Item", "VAT Rate"]
