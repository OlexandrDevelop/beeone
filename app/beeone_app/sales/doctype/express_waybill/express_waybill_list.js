// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

frappe.listview_settings["Express Waybill"] = {
	add_fields: ["state", "number", "cod_enabled", "cod_amount"],
	get_indicator(doc) {
		const colors = { draft: "gray", created: "blue", in_transit: "blue", arrived: "yellow", received: "green", refused: "red", returned: "orange", cancelled: "gray" };
		return [__(frappe.model.unscrub(doc.state)), colors[doc.state] || "gray", "state,=," + doc.state];
	},
};
