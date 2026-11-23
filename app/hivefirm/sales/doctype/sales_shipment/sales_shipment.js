// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Sales Shipment form (PRD-076): commands of the tab «Товари» («Додати», «Підбір», «Сканер штрихкодів»,
// «Перезаповнити ціни», «Заповнити за замовленням», «Серійні номери»), the tab «Майно» shown when the document
// has assets or the operation is a sale, the line «Ціни і валюта» with the discount dialog.
// The behaviour of the fields is on the server (PRD-060…064); the commands call the server and take the document back.
// Save, Post, Print, Create on the basis, Document movements are platform commands.
frappe.provide("hivefirm.sales");

hivefirm.sales.SHIPMENT_API = "hivefirm.sales.doctype.sales_shipment.sales_shipment_list";
hivefirm.sales.SHIPMENT_BASIS = "hivefirm.sales.doctype.sales_shipment.sales_shipment_basis";
hivefirm.sales.SHIPMENT_TAKE = [
	"inventory", "assets", "auto_discount_detail", "serial_numbers", "document_amount", "vat_amount", "discount_amount",
	"customer_order", "warehouse", "contract", "price_type", "currency", "exchange_rate", "exchange_multiplicity",
	"amount_includes_vat", "vat_taxation", "discount_type", "discount_card", "responsible", "operation_kind",
];

// the server returns the document: its tables and header fields replace the form values
hivefirm.sales.shipment_take = function (frm, doc) {
	if (!doc) return;
	hivefirm.sales.SHIPMENT_TAKE.forEach((fieldname) => {
		if (doc[fieldname] === undefined) return;
		frm.doc[fieldname] = doc[fieldname];
	});
	frm.dirty();
	frm.refresh_fields();
};

hivefirm.sales.shipment_call = function (frm, method, args) {
	return frappe
		.call({ method, args: Object.assign({ doc: frm.doc }, args || {}) })
		.then((r) => hivefirm.sales.shipment_take(frm, r.message));
};

// the fields of the storekeeper and of the ТТН (workplace of the storekeeper, docs/склад/робоче-місце-працівника-складу.md)
// have their own tab «Склад і доставка»: the head keeps its height and the goods table stays in view
// two rows of the grid: vehicle, loading and unloading address; place of composition, storekeeper comment, «Відвантажив»;
// the text fields look like one-line inputs
hivefirm.sales.SHIPMENT_DELIVERY = [
	"vehicle", "loading_address", "unloading_address", "place_of_composition", "storekeeper_comment", "shipped",
];
frappe.dom.set_style(`
.bf-grp[data-grp="delivery"] .bf-grid > .frappe-control { grid-column: span 1; }
.bf-grp[data-grp="delivery"] textarea.form-control { height: 32px !important; min-height: 32px; padding: 5px 8px;
	line-height: 20px; resize: none; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.bf-grp[data-grp="delivery"] textarea.form-control:focus { white-space: normal; overflow: auto; }
`, "hf-sales-shipment-delivery");

hivefirm.sales.shipment_layout = function (frm) {
	const own = hivefirm.sales.SHIPMENT_DELIVERY;
	const spec = beeone.form.auto_spec(frm.doctype);
	spec.groups.forEach((g) => { g.fields = g.fields.filter((n) => !own.includes(n)); });
	const at = spec.groups.findIndex((g) => g.key === "more");
	spec.groups.splice(at < 0 ? spec.groups.length : at, 0, { key: "delivery", label: "Склад і доставка", fields: own.slice() });
	beeone.form.LAYOUTS[frm.doctype] = spec;
};

frappe.ui.form.on("Sales Shipment", {
	setup(frm) {
		hivefirm.sales.shipment_layout(frm);
	},
	refresh(frm) {
		hivefirm.sales.shipment_tabs(frm);
		hivefirm.sales.shipment_prices_line(frm);
		if (frm.doc.docstatus !== 0) return;
		const group = __("Товари");
		frm.add_custom_button(__("Додати"), () => hivefirm.sales.shipment_add_row(frm), group);
		frm.add_custom_button(__("Підбір"), () => hivefirm.sales.shipment_pick(frm), group);
		frm.add_custom_button(__("Сканер штрихкодів"), () => hivefirm.sales.shipment_scan(frm), group);
		frm.add_custom_button(__("Перезаповнити ціни"), () => hivefirm.sales.shipment_reprice(frm), group);
		frm.add_custom_button(__("Заповнити за замовленням"), () => hivefirm.sales.shipment_fill_by_order(frm), group);
		frm.add_custom_button(__("Серійні номери"), () => hivefirm.sales.shipment_serials(frm), group);
	},

	operation_kind(frm) {
		hivefirm.sales.shipment_tabs(frm);
	},
});

frappe.ui.form.on("Sales Shipment Asset", {
	assets_add: (frm) => hivefirm.sales.shipment_tabs(frm),
	assets_remove: (frm) => hivefirm.sales.shipment_tabs(frm),
});

// «Додати»: an empty row of the table «Запаси»
hivefirm.sales.shipment_add_row = function (frm) {
	frm.add_child("inventory");
	frm.refresh_field("inventory");
};

// the tab «Майно» (PRD-064) is shown for a sale or when the assets are filled; «Серійні номери» when there are rows
hivefirm.sales.shipment_tabs = function (frm) {
	const sale = (frm.doc.operation_kind || "sale") === "sale";
	const hasAssets = (frm.doc.assets || []).length > 0;
	frm.toggle_display("assets", sale || hasAssets);
	frm.toggle_display("serial_numbers", (frm.doc.serial_numbers || []).length > 0 || frm.doc.docstatus === 0);
};

