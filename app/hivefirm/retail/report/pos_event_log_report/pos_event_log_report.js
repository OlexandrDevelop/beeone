// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Журнал дій каси» (ROZ-301): commands «Сеанс повністю» and «Лише помилки» (docs/роздріб/журнал-дій-каси.md).
frappe.query_reports["POS Event Log Report"] = {
	onload(report) {
		report.page.add_inner_button(__("Сеанс повністю"), () => {
			const selected = report.get_filter_value("session_id") || (report.data || []).find((x) => x.session_id)?.session_id;
			if (!selected) return frappe.msgprint(__("Вкажіть сеанс РМК або виберіть рядок з сеансом"));
			report.set_filter_value({ session_id: selected, level: "", event: "", text: "", errors_only: 0 });
		});
		report.page.add_inner_button(__("Лише помилки"), () => report.set_filter_value("errors_only", 1));
	},
};
