// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Leased Asset Receipt list (MAI-064): date, number, lease, lessor, kind, amount; standard states
// (Чернетка → Проведено → Скасовано). The lessor comes from the lease agreement and is cached on the loaded rows.

frappe.listview_settings["Leased Asset Receipt"] = {
	add_fields: ["posting_date", "lease", "operation_kind", "amount", "organization", "docstatus"],
	get_indicator(doc) {
		if (doc.docstatus === 1) return [__("Проведено"), "green", "docstatus,=,1"];
		if (doc.docstatus === 2) return [__("Скасовано"), "red", "docstatus,=,2"];
		return [__("Чернетка"), "red", "docstatus,=,0"];
	},
	onload(listview) {
		const organization = frappe.meta.get_docfield("Leased Asset Receipt", "organization");
		if (organization) organization.in_standard_filter = 1;
	},
	refresh(listview) {
		const rows = (listview.data || []).filter((d) => d.__lessor === undefined && d.lease);
		if (!rows.length) return;
		frappe
			.call({
				method: "frappe.client.get_list",
				args: {
					doctype: "Lease Agreement",
					fields: ["name", "counterparty"],
					filters: { name: ["in", [...new Set(rows.map((d) => d.lease))]] },
					limit_page_length: 0,
				},
			})
			.then((r) => {
				const lessors = {};
				(r.message || []).forEach((l) => (lessors[l.name] = l.counterparty || ""));
				rows.forEach((d) => (d.__lessor = lessors[d.lease] || ""));
				listview.render_list();
			});
	},
	formatters: {
		lease(value, df, doc) {
			const link = frappe.form.get_formatter("Link")(value, df, {}, doc);
			return doc && doc.__lessor ? `${link} — ${frappe.utils.escape_html(doc.__lessor)}` : link;
		},
	},
};
