"""Layer 1 of the report tests: every report of the app is built, as the browser does it, with the default filters
and with every option of every Select filter and both states of every Check filter (one scenario each).

The reports are listed from the database (Report of a beeone_app module, Script or Query Report); the filters are
read from the report .js (what the browser uses), falling back to the filters of the Report record.
A scenario that fails because of a report defect is listed in EXPECTED_FAILURES: it is not fixed here.
"""

import json
import os
import shutil
import subprocess
import unittest

import frappe
from frappe.utils import add_days, add_months, get_first_day, get_last_day, nowdate

from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.reports import dataset
from beeone_app.tests.reports.expected_failures import EXPECTED_FAILURES

# Evaluates the .js of the reports with a stubbed `frappe` and prints {report name: [filters]} as JSON.
NODE_SCRIPT = r"""
const fs = require("fs"), vm = require("vm");
const today = process.argv[1], files = JSON.parse(process.argv[2]);
const d = (s) => new Date(s + "T00:00:00Z"), iso = (x) => x.toISOString().slice(0, 10);
const quiet = new Proxy(function () {}, { get: (t, k) => (k === Symbol.toPrimitive ? () => "" : quiet), apply: () => quiet });
const out = {};
const frappeStub = {
	query_reports: new Proxy(out, { set: (t, k, v) => { t[k] = v; return true; } }),
	datetime: {
		get_today: () => today, nowdate: () => today,
		month_start: () => today.slice(0, 7) + "-01",
		year_start: () => today.slice(0, 4) + "-01-01",
		year_end: () => today.slice(0, 4) + "-12-31",
		month_end: () => iso(new Date(Date.UTC(+today.slice(0, 4), +today.slice(5, 7), 0))),
		add_days: (s, n) => { const x = d(s || today); x.setUTCDate(x.getUTCDate() + n); return iso(x); },
		add_months: (s, n) => { const x = d(s || today); x.setUTCMonth(x.getUTCMonth() + n); return iso(x); },
	},
	defaults: { get_user_default: () => undefined, get_default: () => undefined },
	boot: { sysdefaults: {} }, session: { user: "Administrator" },
};
const ctx = { frappe: new Proxy(frappeStub, { get: (t, k) => (k in t ? t[k] : quiet) }), __: (x) => x, $: quiet, jQuery: quiet,
	window: quiet, document: quiet, flt: (x) => parseFloat(x) || 0, cint: (x) => parseInt(x) || 0, cstr: (x) => (x == null ? "" : String(x)),
	console, setTimeout: () => {}, locals: {}, __proto__: null };
const result = {};
for (const f of files) {
	const sandbox = vm.createContext({ ...ctx });
	for (const k of Object.keys(out)) delete out[k];
	try { vm.runInContext(fs.readFileSync(f, "utf8"), sandbox, { timeout: 5000 }); } catch (e) { result[f] = { error: String(e) }; continue; }
	const names = Object.keys(out);
	result[f] = names.length ? { filters: Array.isArray(out[names[0]].filters) ? JSON.parse(JSON.stringify(out[names[0]].filters)) : null } : { error: "no query_reports entry" };
}
console.log(JSON.stringify(result));
"""


def _node():
    return shutil.which("node") or "/home/frappe/.nvm/current/bin/node"


def _report_js(report):
    module_path = frappe.get_module_path(report["module"])
    name = frappe.scrub(report["name"])
    folder = os.path.join(module_path, "report", name)
    if not os.path.isdir(folder) and "&" in name:
        for cand in (name.replace("&", "n"), name.replace("&", "_"), name.replace("&", "")):
            alt_folder = os.path.join(module_path, "report", cand)
            if os.path.isdir(alt_folder):
                folder = alt_folder
                name = cand
                break
    return os.path.join(folder, name + ".js")


def list_reports():
    modules = frappe.get_all("Module Def", filters={"app_name": "beeone_app"}, pluck="name")
    return frappe.get_all(
        "Report",
        filters={"module": ["in", modules], "report_type": ["in", ["Script Report", "Query Report"]], "disabled": 0},
        fields=["name", "module", "report_type"],
        order_by="name",
        limit=0,
    )


