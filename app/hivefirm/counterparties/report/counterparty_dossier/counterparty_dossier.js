// KNT-054: filters are registered in report metadata. KNT-055: parameter behaviour (params.py is the source).
const PARAMS = "hivefirm.counterparties.report.counterparty_dossier.params";
const CHOICE_FIELDS = ["counterparty", "organization", "contract"];
const CHANGE_FIELDS = ["counterparty", "organization", "date_from"];

function call(method, args) {
    return frappe.call({ method: `${PARAMS}.${method}`, args }).then((r) => r.message);
}

function open_context() {
    const route = frappe.get_route_options() || {};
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
    onload(report) {
        const ctx = open_context();
        report._dossier_choices = {};
        report._dossier_busy = false;
        call("get_defaults", { context: ctx }).then((defaults) => {
            for (const [field, value] of Object.entries(defaults)) {
                if (value !== null && value !== undefined) report.set_filter_value(field, value);
            }
            refresh_choices(report);
        });
        call("get_form_state", { context: ctx }).then((state) => {
            for (const field of state.hidden) set_df(report, field, { hidden: 1 });
            for (const field of state.read_only) set_df(report, field, { read_only: 1 });
            set_df(report, "date_to", { max_date: state.today });
        });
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
                        .finally(() => (report._dossier_busy = false));
                },
            });
        }
    },
};
