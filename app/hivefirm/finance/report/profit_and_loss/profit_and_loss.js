// FIN-006: filters are registered in report metadata; defaults depend on today's date.
frappe.query_reports["Profit And Loss"] = {
    onload(report) {
        const business_line = report.get_filter("business_line");
        if (business_line) {
            business_line.df.get_query = () => {
                let filters = {};
                frappe.call({
                    method: "hivefirm.finance.choice.business_line_query",
                    args: { filters: report.get_values() },
                    async: false,
                    callback: (r) => (filters = r.message || {}),
                });
                return { filters };
            };
        }
        report.set_filter_value("period_from", frappe.datetime.month_start());
        report.set_filter_value("period_to", frappe.datetime.month_end());
    },
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (data && data.bold) {
            value = `<b>${value}</b>`;
        }
        if (data && ["amount", "gross_profit", "net_result"].includes(column.fieldname) && flt(data[column.fieldname]) < 0) {
            value = `<span style="color: red">${value}</span>`;
        }
        return value;
    },
};