// the line «Ціни і валюта»: price type, currency, rate and multiplicity, VAT flags and discounts in one place
hivefirm.sales.shipment_prices_line = function (frm) {
	const parts = [frm.doc.price_type, frm.doc.currency];
	if (frm.doc.exchange_rate) parts.push(`${frm.doc.exchange_rate} / ${frm.doc.exchange_multiplicity || 1}`);
	if (frm.doc.amount_includes_vat) parts.push(__("Ціна включає ПДВ"));
	if (frm.doc.vat_taxation) parts.push(__(frappe.meta.get_docfield("Sales Shipment", "vat_taxation").label));
	frm.set_intro("");
	if (frm.doc.docstatus === 0 && !frm.is_new()) {
		frm.set_intro(`${__("Ціни і валюта")}: ${parts.filter(Boolean).join(", ")}`, "blue");
	}
	if (frm.doc.docstatus !== 0) return;
	frm.remove_custom_button(__("Ціни і валюта"));
	frm.add_custom_button(__("Ціни і валюта"), () => hivefirm.sales.shipment_prices_dialog(frm));
};

hivefirm.sales.shipment_prices_dialog = function (frm) {
	const fields = [
		["price_type", "Link", "Price Type"], ["currency", "Link", "Currency"], ["exchange_rate", "Float"],
		["exchange_multiplicity", "Int"], ["amount_includes_vat", "Check"], ["vat_taxation", "Select"],
		["discount_type", "Link", "Discount Type"], ["discount_card", "Link", "Discount Card"],
	].map(([fieldname, fieldtype, options]) => {
		const df = frappe.meta.get_docfield("Sales Shipment", fieldname);
		return { fieldname, fieldtype, label: __(df.label), options: fieldtype === "Select" ? df.options : options, default: frm.doc[fieldname] };
	});
	const dialog = new frappe.ui.Dialog({
		title: __("Ціни і валюта"),
		fields,
		primary_action_label: __("Застосувати"),
		primary_action(values) {
			dialog.hide();
			Object.keys(values).forEach((fieldname) => frm.set_value(fieldname, values[fieldname]));
		},
	});
	dialog.show();
};

// «Підбір»: items of the catalogue are added; the same position gets quantity + 1
hivefirm.sales.shipment_pick = function (frm) {
	new frappe.ui.form.MultiSelectDialog({
		doctype: "Item",
		target: frm,
		add_filters_group: 1,
		get_query() {
			return { filters: { item_type: ["in", ["stock", "bundle"]] } };
		},
		action(selections) {
			cur_dialog && cur_dialog.hide();
			const next = (items) => {
				if (!items.length) return Promise.resolve();
				return hivefirm.sales.shipment_call(frm, `${hivefirm.sales.SHIPMENT_API}.add_item_command`, { item: items[0] }).then(() => next(items.slice(1)));
			};
			next(selections || []);
		},
	});
};

// «Сканер штрихкодів»: a barcode is scanned into the dialog, the position is added by the server
hivefirm.sales.shipment_scan = function (frm) {
	const dialog = new frappe.ui.Dialog({
		title: __("Сканер штрихкодів"),
		fields: [{ fieldname: "barcode", fieldtype: "Data", options: "Barcode", label: __("Штрихкод"), reqd: 1 }],
		primary_action_label: __("Додати"),
		primary_action(values) {
			hivefirm.sales.shipment_call(frm, `${hivefirm.sales.SHIPMENT_API}.add_item_command`, { barcode: values.barcode }).then(() => {
				dialog.set_value("barcode", "");
			});
		},
	});
	dialog.show();
};

// «Перезаповнити ціни»: A3 of PRD-063 for every row (a manual price too), after a confirmation
hivefirm.sales.shipment_reprice = function (frm) {
	if (!(frm.doc.inventory || []).length) return;
	frappe.confirm(__("Ціни в усіх рядках буде перезаповнено. Продовжити?"), () =>
		hivefirm.sales.shipment_call(frm, `${hivefirm.sales.SHIPMENT_API}.refill_prices_command`)
	);
};

// «Заповнити за замовленням» (PRD-071): the server asks to confirm the overwrite of the rows
hivefirm.sales.shipment_fill_by_order = function (frm) {
	if (!frm.doc.customer_order) {
		frappe.msgprint(__("Не заповнено поле „Замовлення покупця“"));
		return;
	}
	const run = (confirmed) =>
		hivefirm.sales.shipment_call(frm, `${hivefirm.sales.SHIPMENT_BASIS}.fill_from_order_command`, { confirmed });
	if ((frm.doc.inventory || []).length) {
		frappe.confirm(__("Табличну частину буде перезаповнено. Продовжити?"), () => run(["confirm"]));
	} else {
		run();
	}
};

// «Серійні номери»: a serial number is linked to a row of «Запаси» (the row number is the key)
hivefirm.sales.shipment_serials = function (frm) {
	const dialog = new frappe.ui.Dialog({
		title: __("Серійні номери"),
		fields: [
			{ fieldname: "inventory_row", fieldtype: "Int", label: __("Рядок запасів"), reqd: 1, default: 1 },
			{ fieldname: "serial_number", fieldtype: "Link", options: "Serial Number", label: __("Серійний номер"), reqd: 1 },
		],
		primary_action_label: __("Додати"),
		primary_action(values) {
			const row = frm.add_child("serial_numbers");
			row.inventory_row = values.inventory_row;
			row.serial_number = values.serial_number;
			frm.refresh_field("serial_numbers");
			dialog.set_value("serial_number", "");
			frm.dirty();
		},
	});
	dialog.show();
};
