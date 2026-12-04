# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Help pages of HiveFirm for the AI assistant (hook beeone_ai_help): the user guides docs/довідка/*.md
and the object descriptions of the subsystems (docs/<підсистема>/*.md)."""

import re
from pathlib import Path

import frappe

GUIDES = "довідка"
SKIPPED = {"audits", "тестування"}
SKIPPED_FILES = {"03-шаблон-опису.md", "06-узгодження.md", "README.md"}
IDENTIFIER = re.compile(r"^\|\s*Ідентифікатор BeeOne\s*\|\s*([^|]+?)\s*\|", re.M)
GUIDE_DOCTYPES = re.compile(r"^<!--\s*doctypes:\s*(.+?)\s*-->", re.M)


def docs_root():
    return Path(frappe.get_app_path("beeone_app")).parent / "docs"


def pages():
    root = docs_root()
    if not root.is_dir():
        return []
    out = []
    for path in sorted(root.rglob("*.md")):
        rel = path.relative_to(root)
        if rel.parts[0] in SKIPPED or path.name in SKIPPED_FILES:
            continue
        text = path.read_text(encoding="utf-8")
        title = next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")), path.stem)
        guide = rel.parts[0] == GUIDES
        doctypes = []
        for found in (GUIDE_DOCTYPES if guide else IDENTIFIER).findall(text):
            doctypes += [d.strip(" `") for d in found.split(",") if d.strip(" `")]
        kind = "guide" if guide else "overview" if len(rel.parts) == 1 else "reference"
        out.append({"id": str(rel), "title": title, "text": text, "kind": kind, "doctypes": doctypes})
    return out
