// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// The common part of the reports «Залишки товарів: упр. і бух.» and «Взаєморозрахунки: упр. і бух.»: the difference is red and
// opens the documents that make it (docs/бухоблік/звіт-упр-і-бух.md).
frappe.provide("beeone_app.both_books");

beeone_app.both_books.report = function ({ method, key, doctype, diff, filters, with_qty }) {
	const esc = (v) => frappe.utils.escape_html(String(v == null ? "" : v));
	const check = (fieldname, label) => ({ fieldname, label, fieldtype: "Check", default: 0 });

	function show_documents(report, name, title) {
		const date = report.get_filter_value("date");
		frappe.call({
			method: `${method}.get_documents`,
			args: { [key]: name, date, organization: report.get_filter_value("organization") || undefined },
			freeze: true,
		}).then((r) => {
			const { rows, count } = r.message || { rows: [], count: 0 };
			const with_cost = !with_qty || rows.some((x) => x.d_amount !== undefined);
			const num = (v) => (v ? format_number(v, null, 3).replace(/([.,]\d*?)0+$/, "$1").replace(/[.,]$/, "") : "—");
			const money = (v) => (v ? format_number(v, null, 2) : "—");
			const where = { management: __("лише в упр. обліку"), ledger: __("лише в бухобліку") };
			const head = [
				...(with_qty ? [__("К-сть, упр."), __("К-сть, бух."), __("Різниця")] : []),
				...(with_cost ? [__("Сума, упр."), __("Сума, бух."), __("Різниця")] : []),
			];
			const cells = (x) => [
				...(with_qty ? [num(x.m_qty), num(x.a_qty), `<b>${num(x.d_qty)}</b>`] : []),
				...(with_cost ? [money(x.m_amount), money(x.a_amount), `<b>${money(x.d_amount)}</b>`] : []),
			];
			const body = rows.map((x) => {
				const link = x.name && x.doctype
					? `<a href="${frappe.utils.get_form_link(x.doctype, x.name)}">${esc(x.title)} ${esc(x.name)}</a>`
					: esc(x.title || x.name || "—");
				return `<tr><td style="white-space:nowrap">${frappe.datetime.str_to_user(x.date)}</td><td>${link}${
					x.only ? `<div class="text-muted small">${where[x.only]}</div>` : ""
				}</td>${cells(x).map((c) => `<td class="text-right" style="white-space:nowrap">${c}</td>`).join("")}</tr>`;
			});
			const dialog = new frappe.ui.Dialog({ title: `${__("Звідки різниця")}: ${title}`, size: "extra-large" });
			dialog.$body.html(
				rows.length
					? `<p class="text-muted">${__("Документи, які в управлінському й бухгалтерському обліку відображені по-різному, станом на {0}.", [frappe.datetime.str_to_user(date)])}${
							count > rows.length ? ` ${__("Показано {0} з {1}.", [rows.length, count])}` : ""
					  }</p><div style="overflow-x:auto"><table class="table table-bordered both-books-docs"><thead><tr><th>${__("Дата")}</th><th>${__("Документ")}</th>${head
							.map((h) => `<th class="text-right">${h}</th>`)
							.join("")}</tr></thead><tbody>${body.join("")}</tbody></table></div>`
					: `<p>${__("Документів із різницею немає.")}</p>`
			);
			dialog.$body.on("click", "a", () => dialog.hide());
			dialog.show();
		});
	}

	return {
		filters: [
			{ fieldname: "date", label: __("На дату"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
			{ fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization" },
			{ fieldname: key, label: __(doctype), fieldtype: "Link", options: doctype },
			check("only_diff", __("Лише з різницею")),
			...filters.map(([name, label]) => check(name, label)),
		],
		tree: true,
		name_field: "title",
		initial_depth: 3,
		formatter(value, row, column, data, default_formatter) {
			if (!data) return default_formatter(value, row, column, data);
			// a row of an account has only the accounting side
			if (column.fieldname !== "title" && data[column.fieldname] === undefined) return "";
			let text = default_formatter(value, row, column, data);
			if (column.fieldname === "title" && data[key]) {
				text = `<a href="${frappe.utils.get_form_link(doctype, data[key])}">${esc(data.title)}</a>`;
			}
			if (diff.includes(column.fieldname) && flt(data[column.fieldname], 3)) {
				text = `<span class="text-danger">${text}</span>`;
				if (data[key]) {
					text = `<a class="both-books-diff" data-name="${esc(data[key])}" data-title="${esc(data.title)}" title="${__("Показати документи")}">${text}</a>`;
				}
			}
			return data.bold ? `<b>${text}</b>` : text;
		},
		onload(report) {
			report.page.wrapper.off("click.both_books").on("click.both_books", ".both-books-diff", function (e) {
				e.preventDefault();
				show_documents(report, this.dataset.name, this.dataset.title);
			});
		},
	};
};
