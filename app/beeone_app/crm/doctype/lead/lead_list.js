// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// CRM-018. Source of truth: docs/crm/ліди.md, «Форми», «Права».
// Access (RLS by «Відповідальний»), validations and state rules are server-side
// (beeone_app.crm.doctype.lead.lead); this file only presents the list and calls server actions.

const LEAD = "beeone_app.crm.doctype.lead.lead";
const DEFAULT_IDLE_DAYS = 14;
const CLOSED_STATUSES = ["converted", "lost"];

// Threshold «Без активності» comes from the setting «lead_idle_days», not a hard-coded constant.
function idle_days() {
	const value = cint(
		frappe.boot?.lead_idle_days ||
			frappe.defaults.get_global_default("lead_idle_days") ||
			frappe.defaults.get_user_default("lead_idle_days")
	);
	return value > 0 ? value : DEFAULT_IDLE_DAYS;
}

function idle_limit() {
	return frappe.datetime.add_days(frappe.datetime.now_datetime(), -idle_days());
}

function is_idle(doc) {
	if (CLOSED_STATUSES.includes(doc.status)) return false;
	const last = doc.last_activity || doc.creation;
	return !!last && last < idle_limit();
}

function add_filter(listview, condition) {
	listview.filter_area.add([["Lead", ...condition]]);
}

function new_linked(doctype, lead) {
	frappe.new_doc(doctype, { lead: lead });
}

function call_state(listview, lead, command, reason) {
	return frappe
		.call({ method: `${LEAD}.set_state`, args: { lead, command, reason } })
		.then(() => listview.refresh());
}

frappe.listview_settings["Lead"] = {
	add_fields: [
		"lead_name",
		"main_phone",
		"main_email",
		"source",
		"stage",
		"status",
		"responsible",
		"expected_amount",
		"last_activity",
		"deletion_mark",
	],
	hide_name_column: true,
	// Grouping by stage: the list is ordered by stage first.
	order_by: "stage asc, last_activity desc",

	// Marked for deletion are hidden by default and from the selection form.
	onload(listview) {
		if (!listview.filter_area.get().some((f) => f[1] === "deletion_mark")) {
			add_filter(listview, ["deletion_mark", "=", 0]);
		}
		// Filters stage / status / source / responsible are standard filters of the fields.
		listview.page.add_inner_button(
			__("My Leads"),
			() => {
				frappe.call({
					method: "frappe.client.get_list",
					args: {
						doctype: "Employee",
						filters: { user: frappe.session.user },
						fields: ["name"],
						limit_page_length: 0,
					},
					callback(r) {
						const names = (r.message || []).map((row) => row.name);
						listview.filter_area.remove("responsible");
						if (names.length) add_filter(listview, ["responsible", "in", names]);
						else frappe.show_alert({ message: __("No employee for the user"), indicator: "orange" });
					},
				});
			},
			__("Filters")
		);
		listview.page.add_inner_button(
			__("Without Activity"),
			() => {
				listview.filter_area.remove("last_activity");
				add_filter(listview, ["last_activity", "<", idle_limit()]);
				add_filter(listview, ["status", "not in", CLOSED_STATUSES]);
			},
			__("Filters")
		);
	},

	// Idle leads (> N days without activity) are highlighted.
	get_indicator(doc) {
		const colors = {
			new: "gray",
			in_progress: "blue",
			qualified: "green",
			converted: "purple",
			lost: "red",
		};
		if (is_idle(doc)) return [__("No activity"), "orange", "last_activity,<," + idle_limit()];
		return [__(frappe.utils.to_title_case(doc.status || "", true)), colors[doc.status] || "gray", "status,=," + doc.status];
	},

	// Item commands; every one runs the server action (CRM-015/CRM-016/CRM-017), which re-checks everything.
	onload_post_render(listview) {
		const run = (label, handler, condition) =>
			listview.page.add_actions_menu_item(label, () => {
				const names = listview.get_checked_items(true);
				if (names.length !== 1) {
					frappe.msgprint(__("Select exactly one lead"));
					return;
				}
				handler(names[0]);
			}, condition);

		run(__("New Event"), (lead) => new_linked("CRM Event", lead));
		run(__("New Task"), (lead) => new_linked("Task Entry", lead));
		run(__("Qualify"), (lead) => call_state(listview, lead, "qualify"));
		run(__("Convert to Counterparty"), (lead) =>
			frappe
				.call({ method: `${LEAD}.convert_to_counterparty`, args: { lead } })
				.then((r) => {
					listview.refresh();
					if (r.message) frappe.set_route("Form", "Counterparty", r.message);
				})
		);
		run(__("Lost"), (lead) =>
			frappe.prompt(
				{ fieldname: "reason", fieldtype: "Small Text", label: __("Lost Reason"), reqd: 1 },
				(values) => call_state(listview, lead, "lose", values.reason),
				__("Lost")
			)
		);
		run(__("Restore"), (lead) => call_state(listview, lead, "restore"));
	},

	// Selection form: only not marked for deletion; columns Name, Phone, Stage.
	get_form_link_filters() {
		return { deletion_mark: 0 };
	},
};
