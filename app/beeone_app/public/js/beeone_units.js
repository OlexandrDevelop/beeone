// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// «Одиниця виміру» рядка документа (docs/номенклатура/одиниці-виміру.md): список — базова одиниця номенклатури рядка й
// її упаковки. Колонка — динамічне посилання з прихованим типом (`uom_doctype`: UOM — базова, Item UOM — упаковка), тож
// вибрану одиницю сервер перетворює на пару «тип + одиниця» номенклатури (beeone_app.products.units).
(function () {
	"use strict";

	const API = "beeone_app.products.units.";
	const Link = frappe.ui.form.ControlLink;
	const DynamicLink = frappe.ui.form.ControlDynamicLink;
	if (!Link || !DynamicLink || Link.prototype.bo_units) return;
	Link.prototype.bo_units = true;

	// the row of a table with a unit of its item, or null for any other link
	function unit_row(control) {
		const df = control.df;
		if (!df || df.fieldname !== "uom" || !control.doctype || !control.docname) return null;
		const row = (locals[control.doctype] || {})[control.docname];
		if (!row || !row.parentfield) return null;
		const has = (f) => frappe.meta.has_field(control.doctype, f);
		const item_field = has("item") ? "item" : has("component") ? "component" : null;
		if (!item_field) return null;
		const dynamic = df.fieldtype === "Dynamic Link" && df.options === "uom_doctype";
		if (!dynamic && !(df.options === "UOM" && has("conversion_factor"))) return null;
		return { row, dynamic, item: row[item_field] || "" };
	}

	const get_search_args = Link.prototype.get_search_args;
	Link.prototype.get_search_args = function (txt) {
		const unit = unit_row(this);
		if (!unit) return get_search_args.call(this, txt);
		this.df.only_select = 1; // a unit is added in the card of the item, not from the row
		return {
			txt,
			doctype: "UOM",
			query: API + "search_units",
			filters: { item: unit.item, table: this.doctype },
			reference_doctype: this.get_reference_doctype() || "",
			page_length: 20,
			link_fieldname: this.df.fieldname,
		};
	};

	// F4 / «…»: the list of the units is short, it opens under the field
	const open_link_picker = Link.prototype.open_link_picker;
	Link.prototype.open_link_picker = function () {
		if (!unit_row(this)) return open_link_picker.apply(this, arguments);
		this.$input.trigger("focus");
		this.toggle_quick_list();
	};

	const validate = DynamicLink.prototype.validate;
	DynamicLink.prototype.validate = function (value) {
		const unit = unit_row(this);
		if (!unit || !unit.dynamic) return validate.call(this, value);
		if (!value || value === unit.row.uom) return value;
		return frappe.xcall(API + "resolve_unit", { item: unit.item, value, table: this.doctype }).then((found) => {
			if (!found) {
				frappe.show_alert({ message: __("Одиниці „{0}“ немає в цієї номенклатури", [frappe.utils.escape_html(value)]), indicator: "red" });
				setTimeout(() => this.refresh_input && this.refresh_input(), 0);
				return unit.row.uom || "";
			}
			unit.row.uom_doctype = found.uom_doctype;
			frappe.utils.add_link_title(found.uom_doctype, found.uom, found.label);
			return found.uom;
		});
	};
})();
