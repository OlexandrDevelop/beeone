#!/usr/bin/env python3
"""Source/task semantic validator: focused exact contracts plus coarse gap report.

Runtime financial correctness, live tax law, and unreviewed source files remain
outside scope; a passing result is NOT full implementation coverage.
"""
import argparse
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BT = chr(96)
CONTRACTS = {
    "crm/ліди.md": {
        "owner": "CRM-006",
        "fields": """code lead_name is_company contact_name position main_phone main_email
        source stage status responsible expected_amount expected_close_date interest
        lost_reason counterparty converted_on created_on last_activity comment deletion_mark""".split(),
        "kinds": {"structure", "behavior", "checks", "processing", "status", "list"},
        "min_tests": 8, "literal": "title_field = lead_name",
    },
    "адміністрування/профілі-доступу.md": {
        "owner": "ADM-002",
        "fields": """profile_name description is_supplied supplied_id role_profile
        deletion_mark roles role access_kinds access_kind all_allowed idx""".split(),
        "kinds": {"structure", "data", "behavior", "checks", "list"},
        "min_tests": 6, "literal": "title_field = profile_name",
    },
    "пдв/податкова-накладна.md": {
        "owner": "PDV-005",
        "fields": """name posting_date posting_time operation_kind tax_invoice_kind
        organization counterparty contract invoice_number invoice_date first_event_kind
        base_document buyer_tin buyer_name buyer_branch currency exchange_rate
        no_invoice_reason erpn_status erpn_reg_number erpn_reg_date register_deadline
        signed_document total_base total_vat total_amount owner comment
        items idx item item_description uktzed_code uom qty price vat_rate base
        vat_amount total exemption_code source_row event_document
        bases document document_date document_amount document_vat""".split(),
        "kinds": {"structure", "basis", "behavior", "checks", "posting", "integration", "print"},
        "min_tests": 10, "literal": "erpn_status",
    },
    "звітність/декларація-пдв.md": {
        "owner": "ZVT-010",
        "fields": "organization periodicity year period_number report_type include_unregistered".split(),
        "kinds": {"structure", "report", "checks", "integration", "print"},
        "min_tests": 5, "literal": "vat_return",
    },
}
SIGNALS = {
    "## Поведінка полів": {"behavior", "checks"},
    "## Алгоритми": {"behavior", "processing", "report", "posting", "basis"},
    "## Перевірки при записі": {"checks"},
    "## Рухи по регістрах": {"posting"},
    "## Друковані форми": {"print"},
    "## Форми": {"list", "status", "behavior"},
}
IDENT_RE = re.compile(re.escape(BT) + r"([a-z][a-z0-9_]*)" + re.escape(BT))


def parse_task(text):
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        return None
    header = {}
    for line in m.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep:
            header[key.strip()] = value.strip()
    return header, m.group(2)


def work_identifiers(body):
    m = re.search(r"^## Що зробити\s*\n(.*?)(?=^## |\Z)", body, re.S | re.M)
    return set(IDENT_RE.findall(m.group(1) if m else ""))


def checklist_count(body):
    m = re.search(r"^## Тести\s*\n(.*?)(?=^## |\Z)", body, re.S | re.M)
    return len(re.findall(r"(?m)^- \[[ xX]\] ", m.group(1))) if m else 0


def read_tasks(root):
    result, errors = {}, []
    for p in sorted((root / "tasks").glob("*/*.md")):
        m = parse_task(p.read_text(encoding="utf-8"))
        if m is None:
            errors.append(f"{p.relative_to(root)}: frontmatter missing")
            continue
        meta, body = m
        tid = meta.get("id", "")
        if tid in result:
            errors.append(f"{tid}: duplicate task")
        result[tid] = (meta, body, p.relative_to(root))
    return result, errors


