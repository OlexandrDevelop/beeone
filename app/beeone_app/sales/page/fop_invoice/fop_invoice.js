// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// The page «Виставити рахунок» (mode «ФОП», docs/фоп/режим-фоп.md §6.5): an invoice for a client on one screen.
// The page keeps no data: beeone_app.sales.fop_invoice makes the invoice, sends it, gives the link and makes the act.
// The form can be filled from a JS object: `cur_page.page.fop_invoice.fill({counterparty, rows, currency, no_vat})`
// (the AI assistant of a later task uses it); `get_data()` returns what the screen holds.
frappe.pages["fop-invoice"].on_page_load = function (wrapper) {
	const API = "beeone_app.sales.fop_invoice.";
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Виставити рахунок"), single_column: true });
	const root = $('<div class="fop-invoice"></div>').appendTo($(page.body));
	const holder = $('<div class="fop-invoice-form"></div>').appendTo(root);
	const rowsBox = $('<div class="fop-invoice-rows"></div>').appendTo(root);
	const resultBox = $('<div class="fop-invoice-result"></div>').appendTo(root);
	let rows = [];
	let invoice = null;

	const call = (method, args) => frappe.call({ method: API + method, args: args || {}, freeze: true }).then((r) => r.message);

	const form = new frappe.ui.FieldGroup({
		body: holder[0],
		fields: [
			{ fieldname: "code", label: __("ЄДРПОУ / РНОКПП клієнта"), fieldtype: "Data", description: __("Пошук серед ваших контрагентів"), change: search },
			{ fieldname: "counterparty", label: __("Клієнт"), fieldtype: "Link", options: "Counterparty" },
			{ fieldtype: "Column Break" },
			{ fieldname: "new_name", label: __("Новий клієнт: назва"), fieldtype: "Data" },
			{ fieldname: "new_email", label: __("Пошта клієнта"), fieldtype: "Data", options: "Email" },
			{ fieldtype: "Section Break" },
			{ fieldname: "currency", label: __("Валюта"), fieldtype: "Link", options: "Currency", change: bankAccount },
			{ fieldname: "no_vat", label: __("Без ПДВ"), fieldtype: "Check", default: 1 },
			{ fieldtype: "Column Break" },
			{ fieldname: "bank_account", label: __("Рахунок отримувача"), fieldtype: "Data", read_only: 1 },
		],
	});
	form.make();

	function search() {
		const code = (form.get_value("code") || "").trim();
		if (!code) return;
		call("find_counterparties", { text: code }).then((list) => {
			const found = list || [];
			if (found.length) {
				form.set_value("counterparty", found[0].name);
				if (found[0].main_email) form.set_value("new_email", found[0].main_email);
				frappe.show_alert({ message: __("Знайдено: {0}", [found[0].counterparty_name]), indicator: "green" });
			} else {
				form.set_value("counterparty", "");
				frappe.show_alert({ message: __("Клієнта не знайдено — введіть назву нового"), indicator: "orange" });
			}
		});
	}

	function bankAccount() {
		const account = ((form.defaults && form.defaults.accounts) || []).find((a) => a.currency === form.get_value("currency"));
		form.set_value("bank_account", account ? account.iban : __("немає рахунку у цій валюті"));
	}

	function renderRows() {
		rowsBox.empty();
		const table = $(`<table class="table table-bordered"><thead><tr>
			<th>${__("Послуга")}</th><th>${__("Кількість")}</th><th>${__("Ціна")}</th><th>${__("Сума")}</th><th></th></tr></thead><tbody></tbody></table>`);
		rows.forEach((row, i) => {
			const tr = $(`<tr>
				<td><input class="form-control" data-f="service" value="${frappe.utils.escape_html(row.service || "")}"></td>
				<td><input class="form-control" data-f="qty" type="number" min="0" step="any" value="${row.qty || ""}"></td>
				<td><input class="form-control" data-f="price" type="number" min="0" step="any" value="${row.price || ""}"></td>
				<td class="fop-invoice-sum">${format_currency((row.qty || 0) * (row.price || 0), form.get_value("currency"))}</td>
				<td><button class="btn btn-xs btn-default" data-del="1">&times;</button></td></tr>`);
			tr.find("input").on("input", function () {
				row[$(this).data("f")] = $(this).data("f") === "service" ? this.value : parseFloat(this.value) || 0;
				tr.find(".fop-invoice-sum").text(format_currency((row.qty || 0) * (row.price || 0), form.get_value("currency")));
				total();
			});
			tr.find("[data-del]").on("click", () => { rows.splice(i, 1); renderRows(); });
			table.find("tbody").append(tr);
		});
		rowsBox.append(table);
		$(`<button class="btn btn-sm btn-default">${__("Додати рядок")}</button>`).appendTo(rowsBox).on("click", () => { rows.push({ qty: 1, price: 0 }); renderRows(); });
		rowsBox.append('<div class="fop-invoice-total"></div>');
		total();
	}

	function total() {
		const sum = rows.reduce((s, r) => s + (r.qty || 0) * (r.price || 0), 0);
		rowsBox.find(".fop-invoice-total").text(__("Разом: {0}", [format_currency(sum, form.get_value("currency"))]));
	}

	function data() {
		const code = (form.get_value("code") || "").trim();
		const counterparty = form.get_value("counterparty");
		return {
			counterparty: counterparty || null,
			new_counterparty: counterparty ? null : { name: form.get_value("new_name"), code: code, email: form.get_value("new_email") },
			currency: form.get_value("currency"),
			no_vat: form.get_value("no_vat") ? 1 : 0,
			rows: rows.filter((r) => r.service || r.item),
		};
	}

	function fill(values) {
		values = values || {};
		["counterparty", "currency", "no_vat"].forEach((f) => values[f] !== undefined && form.set_value(f, values[f]));
		if (values.new_counterparty) {
			form.set_value("new_name", values.new_counterparty.name);
			form.set_value("code", values.new_counterparty.code);
			form.set_value("new_email", values.new_counterparty.email);
		}
		if (values.rows) rows = values.rows.map((r) => Object.assign({}, r));
		renderRows();
	}

	function showResult(state) {
		invoice = state;
		resultBox.empty();
		resultBox.append(`<p class="lead">${__("Рахунок № {0} на {1}", [frappe.utils.escape_html(state.number), format_currency(state.amount, state.currency)])}
			<span class="indicator-pill ${state.status === "Оплачений" ? "green" : "orange"}">${frappe.utils.escape_html(state.status)}</span></p>`);
		resultBox.append('<div class="fop-invoice-link"></div>');
	}

	page.set_primary_action(__("Створити рахунок"), () => {
		call("create_invoice", { data: data() }).then((state) => {
			if (state) showResult(state);
		});
	});
	page.add_inner_button(__("Надіслати"), () => {
		if (!invoice) return frappe.msgprint(__("Спершу створіть рахунок"));
		frappe.prompt({ fieldname: "recipient", label: __("Пошта"), fieldtype: "Data", options: "Email", default: invoice.email, reqd: 1 }, (v) => {
			call("send_invoice", { name: invoice.name, recipient: v.recipient }).then((r) => r && frappe.show_alert({ message: __("Лист поставлено в чергу: {0}", [r.recipient]), indicator: "green" }));
		}, __("Надіслати рахунок"));
	});
	page.add_inner_button(__("Посилання"), () => {
		if (!invoice) return frappe.msgprint(__("Спершу створіть рахунок"));
		call("share_link", { name: invoice.name }).then((url) => {
			if (!url) return;
			resultBox.find(".fop-invoice-link").html(`<input class="form-control" readonly value="${frappe.utils.escape_html(url)}">`);
			resultBox.find("input").on("focus", function () { this.select(); });
			if (navigator.clipboard) navigator.clipboard.writeText(url);
			frappe.show_alert({ message: __("Посилання скопійовано"), indicator: "green" });
		});
	});
	page.add_inner_button(__("Створити акт"), () => {
		if (!invoice) return frappe.msgprint(__("Спершу створіть рахунок"));
		call("create_act", { name: invoice.name }).then((r) => r && frappe.set_route("Form", "Service Act", r.name));
	});

	call("defaults").then((d) => {
		form.defaults = d;
		form.set_value("currency", d.currency);
		rows = [{ qty: 1, price: 0 }];
		renderRows();
		bankAccount();
		takeDraft();
	});

	// ?draft=<key>: the draft of the AI assistant fills the form once; the invoice is created by the user
	function takeDraft() {
		const key = (frappe.route_options || {}).draft || frappe.utils.get_query_params().draft;
		if (!key) return;
		call("take_draft", { key: key }).then((draft) => {
			if (!draft || !draft.rows) return;
			fill({ counterparty: draft.counterparty, new_counterparty: draft.new_counterparty, currency: draft.currency || undefined, rows: draft.rows });
			frappe.show_alert({ message: draft.comment ? __("Чернетку заповнено: {0}", [draft.comment]) : __("Чернетку заповнено — перевірте і створіть рахунок"), indicator: "blue" });
		});
	}

	page.fop_invoice = { fill: fill, get_data: data };
};
