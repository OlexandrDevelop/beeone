// FIN-003: filters and variants of the management balance sheet.
frappe.query_reports["Management Balance Sheet"] = {
    filters: [
        { fieldname: "as_of_date", label: __("As of Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
        { fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization" },
        { fieldname: "compare_date", label: __("Compare with Date"), fieldtype: "Date" },
        {
            fieldname: "amount_in",
            label: __("Show in"),
            fieldtype: "Select",
            options: "Валюта обліку\nВалюта розрахунків",
            default: "Валюта обліку",
            reqd: 1,
        },
        {
            fieldname: "expand_by",
            label: __("Expand by"),
            fieldtype: "Select",
            options: "Рахунки\nСубконто",
            default: "Рахунки",
            reqd: 1,
        },
        { fieldname: "include_current_result", label: __("Include Current Result"), fieldtype: "Check", default: 1 },
    ],
    formatter(value, row, column, data, default_formatter) {
        let text = default_formatter(value, row, column, data);
        if (!data) return text;
        const numeric = ["balance", "balance_compare", "change"].includes(column.fieldname);
        if (data.control && numeric) {
            // control row «Актив − Пасив»: green when equal, red when not
            const color = Math.abs(flt(data.balance)) < 0.005 ? "green" : "red";
            return `<span style="color:${color};font-weight:bold">${text}</span>`;
        }
        if (numeric && flt(value) < 0) text = `<span style="color:red">${text}</span>`;
        if (data.bold) text = `<b>${text}</b>`;
        return text;
    },
    after_datatable_render(datatable) {
        const wrapper = $(datatable.wrapper);
        wrapper.off("dblclick.fin305").on("dblclick.fin305", ".dt-cell", function () {
            const index = $(this).data("row-index");
            const row = (frappe.query_report.data || [])[index];
            if (!row || !row.account) return;
            const key = { account: row.account };
            if (row.subconto) key.subconto = row.label;
            frappe.call({
                method: "beeone_app.finance.report.management_balance_sheet.drilldown.drilldown",
                args: { row_key: key, filters: frappe.query_report.get_filter_values() },
                callback(r) {
                    const target = r.message;
                    if (!target) return;
                    if (target.report) {
                        frappe.route_options = target.filters;
                        frappe.set_route("query-report", target.report);
                    } else {
                        frappe.route_options = Object.assign({}, target.filters, {
                            name: ["in", target.entries.length ? target.entries : [""]],
                        });
                        frappe.set_route("List", target.doctype, "Report");
                    }
                },
            });
        });
    },
    onload(report) {
        const compare = report.get_filter("compare_date");
        const as_of = report.get_filter("as_of_date");
        const check = () => {
            const as_of_value = report.get_filter_value("as_of_date");
            const compare_value = report.get_filter_value("compare_date");
            if (as_of_value && as_of_value > frappe.datetime.get_today()) {
                frappe.msgprint(__("Дата балансу не може бути в майбутньому"));
                report.set_filter_value("as_of_date", frappe.datetime.get_today());
            } else if (compare_value && as_of_value && compare_value >= as_of_value) {
                frappe.msgprint(__("Дата порівняння має бути раніше за дату балансу"));
                report.set_filter_value("compare_date", "");
            }
        };
        [compare, as_of].forEach((f) => f && f.df && (f.df.onchange = check));
    },
};
