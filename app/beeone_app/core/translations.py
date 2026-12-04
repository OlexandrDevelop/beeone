"""HiveFirm translations collector and completeness checker (FND-008)."""

import csv
import importlib
from pathlib import Path
import re
import sys

try:
    import frappe
except (ImportError, ModuleNotFoundError):
    frappe = None

APP_NAME = "beeone_app"

PY_STRING = re.compile(r"""\b_\(\s*("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')""")
JS_STRING = re.compile(r"""\b__\(\s*("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')""")


def _get_app_dir() -> Path:
    """Return Path to beeone_app package root."""
    if frappe and hasattr(frappe, "get_app_path"):
        try:
            return Path(frappe.get_app_path(APP_NAME))
        except Exception:
            pass
    return Path(__file__).resolve().parent.parent


def _get_all_modules() -> list[str]:
    """Return list of module directory names in beeone_app."""
    app_dir = _get_app_dir()
    modules_txt = app_dir / "modules.txt"
    if modules_txt.is_file():
        mods = []
        for line in modules_txt.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            cleaned = line.lower().replace(" ", "_").replace("-", "_")
            if cleaned == "hf_core":
                cleaned = "core"
            mods.append(cleaned)
        return mods

    modules = []
    for p in sorted(app_dir.iterdir()):
        if p.is_dir() and not p.name.startswith((".", "_")) and p.name not in ("config", "tests"):
            modules.append(p.name)
    return modules


def get_translation_files(lang: str = "uk") -> dict[str, list[str]]:
    """Collect all translations/<lang>.csv files across all beeone_app modules.

    Returns dict in format: {"uk": ["translations/uk.csv", "sales/translations/uk.csv", ...]}
    """
    app_dir = _get_app_dir()
    files = []

    # Check top-level translations/<lang>.csv if exists
    top_file = app_dir / "translations" / f"{lang}.csv"
    if top_file.is_file():
        files.append(f"translations/{lang}.csv")

    for mod in _get_all_modules():
        mod_file = app_dir / mod / "translations" / f"{lang}.csv"
        # Always hook the expected module translation path
        files.append(f"{mod}/translations/{lang}.csv")

    return {lang: files}


collect_translation_files = get_translation_files
get_beeone_translation_files = get_translation_files


def find_conflicts(data: dict[str, dict[str, str]] | None = None) -> dict[str, dict[str, str]]:
    """Check for conflicting translations of the same English string across modules.

    If data is provided, it maps {module_path: {source_text: translation}}.
    Otherwise reads all translations/uk.csv files in beeone_app.

    Returns dict of conflicts: {source: {module_path: translation}}.
    """
    translations_by_key = {}  # (source, context) -> {location: translation}
    conflicts = {}

    if data is not None:
        for mod_path, mapping in data.items():
            for src, tr in mapping.items():
                key = (src, "")
                if key not in translations_by_key:
                    translations_by_key[key] = {}
                translations_by_key[key][mod_path] = tr
    else:
        app_dir = _get_app_dir()
        for mod in _get_all_modules():
            csv_path = app_dir / mod / "translations" / "uk.csv"
            if not csv_path.is_file():
                continue
            with open(csv_path, "r", encoding="utf-8") as f:
                reader = csv.reader(f)
                for row_idx, row in enumerate(reader, start=1):
                    if not row or not any(row):
                        continue
                    source = row[0].strip()
                    if not source:
                        continue
                    translation = row[1].strip() if len(row) > 1 else ""
                    context = row[2].strip() if len(row) > 2 else ""
                    key = (source, context)
                    loc = f"{mod}/translations/uk.csv:{row_idx}"
                    if key not in translations_by_key:
                        translations_by_key[key] = {}
                    translations_by_key[key][loc] = translation

    for (source, context), occurrences in translations_by_key.items():
        distinct = set(occurrences.values())
        if len(distinct) > 1:
            label = f"'{source}' (context: '{context}')" if context else source
            conflicts[label] = occurrences

    return conflicts


