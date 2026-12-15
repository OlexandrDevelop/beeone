// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

const FOP_INCOME_METHOD = "beeone_app.money.page.fop_income.fop_income.";

frappe.pages["fop-income"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: "Доходи", single_column: true });
	const body = $(page.body);
	const from = page.add_field({ fieldname: "date_from", fieldtype: "Date", label: "З", change: load });
	const to = page.add_field({ fieldname: "date_to", fieldtype: "Date", label: "По", change: load });

	function call(method, args, done) {
		frappe.call({ method: FOP_INCOME_METHOD + method, args, freeze: true, callback: (r) => done && done(r.message) });
	}

	function pick_reason(reasons, done) {
		frappe.prompt(
			[{ fieldname: "reason", fieldtype: "Select", label: "Причина", reqd: 1, options: reasons.map((r) => ({ value: r.value, label: r.label })) }],
			(values) => done(values.reason),
			"Це не дохід. Чому?",
			"Далі"
		);
	}

	function render(feed) {
		body.empty();
		$(`<div class="fop-income-total"></div>`).text(`Дохід за період: ${format_currency(feed.income)}`).appendTo(body);
		const table = $('<table class="fop-income-table"></table>').appendTo(body);
		feed.rows.forEach((row) => {
			const tr = $(`<tr class="${row.kind === "line" ? "fop-income-check" : ""}"></tr>`).appendTo(table);
			const money = row.currency && row.currency !== "UAH" && row.amount_currency != null ? format_currency(row.amount_currency, row.currency) : "";
			tr.append($('<td class="fop-income-date"></td>').text(frappe.datetime.str_to_user(row.date)));
			tr.append($('<td class="fop-income-party"></td>').text(row.counterparty_name || row.counterparty || ""));
			tr.append($('<td class="fop-income-money"></td>').text(money));
			tr.append($('<td class="fop-income-amount"></td>').text(row.amount != null ? format_currency(row.amount) : ""));
			tr.append($('<td class="fop-income-source"></td>').text(row.source));
			const cell = $('<td class="fop-income-actions"></td>').appendTo(tr);
			if (row.kind === "line") {
				$('<span class="fop-income-badge"></span>').text(row.label).appendTo(cell);
				$("<span></span>").text(" " + row.question + " ").appendTo(cell);
				$('<button class="btn btn-xs btn-primary">Так</button>').appendTo(cell).on("click", () =>
					call("answer_line", { line: row.name, answer: "yes" }, load)
				);
				$('<button class="btn btn-xs btn-default">Ні</button>').appendTo(cell).on("click", () =>
					pick_reason(row.reasons, (reason) => call("answer_line", { line: row.name, answer: "no", reason }, load))
				);
			} else if (row.switchable) {
				const label = row.income ? "Дохід ✓" : "Не дохід";
				$('<button class="btn btn-xs btn-default"></button>').text(label).appendTo(cell).on("click", () => {
					if (row.income) {
						pick_reason(row.reasons, (reason) =>
							call("switch", { document_type: row.document_type, document: row.document, target: "non_income", reason }, load)
						);
					} else {
						call("switch", { document_type: row.document_type, document: row.document, target: "income" }, load);
					}
				});
			} else {
				cell.text(row.income ? "Дохід ✓" : "Не дохід");
			}
		});
	}

	function load() {
		call("get_feed", { date_from: from.get_value(), date_to: to.get_value() }, render);
	}

	page.set_primary_action("Додати дохід", () => {
		frappe.prompt(
			[
				{ fieldname: "amount", fieldtype: "Currency", label: "Сума", reqd: 1 },
				{ fieldname: "payment", fieldtype: "Select", label: "Як отримано", options: ["cash", "bank"].map((v) => ({ value: v, label: v === "cash" ? "Готівка" : "На рахунок" })), default: "cash" },
				{ fieldname: "date", fieldtype: "Date", label: "Дата", default: frappe.datetime.get_today() },
				{ fieldname: "counterparty", fieldtype: "Link", options: "Counterparty", label: "Клієнт (необов'язково)" },
			],
			(values) => call("add_income", values, load),
			"Додати дохід",
			"Додати"
		);
	});
	load();
};
