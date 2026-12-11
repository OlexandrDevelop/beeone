// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// Asset Revaluation form (MAI-080): the calculation A1 (index, revalued cost and wear) and A2 (where the result goes:
// 411 / 412, 746, 975) shown under the fields. The rules repeat beeone_app/assets/revaluation.py (docs/майно/переоцінка-майна.md);
// the saved document is the authority — the server recalculates everything on save.
const AR_EXPENSE = "975";
const AR_INCOME = "746";

frappe.ui.form.on("Asset Revaluation", {
	refresh(frm) {
		ar_render(frm);
	},
	fair_value(frm) {
		ar_render(frm);
	},
	asset(frm) {
		ar_render(frm);
	},
});

const ar_round = (v) => flt(v, 2);

// A1 on the client: the same formulas as revaluation.recalculate
function ar_a1(doc) {
	const cost = flt(doc.old_cost);
	const wear = flt(doc.old_depreciation);
	const residual = ar_round(cost - wear);
	if (!residual) return null;
	const fair = flt(doc.fair_value);
	const new_cost = ar_round((cost * fair) / residual);
	return {
		residual,
		fair,
		index: flt(fair / residual, 6),
		new_cost,
		new_wear: ar_round(new_cost - fair),
		delta: ar_round(fair - residual),
	};
}

// the sum of the ledger entries of the asset on one side of an account, up to the end of the document day,
// without the entries of this document (as revaluation._asset_entries)
function ar_entries(doc, account, side, other) {
	const opposite = side === "dr" ? "cr" : "dr";
	const filters = [
		["organization", "=", doc.organization],
		[`account_${side}`, "=", account],
		[`subconto_${side}_1`, "=", doc.asset],
		["posting_date", "<=", doc.posting_date],
	];
	if (!doc.__islocal) filters.push(["registrar", "!=", doc.name]);
	if (other) filters.push([`account_${opposite}`, "=", other]);
	return frappe
		.call({
			method: "frappe.client.get_list",
			args: { doctype: "Ledger Entry", fields: [{ SUM: "amount", as: "total" }], filters, limit_page_length: 1 },
		})
		.then((r) => flt(((r.message || [])[0] || {}).total));
}

// A2: the split of the result, as revaluation.split_result
function ar_a2(doc, delta, group) {
	const account = group === "intangible" ? "412" : "411";
	if (delta > 0) {
		return Promise.all([ar_entries(doc, AR_EXPENSE, "dr"), ar_entries(doc, account, "dr", AR_INCOME)]).then(
			([written_down, restored]) => {
				const income = Math.min(delta, Math.max(written_down - restored, 0));
				return { account, capital: ar_round(delta - income), income: ar_round(income), expense: 0 };
			}
		);
	}
	return Promise.all([ar_entries(doc, account, "cr"), ar_entries(doc, account, "dr")]).then(([credit, debit]) => {
		const loss = -delta;
		const capital = Math.min(loss, Math.max(credit - debit, 0));
		return { account, capital: ar_round(capital), income: 0, expense: ar_round(loss - capital) };
	});
}

function ar_render(frm) {
	const wrapper = frm.fields_dict.comment && frm.fields_dict.comment.$wrapper;
	if (!wrapper) return;
	wrapper.siblings(".ar-calc").remove();
	const doc = frm.doc;
	const a1 = doc.asset && ar_a1(doc);
	if (!a1) return;
	const money = (v) => format_currency(v, frappe.defaults.get_default("currency"));
	const row = (label, value) => `<tr><td>${label}</td><td class="text-right">${value}</td></tr>`;
	const block = $(`<div class="ar-calc form-group"></div>`).insertAfter(wrapper);
	const render = (a2) => {
		let html = `<table class="table table-bordered table-condensed" style="max-width: 480px">`;
		html += `<tr><th colspan="2">${__("Розрахунок А1")}</th></tr>`;
		html += row(__("Залишкова вартість до"), money(a1.residual));
		html += row(__("Індекс переоцінки"), a1.index);
		html += row(__("Вартість після переоцінки"), money(a1.new_cost));
		html += row(__("Знос після переоцінки"), money(a1.new_wear));
		html += row(__("Результат переоцінки"), money(a1.delta));
		if (a2) {
			html += `<tr><th colspan="2">${__("Розподіл результату А2")}</th></tr>`;
			html += row(__("Рахунок {0} (капітал у дооцінках)", [a2.account]), money(a2.capital));
			html += row(__("Рахунок {0} (відновлення втрат, дохід)", [AR_INCOME]), money(a2.income));
			html += row(__("Рахунок {0} (уцінка, витрати)", [AR_EXPENSE]), money(a2.expense));
		}
		block.html(html + "</table>");
	};
	render(null);
	if (!a1.delta || !doc.organization || !doc.posting_date) return;
	frappe.db.get_value("Fixed Asset", doc.asset, "asset_group").then((r) => {
		const group = r.message && r.message.asset_group;
		ar_a2(doc, a1.delta, group).then((a2) => {
			if (frm.doc === doc) render(a2);
		});
	});
}