def read_js_filters(reports):
    """{report name: filters evaluated from the .js, or None when the report has no .js or it cannot be read}."""
    files = {r["name"]: _report_js(r) for r in reports if os.path.exists(_report_js(r))}
    if not files:
        return {}
    proc = subprocess.run([_node(), "-e", NODE_SCRIPT, nowdate(), json.dumps(list(files.values()))],
                          capture_output=True, text=True, timeout=120)
    if proc.returncode:
        raise RuntimeError("node failed to read the report filters: " + proc.stderr[-500:])
    parsed = json.loads(proc.stdout)
    for path, data in parsed.items():
        if "error" in data:
            raise RuntimeError(f"cannot read the filters of {path}: {data['error']}")
    return {name: parsed[path].get("filters") for name, path in files.items()}


def select_options(flt):
    options = flt.get("options") or []
    if isinstance(options, str):
        options = options.split("\n")
    return [o["value"] if isinstance(o, dict) else o for o in options]


def first_value(flt, values):
    """A value of a required filter without default: the first existing one."""
    kind, options = flt.get("fieldtype"), flt.get("options")
    if kind == "Select":
        return next((o for o in select_options(flt) if o), None)
    if kind == "Link" and options:
        return frappe.db.get_value(options, {}, "name", order_by="creation asc")
    if kind == "Dynamic Link" and values.get(options):
        return frappe.db.get_value(values[options], {}, "name", order_by="creation asc")
    if kind == "Date":
        return nowdate()
    if kind == "Int":
        return 1
    if kind == "Check":
        return 0
    if kind == "MultiSelectList" and options:
        found = frappe.db.get_value(options, {}, "name", order_by="creation asc")
        return [found] if found else None
    return None


def _quarter_end(ds):
    return f"{nowdate()[:4]}-09-30"


# filters every report with them needs: the accounting currency, a cash box, a planning scenario
COMMON_FILL = {
    "scenario": lambda ds: ds.scenario,
    "cash_box": lambda ds: ds.cash_boxes[0],
}
# what a report needs and cannot guess: {report: {fieldname: value of the test data}}
REPORT_FILL = {
    # The required year has no metadata default; 1 is not a reporting year.
    "EP FOP Return": {"year": lambda ds: int(nowdate()[:4]), "period_number": lambda ds: 1},
    "EP LLC Return": {"year": lambda ds: int(nowdate()[:4]), "period_number": lambda ds: 1},
    "Property Income Return": {"year": lambda ds: int(nowdate()[:4])},
    "Profit Tax Return": {"year": lambda ds: int(nowdate()[:4]), "period_number": lambda ds: 1},
    "Cash Book": {"currency": lambda ds: ds.currencies[0]},
    "VAT Return": {"year": lambda ds: int(nowdate()[:4]), "period_number": lambda ds: int(nowdate()[5:7])},
    "Income Expense Cash Report": {"organization": lambda ds: ds.fop},
    "Income Statement F2": {"report_date": _quarter_end},
    "Tax Differences Report": {"date_to": _quarter_end},
    "Ledger Account Card": {"account": lambda ds: "361"},
    "Ledger Account Trial Balance": {"account": lambda ds: "361"},
    "Trial Balance": {"account": lambda ds: ds.management_account},
    "Serial Number History": {"item": lambda ds: ds.items[0]},
    "Payslip": {"department": lambda ds: ds.department},
}
# reports for the individual entrepreneur of the test data only (the cash method)
ONE_ORGANIZATION = {"Income Expense Cash Report"}
# a scenario whose option is valid only together with another filter: {(report, scenario): {fieldname: value}}
SCENARIO_FILL = {
    ("Price List", "only_in_stock=1"): {"warehouse": lambda ds: ds.warehouses[0]},
    # docs/роботи-і-послуги/звіт-завантаження-ресурсів.md:19: «година» — період не більше 92 днів
    ("Resource Load Report", "granularity='Hour'"): {"date_from": lambda ds: add_days(nowdate(), -6)},
    # docs/фінанси/звіт-баланс.md: settlement-currency view requires one currency account.
    ("Management Balance Sheet", "amount_in='Валюта розрахунків'"): {
        "organization": lambda ds: ds.single_currency_org,
    },
    ("Warehouse Stock Report", "variant='Очікуване'"): {"show_pending": lambda ds: 1},
    ("Ledger Account Trial Balance", "variant='Запаси за складами'"): {"account": lambda ds: "281"},
    ("Ledger Account Trial Balance", "variant='Запаси за партіями'"): {"account": lambda ds: "281"},
    # docs/бухоблік/звіт-осв*.md, звіт-картка-рахунку.md («Сума»): without any indicator the report is not built,
    # «Сума» off goes with «Кількість» (281 keeps the quantity, 361 does not)
    ("Ledger Account Card", "with_amount=0"): {"account": lambda ds: "281", "with_quantity": lambda ds: 1},
    ("Ledger Account Trial Balance", "with_amount=0"): {"account": lambda ds: "281", "with_quantity": lambda ds: 1},
    ("Ledger Subconto Trial Balance", "with_amount=0"): {"with_quantity": lambda ds: 1},
    ("Ledger Trial Balance", "with_amount=0"): {"with_quantity": lambda ds: 1},
    # the quarterly return is for the single tax payers of the third group
    ("VAT Return", "periodicity='quarter'"): {"organization": lambda ds: ds.fop, "period_number": lambda ds: 3},
}


