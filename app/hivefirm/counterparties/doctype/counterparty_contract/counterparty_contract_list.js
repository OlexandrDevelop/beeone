// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Форма списку: Найменування, Контрагент, Організація, Вид договору, Валюта, Дійсний до;
// сортування за датою договору, нові вгорі. Відбори — Контрагент, Організація, Вид,
// «Показувати закінчені та позначені на видалення». На вкладці контрагента список відкривається
// з відбором за контрагентом, колонка «Контрагент» прихована, основний договір позначено.
const hivefirm_contract_is_closed = (doc) =>
	!!doc.deletion_mark || (doc.valid_until && doc.valid_until < frappe.datetime.get_today());

frappe.listview_settings["Counterparty Contract"] = {
	add_fields: [
		"contract_name",
		"counterparty",
		"organization",
		"contract_kind",
		"settlement_currency",
		"valid_until",
		"contract_date",
		"deletion_mark",
	],
	hide_name_column: true,
	order_by: "contract_date desc",

	// Закінчені й позначені на видалення приховані, поки не ввімкнено прапорець.
	filters: [["deletion_mark", "=", 0]],

	onload(listview) {
		const embedded = !!(frappe.route_options && frappe.route_options.counterparty);
		listview.hivefirm_embedded = embedded;
		if (embedded) {
			listview.columns = (listview.columns || []).filter(
				(c) => !c.df || c.df.fieldname !== "counterparty"
			);
		}
		listview.hivefirm_show_closed = false;
		listview.page.add_field?.({
			fieldname: "show_closed",
			label: __("Show closed and marked for deletion"),
			fieldtype: "Check",
			change() {
				listview.hivefirm_show_closed = !!this.get_value();
				listview.filter_area.remove("deletion_mark");
				if (!listview.hivefirm_show_closed) {
					listview.filter_area.add([[listview.doctype, "deletion_mark", "=", 0]]);
				}
				listview.refresh();
			},
		});
	},

	// Без прапорця прострочені договори (valid_until раніше за сьогодні) приховані.
	before_render() {
		const listview = cur_list;
		if (!listview || listview.doctype !== "Counterparty Contract" || listview.hivefirm_show_closed) {
			return;
		}
		const today = frappe.datetime.get_today();
		listview.data = (listview.data || []).filter((d) => !d.valid_until || d.valid_until >= today);
	},

	// Прострочені — сірим; основний договір позначено в колонці найменування.
	get_indicator(doc) {
		if (hivefirm_contract_is_closed(doc)) {
			return [__("Closed"), "gray", "valid_until,<,Today"];
		}
		return null;
	},

	formatters: {
		contract_name(value, df, doc) {
			const text = frappe.utils.escape_html(value || doc.name);
			return doc.is_main ? `<b>${text}</b> ★` : text;
		},
	},

	// Форма вибору: Найменування, Організація, Валюта, Дійсний до; відбір за контрагентом і
	// організацією документа; закінчені показуються сірим (get_indicator).
	get_form_link_filters(doc) {
		const filters = { deletion_mark: 0 };
		if (doc && doc.counterparty) {
			filters.counterparty = doc.counterparty;
		}
		if (doc && doc.organization) {
			filters.organization = doc.organization;
		}
		return filters;
	},
};
