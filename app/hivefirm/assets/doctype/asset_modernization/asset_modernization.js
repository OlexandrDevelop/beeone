// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Asset Modernization form (MAI-078): the hint with the residual value and the remaining term of the asset
// before and after the modernization. «До» — the register «Майно» and the depreciation parameters on the date of
// the document; «після» — the same with the amount added and the new term (0 — the term does not change).
// The field «Новий строк» is hidden for the method «Без амортизації».
const AM_HINT = "am_hint";

frappe.ui.form.on("Asset Modernization", {
	refresh(frm) {
		am_update(frm);
	},
	asset(frm) {
		am_update(frm);
	},
	organization(frm) {
		am_update(frm);
	},
	posting_date(frm) {
		am_update(frm);
	},
	amount(frm) {
		am_render(frm);
	},
	new_useful_life_months(frm) {
		am_render(frm);
	},
});

function am_update(frm) {
	frm.__am = null;
	const { asset, organization, posting_date } = frm.doc;
	if (!asset || !organization) {
		frm.toggle_display("new_useful_life_months", true);
		return am_render(frm);
	}
	const day = posting_date || frappe.datetime.get_today();
	const token = (frm.__am_token = (frm.__am_token || 0) + 1);
	Promise.all([
		frappe.call({
			method: "frappe.client.get_list",
			args: {
				doctype: "Asset Balance",
				filters: { organization, asset, posting_date: ["<=", day] },
				fields: ["cost", "depreciation"],
				limit_page_length: 0,
			},
		}),
		frappe.call({
			method: "frappe.client.get_list",
			args: {
				doctype: "Asset Depreciation Params",
				filters: { organization, asset, valid_from: ["<=", day] },
				fields: ["depreciation_method", "useful_life_months"],
				order_by: "valid_from desc",
				limit_page_length: 1,
			},
		}),
	]).then(([balance, params]) => {
		if (token !== frm.__am_token) return;
		let cost = 0;
		let depreciation = 0;
		(balance.message || []).forEach((row) => {
			cost += flt(row.cost);
			depreciation += flt(row.depreciation);
		});
		const current = (params.message || [])[0] || {};
		frm.__am = { residual: cost - depreciation, months: cint(current.useful_life_months), method: current.depreciation_method };
		frm.toggle_display("new_useful_life_months", frm.__am.method !== "none");
		am_render(frm);
	});
}

function am_render(frm) {
	const field = frm.fields_dict.new_useful_life_months;
	if (!field || !field.$wrapper) return;
	field.$wrapper.find(`.${AM_HINT}`).remove();
	const info = frm.__am;
	if (!info || !frm.doc.asset) return;
	const amount = flt(frm.doc.amount);
	const months = cint(frm.doc.new_useful_life_months);
	const after_months = months > 0 ? months : info.months;
	const money = (value) => format_currency(value, frappe.defaults.get_default("currency"), 2);
	const hint = $(`<div class="${AM_HINT} text-muted small"></div>`);
	hint.text(
		__("Залишкова вартість: до — {0}, після — {1}", [money(info.residual), money(info.residual + amount)]) +
			(info.method === "none"
				? ""
				: "; " + __("строк, міс.: до — {0}, після — {1}", [info.months, after_months]))
	);
	field.$wrapper.append(hint);
}
