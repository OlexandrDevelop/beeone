#!/usr/bin/env python3
"""Read source requirements from docs, never from task expectations or code.

This is a structural tripwire, NOT proof of business correctness. Unparseable
contracts fail closed. Behavior, RLS and migrations require independent review
and runtime evidence. --report can inventory an incomplete implementation.
"""
import argparse
import json
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SYSTEM_FIELDS = {"name", "idx", "owner", "creation", "modified", "modified_by", "docstatus"}
TREE_FIELDS = {"lft", "rgt", "old_parent"}


def tables(text):
    """Parse Markdown tables with escaped pipes; return heading + rows."""
    heading, rows = "", []
    for line in text.splitlines() + [""]:
        if line.startswith("#"):
            if rows:
                yield heading, rows
                rows = []
            heading = line.lstrip("# ")
        elif line.startswith("|"):
            cells = [s.strip() for s in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
            if not all(re.fullmatch(r"[: -]+", c) for c in cells):
                rows.append(cells)
        elif rows:
            yield heading, rows
            rows = []


def field_tables(text):
    result = []
    for heading, rows in tables(text):
        header = rows[0]
        if "Ідентифікатор" not in header or "Тип" not in header:
            continue
        ident, typ = header.index("Ідентифікатор"), header.index("Тип")
        for row in rows[1:]:
            if max(ident, typ) >= len(row):
                continue
            m = re.fullmatch(r"`([a-z_][a-z0-9_]*)`", row[ident])
            if m:
                result.append((heading, m[1], row[typ]))
    return result


def required_fields(text):
    result = set()
    for _, rows in tables(text):
        header = rows[0]
        required = next((i for i, c in enumerate(header) if c in {"Обов'язкове", "Обов’язкове"}), None)
        if required is None or "Ідентифікатор" not in header:
            continue
        ident = header.index("Ідентифікатор")
        for row in rows[1:]:
            if len(row) <= max(ident, required):
                continue
            if row[required] == "так":
                result.update(re.findall(r"`([a-z_][a-z0-9_]*)`", row[ident]))
    return result


def enum_options(doc, source_type):
    if not source_type.startswith("Перерахування:"):
        return None
    title = source_type.split(":", 1)[1].split(" (")[0].strip().casefold()
    path = doc.parent / "перерахування.md"
    if not path.is_file():
        return None
    for heading, rows in tables(path.read_text()):
        if heading.split(" (`")[0].strip().casefold() != title:
            continue
        if "Ідентифікатор" not in rows[0]:
            continue
        ident = rows[0].index("Ідентифікатор")
        values = []
        for row in rows[1:]:
            if len(row) > ident:
                values.extend(re.findall(r"`([^`]+)`", row[ident]))
        return values or None
    return None


def allowed_types(source):
    if source.startswith("Рядок"):
        return {"Data", "Small Text"}
    if source.startswith("Текст"):
        return {"Text", "Small Text", "Long Text", "Text Editor"}
    if source.startswith("Булево"):
        return {"Check"}
    if source.startswith("Дата і час"):
        return {"Datetime"}
    if source.startswith("Дата"):
        return {"Date"}
    if source.startswith("Динамічне посилання"):
        return {"Dynamic Link"}
    if source.startswith("Посилання"):
        return {"Link"}
    if source.startswith(("Перерахування", "Перелік")):
        return {"Select"}
    if source.startswith("Число"):
        m = re.search(r"Число\(\d+,\s*(\d+)\)", source)
        return {"Int"} if m and m[1] == "0" else {"Float", "Currency", "Percent"}
    return set()


def task_index(root):
    result = []
    for path in sorted((root / "tasks").glob("*/*.md")):
        text = path.read_text()
        m = re.match(r"---\n(.*?)\n---", text, re.S)
        if not m:
            continue
        meta = dict(line.split(":", 1) for line in m[1].splitlines() if ":" in line)
        result.append((path, {k: v.strip() for k, v in meta.items()}))
    return result


def contract_digest(root, paths):
    digest = hashlib.sha256()
    for path in sorted(set(paths)):
        digest.update(path.encode())
        digest.update(b"\0")
        digest.update((root / path).read_bytes())
    return digest.hexdigest()


def inspect(root=ROOT):
    tasks = task_index(root)
    review_path = root / "tasks/implementation_reviews.json"
    reviews = json.loads(review_path.read_text()) if review_path.is_file() else {}
    inventory, errors = [], []
    for path in sorted((root / "beeone_app").glob("**/doctype/*/*.json")):
        data = json.loads(path.read_text())
        name, rel = data["name"], str(path.relative_to(root))
        owners = [(p, m) for p, m in tasks if rel in m.get("files", "").split(", ") and m.get("kind") == "structure"]
        row = {"doctype": name, "code": rel, "tasks": [m.get("id") for _, m in owners],
               "docs": [], "tests": [], "findings": [], "behavior_review": "pending"}
        findings = row["findings"]
        if not owners:
            findings.append("No owning task/source contract")
        for task, meta in owners:
            for test in meta.get("tests", "").split(", "):
                if test and test != "—":
                    row["tests"].append(test)
                    if not (root / test).is_file():
                        findings.append("Missing test: " + test)
            for source in meta.get("docs", "").split(", "):
                doc = root / "docs" / source.split("#")[0]
                if not doc.is_file():
                    findings.append("Missing source: " + source)
                    continue
                row["docs"].append(str(doc.relative_to(root)))
                text = doc.read_text()
                fields = field_tables(text)
                if data.get("istable"):
                    # Child tables must be matched to their own heading explicitly;
                    # do not compare parent fields or silently assume coverage.
                    findings.append("Child-table contract needs explicit independent review")
                    continue
                fields = [(h, n, t) for h, n, t in fields if h in {"Поля", "Реквізити", "Структура", "Параметри"}]
                if not fields:
                    findings.append("No machine-readable source field table")
                    continue
                actual = {f["fieldname"]: f for f in data.get("fields", [])}
                required = required_fields(text)
                documented = set(re.findall(r"`([a-z_][a-z0-9_]*)`", text))
                for field, details in actual.items():
                    if field not in documented | SYSTEM_FIELDS | TREE_FIELDS and details.get("fieldtype") not in {"Section Break", "Column Break", "Tab Break", "HTML", "Button"}:
                        findings.append("Undocumented field: " + field)
                for heading, field, typ in fields:
                    if field in SYSTEM_FIELDS:
                        continue
                    if field not in actual:
                        findings.append("Missing documented field: " + field)
                        continue
                    if field in required and actual[field].get("fieldtype") != "Check" and not actual[field].get("reqd"):
                        findings.append("Required mismatch: " + field)
                    options = enum_options(doc, typ)
                    if options is not None:
                        actual_options = [v for v in actual[field].get("options", "").splitlines() if v]
                        if actual_options != options:
                            findings.append(f"Select mismatch: {field}: docs={options}, code={actual_options}")
                    types = allowed_types(typ)
                    if not types:
                        findings.append(f"Unmapped source type: {field}: {typ}")
                    elif actual[field].get("fieldtype") not in types:
                        findings.append(f"Type mismatch: {field}: docs={typ}, code={actual[field].get('fieldtype')}")
                    length = re.match(r"Рядок\((\d+)\)", typ)
                    if length and actual[field].get("length", 140) != int(length[1]):
                        findings.append(f"Length mismatch: {field}: docs={length[1]}, code={actual[field].get('length', 140)}")
                source_name = re.search(r"\| Ідентифікатор BeeOne \| ([^|]+) \|", text)
                if source_name and not re.search(r"(?<![A-Za-z])" + re.escape(name) + r"(?![A-Za-z])", source_name[1]):
                    findings.append("Identity mismatch: docs=" + source_name[1].strip())
                # Authorization cannot be inferred safely from prose by a field parser.
                findings.append("Permissions/business rules require reviewed runtime contract")
        paths = [rel, str(path.with_suffix(".py").relative_to(root))] + row["docs"] + row["tests"] + [str(p.relative_to(root)) for p, _ in owners]
        paths += [str(p.relative_to(root)) for p in (root / "beeone_app/core").glob("*.py")]
        for shared in ["beeone_app/hooks.py", str(path.parents[2].relative_to(root) / "platform.py")]:
            if (root / shared).is_file():
                paths.append(shared)
        paths += [str(p.relative_to(root)) for p in (root / "docs").glob("**/перерахування.md")]
        existing = [p for p in paths if (root / p).is_file()]
        row["digest"] = contract_digest(root, existing)
        review = reviews.get(name, {})
        if (review.get("digest") == row["digest"] and review.get("reviewer")
                and review.get("reviewer") != review.get("author")
                and review.get("runtime_evidence") and review.get("review_url")):
            findings[:] = [f for f in findings if f not in {
                "Child-table contract needs explicit independent review",
                "Permissions/business rules require reviewed runtime contract"}]
            row["behavior_review"] = "recorded; verify PR approval and CI evidence"
        row["docs"] = sorted(set(row["docs"]))
        row["tests"] = sorted(set(row["tests"]))
        row["findings"] = sorted(set(findings))
        errors.extend(f"{name}: {f}" for f in row["findings"])
        inventory.append(row)
    if not inventory:
        errors.append("No implemented DocTypes discovered")
    # Catalogs are only part of the product: inventory foundation, enums,
    # platform adapters, reports and client code as well. Shared files may be
    # declared by future tasks; only existing tests are listed as candidates,
    # never interpreted as proof that the entire declaring task is implemented.
    for path in sorted((root / "beeone_app").rglob("*")):
        rel = str(path.relative_to(root))
        if path.suffix not in {".py", ".js"} or path.name == "__init__.py" or "/tests/" in rel or "/doctype/" in rel:
            continue
        owners = [(p, m) for p, m in tasks if rel in m.get("files", "").split(", ")]
        sources = sorted({"docs/" + source.split("#")[0] for _, m in owners for source in m.get("docs", "").split(", ") if source and (root / "docs" / source.split("#")[0]).is_file()})
        tests = sorted({test for _, m in owners for test in m.get("tests", "").split(", ") if (root / test).is_file()})
        digest = contract_digest(root, [rel] + sources + tests)
        review = reviews.get(rel, {})
        findings = []
        if not sources:
            findings.append("No explicit source traceability for implemented module")
        if not (review.get("digest") == digest and review.get("reviewer") and review.get("reviewer") != review.get("author") and review.get("runtime_evidence") and review.get("review_url")):
            findings.append("Module semantics and source/task contract require independent review")
        row = {"doctype": rel, "component_type": "module", "code": rel, "docs": sources,
               "tasks": [m.get("id") for _, m in owners], "tests": tests,
               "digest": digest, "findings": findings, "behavior_review": "pending" if findings else "recorded"}
        inventory.append(row)
        errors.extend(f"{rel}: {f}" for f in findings)
    return inventory, errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true", help="Inventory only; never an acceptance gate")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    inventory, errors = inspect()
    if args.json:
        print(json.dumps({"components": inventory, "errors": errors}, ensure_ascii=False, indent=2))
    else:
        for error in errors:
            print(error)
        print(f"{len(inventory)} components inventoried; {len(errors)} unresolved checks. No business-conformance claim.")
    return 0 if args.report else bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