def inspect(root, wave_check=True):
    errors, debt = [], Counter()
    tasks, bad = read_tasks(root)
    errors.extend(bad)
    by_doc = defaultdict(list)
    for tid, (meta, body, path) in tasks.items():
        for item in meta.get("docs", "").split(","):
            item = item.strip().split("#", 1)[0]
            if item:
                by_doc[item].append((tid, meta.get("kind"), body))
    for source, contract in CONTRACTS.items():
        p = root / "docs" / source
        if not p.is_file():
            errors.append(f"docs/{source}: missing source")
            continue
        doc = p.read_text(encoding="utf-8")
        tid = contract["owner"]
        task = tasks.get(tid)
        if not task:
            errors.append(f"{tid}: structure task missing")
            continue
        meta, body, path = task
        if meta.get("kind") != "structure" or source not in meta.get("docs", ""):
            errors.append(f"{tid}: wrong structure owner")
        missing = sorted(set(contract["fields"]) - work_identifiers(body))
        if missing:
            errors.append(f"{tid}: fields absent from requirements: {', '.join(missing)}")
        normative = set(contract["fields"])
        if tid == "PDV-005":
            normative.discard("deletion_mark")  # platform-wide invariant, not in the local header table
        absent_source = sorted(normative - set(IDENT_RE.findall(doc)))
        if absent_source:
            errors.append(f"docs/{source}: original identifiers removed: {', '.join(absent_source)}")
        if contract["literal"] not in body:
            errors.append(f"{tid}: required exact contract phrase missing: {contract['literal']}")
        if checklist_count(body) < contract["min_tests"]:
            errors.append(f"{tid}: insufficient structure test assertions")
        kinds = {kind for _, kind, _ in by_doc[source]}
        for kind in sorted(contract["kinds"] - kinds):
            errors.append(f"docs/{source}: no task kind {kind}")
    # Security- and accounting-sensitive dependency invariants. A task that
    # depends only on a structure cannot claim that the source is implemented.
    mandatory = {
        "PDV-014": {"PDV-013", "ZVT-028", "ZVT-029"},
        "ZVT-024": {"PDV-013", "PDV-017"},
        "ZVT-026": {"ZVT-024", "ZVT-025", "ZVT-028"},
        "ZVT-029": {"ZVT-021", "ZVT-028"},
        "PDV-017": {"PDV-016", "PDV-004", "PDV-002"},
    }
    for tid, required in mandatory.items():
        task = tasks.get(tid)
        if task is None:
            errors.append(f"{tid}: missing critical tax task")
            continue
        found = {x.strip() for x in task[0].get("depends", "").split(",") if x.strip()}
        missing = sorted(required - found)
        if missing:
            errors.append(f"{tid}: required acceptance dependencies missing: {', '.join(missing)}")
    examples = []
    scanned = 0
    for p in sorted((root / "docs").glob("*/*.md")):
        if p.name == "README.md":
            continue
        scanned += 1
        doc = p.read_text(encoding="utf-8")
        path = p.relative_to(root / "docs").as_posix()
        kinds = {kind for _, kind, _ in by_doc[path]}
        missing = [heading[3:] for heading, allowed in SIGNALS.items()
                   if heading in doc and not (kinds & allowed)]
        if missing:
            debt[p.parent.name] += 1
            if len(examples) < 14:
                examples.append(f"{path}: {', '.join(missing)}")
    if wave_check:
        wave_file = root / "tasks/хвилі.md"
        if not wave_file.is_file():
            errors.append("tasks/хвилі.md absent")
        else:
            m = re.search(r"Усього задач: (\d+); виконано: (\d+); хвиль: (\d+)",
                          wave_file.read_text(encoding="utf-8"))
            if not m or int(m.group(1)) != len(tasks):
                errors.append("tasks/хвилі.md stale: rerun python3 tasks/check.py")
    return errors, {"tasks": len(tasks), "docs_scanned": scanned,
                    "audited_contracts": len(CONTRACTS),
                    "coverage_debt_by_module": dict(debt), "examples": examples}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    errors, result = inspect(args.root)
    print(f"Audited {result['audited_contracts']} exact source/task contracts; "
          f"tasks={result['tasks']} domain_docs={result['docs_scanned']}")
    for module, count in sorted(result["coverage_debt_by_module"].items()):
        print(f"COVERAGE DEBT {module}: {count} docs (heuristic; not full semantic audit)")
    for example in result["examples"]:
        print("WARNING:", example)
    for err in errors:
        print("ERROR:", err)
    print("NOT VERIFIED: runtime tests, complete semantic coverage, tax law, or accounting correctness")
    return int(bool(errors and args.strict))


if __name__ == "__main__":
    sys.exit(main())
