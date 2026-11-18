// BUH-010: parameters of the ledger journal.
frappe.query_reports["Ledger Journal"] = {
    filters: [
        { fieldname: "date_from", label: __("Period Start"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_start() },
        { fieldname: "date_to", label: __("Period End"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end() },
        {
            fieldname: "organizations",
            label: __("Organizations"),
            fieldtype: "MultiSelectList",
            options: "Organization",
            reqd: 1,
            get_data: (text) =>
                frappe.call({
                    method: "hivefirm.ledger.report.ledger_journal.ledger_journal.get_organization_choices",
                    args: { txt: text || "" },
                }).then((r) => r.message || []),
        },
        {
            fieldname: "account_dr",
            label: __("Debit Account"),
            fieldtype: "MultiSelectList",
            options: "Ledger Account",
            get_data: (text) => frappe.db.get_link_options("Ledger Account", text),
        },
        {
            fieldname: "account_cr",
            label: __("Credit Account"),
            fieldtype: "MultiSelectList",
            options: "Ledger Account",
            get_data: (text) => frappe.db.get_link_options("Ledger Account", text),
        },
        {
            fieldname: "registrar_type",
            label: __("Document Type"),
            fieldtype: "Link",
            options: "DocType",
            get_query: () => ({
                query: "hivefirm.ledger.report.ledger_journal.ledger_journal.registrar_type_query",
            }),
        },
        { fieldname: "registrar", label: __("Document"), fieldtype: "Dynamic Link", options: "registrar_type" },
        { fieldname: "rule_code", label: __("Rule Code"), fieldtype: "Data" },
        { fieldname: "manual_only", label: __("Manual Only"), fieldtype: "Check", default: 0 },
        { fieldname: "subconto_value", label: __("Subconto Value"), fieldtype: "Data" },
        { fieldname: "limit", label: __("Row Limit"), fieldtype: "Int", reqd: 1, default: 5000 },
    ],
    onload(report) {
        const apply_state = () =>
            frappe
                .call({
                    method: "hivefirm.ledger.report.ledger_journal.ledger_journal_form.params_state",
                    args: { filters: report.get_values() },
                })
                .then((r) => {
                    Object.entries(r.message || {}).forEach(([name, state]) => {
                        const f = report.get_filter(name);
                        if (!f) return;
                        f.df.read_only = state.read_only;
                        f.refresh();
                    });
                });
        const registrar = report.get_filter("registrar");
        if (!registrar || !registrar.df) return;
        registrar.df.onchange = apply_state;
        // opened from the document movements or a closing step: filters come in route options
        if (frappe.route_options && frappe.route_options.registrar) setTimeout(apply_state, 0);
    },
};