def default_filters(report, filters, ds):
    """The filters the browser sends first: the defaults, a required one without default gets the first value.

    What every report rejects when empty is what a user always picks first: the organization (the first of the
    test data) and the dates of the period (the start of the year / today). What a report needs and cannot guess
    (an account, a scenario, a cash box of the organization...) is in REPORT_FILL."""
    orgs = ds.orgs
    values = {}
    for flt in filters:
        if flt.get("fieldtype") in ("HTML", "Button", "Section Break", "Column Break"):
            continue
        if flt.get("default") not in (None, ""):
            values[flt["fieldname"]] = nowdate() if flt["default"] == "Today" else flt["default"]
    names = {f["fieldname"] for f in filters}
    for source in (COMMON_FILL, REPORT_FILL.get(report, {})):
        for name, make in source.items():
            if name in names:
                values[name] = make(ds)
    for flt in filters:
        name, kind = flt["fieldname"], flt.get("fieldtype")
        if values.get(name) not in (None, ""):
            continue
        if flt.get("options") == "Organization" and orgs and "organization" in name:
            values[name] = [orgs[0]] if kind == "MultiSelectList" else orgs[0]
        elif kind == "Date":
            from_like = any(w in name for w in ("from", "start", "begin"))
            values[name] = f"{nowdate()[:4]}-01-01" if from_like else nowdate()
    for flt in filters:
        if flt.get("reqd") and values.get(flt["fieldname"]) in (None, ""):
            found = first_value(flt, values)
            if found is not None:
                values[flt["fieldname"]] = found
    return values


def scenarios(report, filters):
    """[(scenario id, change of the defaults)]: the defaults, each Select option, each state of each Check and
    the second organization. A change is ("set", fieldname, value), ("unset", fieldname) or ("org", fieldname)."""
    result = [("default", None)]
    for flt in filters:
        name, kind = flt["fieldname"], flt.get("fieldtype")
        if flt.get("options") == "Organization" and "organization" in name and kind in ("Link", "MultiSelectList"):
            if report not in ONE_ORGANIZATION:
                result.append((f"{name}=second organization", ("org", name)))
        elif kind == "Select":
            for option in select_options(flt):
                result.append((f"{name}={option!r}", ("unset", name) if option == "" else ("set", name, option)))
        elif kind == "Check":
            for state in (0, 1):
                result.append((f"{name}={state}", ("set", name, state)))
    return result


def scenario_values(report, scenario, filters, change, ds):
    orgs = ds.orgs
    values = default_filters(report, filters, ds)
    if change is None:
        return values
    if change[0] == "set":
        values[change[1]] = change[2]
    elif change[0] == "unset":
        values.pop(change[1], None)
    else:
        multi = next(f for f in filters if f["fieldname"] == change[1]).get("fieldtype") == "MultiSelectList"
        current = values.get(change[1])
        other = orgs[1] if (current[0] if isinstance(current, list) else current) == orgs[0] else orgs[0]
        values[change[1]] = [other] if multi else other
        if "cash_box" in values:
            values["cash_box"] = ds.cash_boxes[orgs.index(other)]
    values.update({k: make(ds) for k, make in SCENARIO_FILL.get((report, scenario), {}).items()})
    return values


