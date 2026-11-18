frappe.query_reports["Trial Balance"] = {
	filters: [
		{ fieldname: "period_from", label: __("Period From"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_start() },
		{ fieldname: "period_to", label: __("Period To"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end() },
		{ fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization" },
		{
			fieldname: "account", label: __("Account"), fieldtype: "Link", options: "Management Account",
			get_query: () => ({ filters: { deletion_mark: 0 } }),
			on_change: () => frappe.query_reports["Trial Balance"].apply_subconto_types(),
		},
		{ fieldname: "subconto_type_1", label: __("Subconto Type 1"), fieldtype: "Link", options: "DocType", hidden: 1 },
		{ fieldname: "subconto_1", label: __("Subconto 1"), fieldtype: "Dynamic Link", get_options: () => frappe.query_report.get_filter_value("subconto_type_1") },
		{ fieldname: "subconto_type_2", label: __("Subconto Type 2"), fieldtype: "Link", options: "DocType", hidden: 1 },
		{ fieldname: "subconto_2", label: __("Subconto 2"), fieldtype: "Dynamic Link", get_options: () => frappe.query_report.get_filter_value("subconto_type_2") },
		{ fieldname: "subconto_type_3", label: __("Subconto Type 3"), fieldtype: "Link", options: "DocType", hidden: 1 },
		{ fieldname: "subconto_3", label: __("Subconto 3"), fieldtype: "Dynamic Link", get_options: () => frappe.query_report.get_filter_value("subconto_type_3") },
		{ fieldname: "subconto_levels", label: __("Subconto Levels"), fieldtype: "Select", options: "0\n1\n2\n3", default: "1", reqd: 1 },
		{ fieldname: "show", label: __("Show"), fieldtype: "Select", options: "Обороти\nТільки сальдо\nОбороти і сальдо", default: "Обороти і сальдо", reqd: 1 },
		{ fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency" },
		{ fieldname: "show_off_balance", label: __("Show Off-Balance"), fieldtype: "Check", default: 0 },
		{ fieldname: "only_with_movement", label: __("Only With Movement"), fieldtype: "Check", default: 0 },
	],
	// Report variants: preset filters applied from the menu.
	variants: {
		"За рахунками": { subconto_levels: "0" },
		"З субконто": { subconto_levels: "1" },
		"По одному рахунку": { subconto_levels: "3" },
		"Розрахунки з контрагентами": { subconto_levels: "2" },
	},
	// Subconto types come from the account's subconto table (shared ones for a group); filters of unavailable ones are hidden.
	apply_subconto_types() {
		const report = frappe.query_report;
		const account = report.get_filter_value("account");
		const set = (types) => [1, 2, 3].forEach((i) => {
			const type = types[i - 1] || "";
			report.set_filter_value(`subconto_type_${i}`, type);
			report.set_filter_value(`subconto_${i}`, "");
			const field = report.get_filter(`subconto_${i}`);
			if (field) field.toggle(!!type);
		});
		if (!account) return set([]);
		frappe.call({
			method: "hivefirm.finance.report.trial_balance.trial_balance.get_subconto_types",
			args: { account },
			callback: (r) => set(r.message || []),
		});
	},
	onload(report) {
		Object.entries(this.variants).forEach(([label, values]) => {
			report.page.add_inner_button(__(label), () => {
				Object.entries(values).forEach(([name, value]) => report.set_filter_value(name, value));
				report.refresh();
			}, __("Variant"));
		});
	},
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (data && data.bold) value = `<b>${value}</b>`;
		return value;
	},
};
