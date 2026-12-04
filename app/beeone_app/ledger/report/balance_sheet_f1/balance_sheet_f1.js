// BUH-014: filters of the financial statement F1 «Баланс».
// BUH-150: statement_form follows the ledger policy; warning about unclosed months.
const form_method = "beeone_app.ledger.report.balance_sheet_f1.balance_sheet_f1_form.";

function apply_policy_form(name) {
    const report = frappe.query_report;
    return frappe
        .call({ method: form_method + "on_filter_change", args: { filters: report.get_filter_values(), name } })
        .then((r) => {
            const form = (r.message || {}).statement_form;
            if (form && form !== report.get_filter_value("statement_form")) {
                return report.set_filter_value("statement_form", form);
            }
        })
        .then(() => report.refresh());
}

function show_period_warning(report) {
    const filters = report.get_filter_values(true) || {};
    report.page.main.find(".period-warning").remove();
    if (!filters.organization || !filters.report_date) return;
    frappe.call({ method: form_method + "period_warning", args: { filters } }).then((r) => {
        report.page.main.find(".period-warning").remove();
        if (r.message) {
            $(`<div class="period-warning alert alert-warning"></div>`).text(r.message).prependTo(report.page.main.find(".report-wrapper").parent());
        }
    });
}
const quarter_ends = ["03-31", "06-30", "09-30", "12-31"];

function last_completed_quarter_end() {
    const today = frappe.datetime.get_today();
    const year = parseInt(today.slice(0, 4));
    const candidates = quarter_ends.map((md) => `${year}-${md}`).reverse();
    return candidates.find((d) => d < today) || `${year - 1}-12-31`;
}

frappe.query_reports["Balance Sheet F1"] = {
    filters: [
        {
            fieldname: "organization",
            label: __("Organization"),
            fieldtype: "Link",
            options: "Organization",
            reqd: 1,
            default: frappe.defaults.get_user_default("Organization"),
            on_change: () => apply_policy_form("organization"),
        },
        {
            fieldname: "report_date",
            label: __("Report Date"),
            fieldtype: "Date",
            reqd: 1,
            default: last_completed_quarter_end(),
            on_change: () => apply_policy_form("report_date"),
        },
        {
            fieldname: "statement_form",
            label: __("Statement Form"),
            fieldtype: "Select",
            options: "full\nsmall\nmicro",
            reqd: 1,
        },
        { fieldname: "unit", label: __("Unit"), fieldtype: "Select", options: "тис. грн\nгрн", default: "тис. грн", reqd: 1 },
    ],
    after_datatable_render(datatable) {
        show_period_warning(frappe.query_report);
    },
    onload(report) {
        const date_filter = report.get_filter("report_date");
        if (date_filter && date_filter.df) {
            date_filter.df.onchange = () => {
                const value = report.get_filter_value("report_date");
                if (value && !quarter_ends.includes(value.slice(5))) {
                    frappe.msgprint(__("Звітна дата має бути кінцем кварталу"));
                    report.set_filter_value("report_date", last_completed_quarter_end());
                }
            };
        }
    },
};
