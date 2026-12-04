// KNT-054: filters are registered in report metadata. KNT-055: parameter behaviour (params.py is the source).
const PARAMS = "beeone_app.counterparties.report.counterparty_dossier.params";
const CHOICE_FIELDS = ["counterparty", "organization", "contract"];
const DOSSIER = "beeone_app.counterparties.dossier";
const CHANGE_FIELDS = ["counterparty", "organization", "date_from"];

function call(method, args) {
    return frappe.call({ method: `${PARAMS}.${method}`, args }).then((r) => r.message);
}

function dossier_call(method, args) {
    return frappe.call({ method: `${DOSSIER}.${method}`, args }).then((r) => r.message);
}

// KNT-061: the double click opens the source: a report with filters or the record itself
function open_target(target) {
    if (!target) return;
    if (target.report) {
        frappe.set_route("query-report", target.report, target.filters || {});
    } else if (target.doctype && target.name) {
        frappe.set_route("Form", target.doctype, target.name);
    }
}

function drill(report, section, row, column) {
    dossier_call("get_drill_target", {
        section,
        row: row || null,
        filters: report.get_filter_values(),
        column: column || null,
    }).then(open_target);
}

function export_file(report, file_type) {
    const filters = encodeURIComponent(JSON.stringify(report.get_filter_values()));
    window.open(`/api/method/${DOSSIER}.export_file?filters=${filters}&file_type=${file_type}`);
}

function add_variants_menu(report) {
    dossier_call("get_variants").then((names) => {
        for (const name of names) {
            report.page.add_inner_button(
                name,
                () => {
                    dossier_call("get_variant_filters", { name, filters: report.get_filter_values() }).then((filters) => {
                        for (const [field, value] of Object.entries(filters)) {
                            if (report.get_filter_value(field) !== value) report.set_filter_value(field, value);
                        }
                        report.refresh();
                    });
                },
                __("Variant")
            );
        }
    });
}

function open_context() {
    const route = Object.assign({}, frappe.utils.get_query_params(), frappe.route_options || {});
    return {
        counterparty: route.counterparty,
        contract: route.contract,
        source: route.source,
        pinned: route.pinned ? 1 : 0,
    };
}

function set_df(report, field, props) {
    const filter = report.get_filter(field);
    if (!filter) return;
    Object.assign(filter.df, props);
    filter.refresh();
}

// choice limits are fetched on the server and cached for the synchronous get_query
function refresh_choices(report) {
    for (const field of CHOICE_FIELDS) {
        call("get_choice_filters", { field, filters: report.get_filter_values() }).then((f) => {
            report._dossier_choices[field] = f;
        });
    }
}

frappe.query_reports["Counterparty Dossier"] = {
    // conditional formatting by the `style` mark of a row (see dossier.style)
    formatter(value, row, column, data, default_formatter) {
        const result = default_formatter(value, row, column, data);
        const marks = ((data && data.style) || "").split(" ");
        if (marks.includes("red")) return `<span style="color:#c00000">${result}</span>`;
        if (marks.includes("muted")) return `<span style="color:#808080">${result}</span>`;
        if (marks.includes("bold")) return `<b>${result}</b>`;
        return result;
    },
    drill_down(report, section, row, column) {
        drill(report, section, row, column);
    },
    onload(report) {
        const ctx = open_context();
        report._dossier_choices = {};
        report._dossier_busy = false;
        call("get_defaults", { context: ctx }).then((defaults) => {
            for (const [field, value] of Object.entries(defaults)) {
                let v = value;
                if (Array.isArray(v)) v = v.join("\n");
                if (v !== null && v !== undefined) report.set_filter_value(field, v);
            }
            refresh_choices(report);
        });
        call("get_form_state", { context: ctx }).then((state) => {
            for (const field of state.hidden) set_df(report, field, { hidden: 1 });
            for (const field of state.read_only) set_df(report, field, { read_only: 1 });
            set_df(report, "date_to", { max_date: frappe.datetime.str_to_obj(state.today) });
        });
        add_variants_menu(report);
        report.page.add_inner_button(__("Check"), () =>
            dossier_call("run_verify", { filters: report.get_filter_values() }).then((messages) =>
                frappe.msgprint(messages.length ? messages.join("<br>") : __("Everything matches"))
            )
        );
        report.page.add_inner_button(__("Export to Excel"), () => export_file(report, "xlsx"), __("Actions"));
        report.page.add_inner_button(__("Export to PDF"), () => export_file(report, "pdf"), __("Actions"));
        // "Відкріпити": the counterparty becomes editable
        report.page.add_inner_button(__("Unpin"), () => set_df(report, "counterparty", { read_only: 0 }));
        for (const field of CHOICE_FIELDS) {
            set_df(report, field, { get_query: () => ({ filters: report._dossier_choices[field] || {} }) });
        }
        // consistency on change; the result is rebuilt only by the "Сформувати" command
        for (const field of CHANGE_FIELDS) {
            set_df(report, field, {
                onchange() {
                    if (report._dossier_busy) return;
                    report._dossier_busy = true;
                    call("filter_changed", { filters: report.get_filter_values(), field })
                        .then((filters) => {
                            for (const [name, value] of Object.entries(filters)) {
                                if (report.get_filter_value(name) !== value) report.set_filter_value(name, value);
                            }
                            refresh_choices(report);
                        })
                        .then(
                            () => (report._dossier_busy = false),
                            () => (report._dossier_busy = false)
                        );
                },
            });
        }
    },
};