get_conflicting_translations = find_conflicts


def source_strings() -> set[str]:
    """Extract translatable strings from beeone_app python and js source files and doctypes."""
    found = set()
    app_dir = _get_app_dir()

    # 1. Source files: *.py and *.js
    for path in sorted(app_dir.rglob("*")):
        if path.is_file() and path.suffix in (".py", ".js"):
            # Skip tests directory
            if "tests" in path.parts:
                continue
            try:
                content = path.read_text(encoding="utf-8")
            except Exception:
                continue
            pattern = PY_STRING if path.suffix == ".py" else JS_STRING
            for match in pattern.finditer(content):
                raw = match.group(1)
                text = raw[1:-1].replace("\\" + raw[0], raw[0]).replace("\\n", "\n")
                if text.strip():
                    found.add(text)

    # 2. DocType and metadata JSONs (DocType labels, field labels, Select options)
    for json_path in sorted(app_dir.rglob("*.json")):
        if "tests" in json_path.parts:
            continue
        try:
            import json

            doc = json.loads(json_path.read_text(encoding="utf-8"))
            if not isinstance(doc, dict):
                continue
            # Check if this is a DocType or similar
            if doc.get("doctype") == "DocType" or "fields" in doc:
                if doc.get("name"):
                    found.add(doc["name"])
                if doc.get("module"):
                    found.add(doc["module"])
                for df in doc.get("fields", []):
                    if not isinstance(df, dict):
                        continue
                    label = df.get("label")
                    if label and label.strip():
                        found.add(label.strip())
                    description = df.get("description")
                    if description and description.strip():
                        found.add(description.strip())
                    if df.get("fieldtype") == "Select" and df.get("options"):
                        options = df["options"]
                        if isinstance(options, str):
                            for opt in options.split("\n"):
                                opt = opt.strip()
                                if opt:
                                    found.add(opt)
        except Exception:
            continue

    return found


def missing_uk() -> list[str]:
    """Return all translatable application strings without Ukrainian translation."""
    all_translations = {}

    # Read all translations from beeone_app modules uk.csv
    app_dir = _get_app_dir()
    modules = _get_all_modules()
    # the module files and the app file beeone_app/translations/uk.csv (the one Frappe itself reads)
    paths = [app_dir / mod / "translations" / "uk.csv" for mod in modules] + [app_dir / "translations" / "uk.csv"]
    for csv_path in paths:
        if not csv_path.is_file():
            continue
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if not row or not any(row):
                    continue
                source = row[0].strip()
                translation = row[1].strip() if len(row) > 1 else ""
                context = row[2].strip() if len(row) > 2 else ""
                # Frappe looks a context up as a DocType ("Label:Item"); a module tag never applies
                if context.split(":", 1)[0] in modules:
                    continue
                if source and translation:
                    all_translations[source] = translation

    if frappe:
        try:
            # the platform translations too (frappe.translate is not imported by `import frappe`)
            from frappe.translate import get_all_translations

            frappe_trans = get_all_translations("uk") or {}
            all_translations.update(frappe_trans)
        except Exception:
            pass

    # Ukrainian source literals already have their target-language text. Mixed
    # English/Ukrainian messages still require an explicit translation.
    return sorted(
        s for s in source_strings()
        if not all_translations.get(s)
        and not (re.search(r"[А-Яа-яІіЇїЄєҐґ]", s) and not re.search(r"[A-Za-z]", s))
    )


get_missing_uk = missing_uk


def translate_select(val: str, lang: str = "uk") -> str:
    """Translate Select field identifier according to language."""
    if lang == "en" or not val:
        return val

    if frappe and hasattr(frappe, "_"):
        try:
            return frappe._(val, lang=lang)
        except Exception:
            pass

    app_dir = _get_app_dir()
    for mod in _get_all_modules():
        csv_path = app_dir / mod / "translations" / f"{lang}.csv"
        if not csv_path.is_file():
            continue
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2 and row[0].strip() == val:
                    return row[1].strip()
    return val


get_select_label = translate_select
