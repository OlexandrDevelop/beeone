// BUH-249: parameters, variants and colours of the accounting express check report.
const EXPRESS_REPORT = "beeone_app.ledger.report.accounting_express_check.accounting_express_check";
const EXPRESS_GROUPS = ["Документи", "Сальдо", "ПДВ", "Розрахунки", "Закриття", "Майно", "Резерви", "Гроші"];
const EXPRESS_VARIANTS = {
    "Повна перевірка": EXPRESS_GROUPS,
    "Перед закриттям місяця": ["Документи", "Сальдо", "Майно", "Резерви"],
};

frappe.query_reports["Accounting Express Check"] = {
    filters: [
        { fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization", reqd: 1 },
        {
            fieldname: "date_from",
            label: __("Period Start"),
            fieldtype: "Date",
            reqd: 1,
            default: frappe.datetime.month_start(),
        },
        { fieldname: "date_to", label: __("Period End"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end() },
        {
            fieldname: "check_groups",
            label: __("Check Groups"),
            fieldtype: "MultiSelectList",
            reqd: 1,
            default: EXPRESS_GROUPS,
            get_data: (text) =>
                frappe
                    .call({ method: `${EXPRESS_REPORT}.get_group_choices`, args: { txt: text || "" } })
                    .then((r) => r.message || []),
        },
    ],
    onload(report) {
        Object.keys(EXPRESS_VARIANTS).forEach((name) => {
            report.page.add_inner_button(__(name), () => {
                report.set_filter_value("check_groups", EXPRESS_VARIANTS[name]);
                report.refresh();
            }, __("Variant"));
        });
    },
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (column.fieldname === "severity" && data && data.severity_level) {
            const color = data.severity_level === "Помилка" ? "red" : "#e6b800";
            value = `<span style="color: ${color}; font-weight: 600">${value}</span>`;
        }
        return value;
    },
};