def check_result(result, report):
    assert isinstance(result, dict), f"result is {type(result).__name__}, not a dict"
    columns = result.get("columns")
    assert columns, "columns are empty"
    names = [c.get("fieldname") for c in columns if isinstance(c, dict)]
    assert len(names) == len(set(names)), f"duplicate column fieldnames: {names}"
    for number, line in enumerate(result.get("result") or []):
        if isinstance(line, (list, tuple)):
            assert len(line) == len(columns), f"row {number} has {len(line)} fields for {len(columns)} columns"
        else:
            assert isinstance(line, dict), f"row {number} is {type(line).__name__}"
    frappe.as_json(result)  # the response must serialize, a total row included


def _make_test(report, scenario, filters, change):
    def test(self):
        values = scenario_values(report, scenario, filters, change, self.dataset)
        self.run_scenario(report, scenario, values)

    note = EXPECTED_FAILURES.get((report, scenario))
    return unittest.expectedFailure(test) if note else test


def _generate():
    reports = list_reports()
    js_filters = read_js_filters(reports)
    for report in reports:
        filters = js_filters.get(report["name"])
        if filters is None:
            # no filters in the .js: the browser takes the filters of the report metadata
            filters = [
                {"fieldname": f.fieldname, "fieldtype": f.fieldtype, "options": f.options, "default": f.default,
                 "reqd": f.mandatory}
                for f in frappe.get_doc("Report", report["name"]).filters
            ]
        for number, (scenario, change) in enumerate(scenarios(report["name"], filters)):
            name = f"test_{frappe.scrub(report['name'])}__{number:03d}"
            test = _make_test(report["name"], scenario, filters, change)
            test.__doc__ = f"{report['name']}: {scenario}"
            setattr(TestReportsSmoke, name, test)


class TestReportsSmoke(BeeOneTestCase):
    dataset = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        frappe.set_user("Administrator")
        TestReportsSmoke.dataset = dataset.build()

    def tearDown(self):  # the dataset lives for the whole class: only the class cleanup rolls back
        unittest.TestCase.tearDown(self)

    def run_scenario(self, report, scenario, values):
        shown = f"report {report!r}, scenario {scenario}, filters {json.dumps(values, ensure_ascii=False)}"
        frappe.db.savepoint("report_scenario")
        try:
            result = frappe.desk.query_report.run(report, filters=json.dumps(values), ignore_prepared_report=True)
            check_result(result, report)
        except Exception as exc:
            frappe.db.rollback(save_point="report_scenario")
            # frappe logs a failed report with log_error: after a failed SQL it raises InFailedSqlTransaction and
            # hides the cause, so the whole chain is shown
            chain, link = [], exc
            while link is not None and len(chain) < 4:
                chain.append(f"{type(link).__name__}: {str(link).strip()[:300]}")
                link = link.__context__
            raise AssertionError(f"{shown}: " + " <- caused by: ".join(chain)) from exc


    def test_dataset_is_built(self):
        ds = self.dataset
        self.assertGreaterEqual(len(ds.orgs), 2)
        self.assertGreaterEqual(len(ds.warehouses), 2)
        self.assertEqual(ds.failed_steps, {}, "dataset steps that could not be built")

    def test_management_balance_rejects_mixed_currencies(self):
        from beeone_app.finance.report.management_balance_sheet.management_balance_sheet import execute, MIXED_CURRENCY

        with self.assertRaises(frappe.ValidationError) as error:
            execute({"organization": self.dataset.orgs[0], "as_of_date": nowdate(),
                     "amount_in": "Валюта розрахунків"})
        self.assertIn(MIXED_CURRENCY, str(error.exception))

    def test_all_reports_are_covered(self):
        listed = {r["name"] for r in list_reports()}
        generated = {getattr(f, "__doc__", "").split(": ")[0] for n, f in vars(TestReportsSmoke).items()
                     if n.startswith("test_") and "__" in n}
        self.assertTrue(listed)
        self.assertEqual(listed - generated, set())


_generate()
