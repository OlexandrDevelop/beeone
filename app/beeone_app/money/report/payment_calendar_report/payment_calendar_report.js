// GRO-321: red cash gap, orange overdue payments, balance chart, Excel/PDF export, control ratios.
const PCR = "beeone_app.money.report.payment_calendar_report.payment_calendar_report.";
const TONE_COLORS = { red: "#a50e0e", orange: "#e65100" };

frappe.query_reports["Payment Calendar Report"] = {
    formatter(value, row, column, data, default_formatter) {
        let html = default_formatter(value, row, column, data);
        const tone = data && data.tones && data.tones[column.fieldname];
        if (data && data.indent && column.fieldname === "label") {
            html = `<span style="padding-left: ${data.indent * 16}px">${html}</span>`;
        }
        if (tone && TONE_COLORS[tone]) {
            html = `<span style="color: ${TONE_COLORS[tone]}">${html}</span>`;
        }
        return html;
    },
    onload(report) {
        report.page.add_inner_button(__("Excel"), () => export_file(report, "xlsx"), __("Export"));
        report.page.add_inner_button(__("PDF"), () => export_file(report, "pdf"), __("Export"));
        report.page.add_inner_button(
            __("Verify"),
            () =>
                frappe.call({ method: PCR + "verify", args: { filters: report.get_values() } }).then((r) => {
                    const result = r.message || {};
                    const failed = (result.checks || []).filter((c) => !c.ok);
                    if (result.ok) {
                        frappe.msgprint(__("Control ratios are met"));
                    } else {
                        const lines = failed.map(
                            (c) => `${frappe.utils.escape_html(c.check)} ${frappe.utils.escape_html(c.period || "")}: ${c.expected} ≠ ${c.actual}`
                        );
                        frappe.msgprint({ title: __("Control ratios are broken"), indicator: "red", message: lines.join("<br>") });
                    }
                }),
            __("Check")
        );
    },
};

function export_file(report, file_type) {
    open_url_post(frappe.request.url, { cmd: PCR + "export_file", filters: JSON.stringify(report.get_values()), file_type });
}
