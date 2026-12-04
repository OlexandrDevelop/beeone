// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Leased Asset Return list (MAI-065): date, number, contract, lessor, amount; standard states by the document status
// («Не проведено», «Проведено», «Скасовано»). The lessor is the counterparty of the contract, read in one call for the page.
frappe.provide("beeone_app.assets");

beeone_app.assets.lease_return_lessors = beeone_app.assets.lease_return_lessors || {};

frappe.listview_settings["Leased Asset Return"] = {
	add_fields: ["posting_date", "posting_time", "organization", "lease", "amount", "deletion_mark", "docstatus"],
	order_by: "posting_date desc, posting_time desc",

	get_indicator(doc) {
		const status = { 0: ["Не проведено", "light-gray"], 1: ["Проведено", "blue"], 2: ["Скасовано", "red"] }[doc.docstatus];
		return [__(status[0]), status[1], "docstatus,=," + doc.docstatus];
	},

	// the lessors of the shown page are read in one call; the page is drawn again once
	refresh(listview) {
		const cache = beeone_app.assets.lease_return_lessors;
		const leases = [...new Set((listview.data || []).map((d) => d.lease).filter((l) => l && !(l in cache)))];
		if (!leases.length) return;
		frappe.db
			.get_list("Lease Agreement", { filters: { name: ["in", leases] }, fields: ["name", "counterparty"], limit: leases.length })
			.then((rows) => {
				leases.forEach((l) => (cache[l] = ""));
				(rows || []).forEach((r) => (cache[r.name] = r.counterparty || ""));
				listview.render_list();
			});
	},

	formatters: {
		lease(value, df, doc) {
			if (!value) return "";
			const lessor = beeone_app.assets.lease_return_lessors[value];
			const text = frappe.utils.escape_html(value);
			return lessor ? `${text} · ${frappe.utils.escape_html(lessor)}` : text;
		},
	},

	onload(listview) {
		const organization = frappe.meta.get_docfield("Leased Asset Return", "organization");
		if (organization) organization.in_standard_filter = 1;
	},
};
