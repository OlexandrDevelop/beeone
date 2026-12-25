import importlib
import json
from pathlib import Path
import sys
try:
    import frappe
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
except (ImportError, ModuleNotFoundError):
    frappe = None
    create_custom_fields = None

try:
    import frappe.core.doctype.doctype.doctype  # noqa: F401
    import frappe.core.doctype.docfield.docfield  # noqa: F401
    import frappe.core.doctype.docperm.docperm  # noqa: F401
    import frappe.core.doctype.doctype_link.doctype_link  # noqa: F401
    import frappe.core.doctype.doctype_action.doctype_action  # noqa: F401
    import frappe.core.doctype.doctype_state.doctype_state  # noqa: F401
except Exception:
    pass

APP_NAME = "beeone_app"


def _patch_client_cache():
    """Wrap client_cache.delete_value so that deleting app_hooks clears _SITE_CACHE in developer_mode."""
    cc = getattr(frappe, "client_cache", None)
    if cc is None or getattr(cc, "_hf_patched", False):
        return

    orig_delete_value = cc.delete_value

    def delete_value(key, *args, **kwargs):
        if key == "app_hooks":
            try:
                import frappe.utils.caching
                frappe.utils.caching._SITE_CACHE.clear()
            except Exception:
                pass
        return orig_delete_value(key, *args, **kwargs)

    cc.delete_value = delete_value
    cc._hf_patched = True


# Run patch on import if client_cache is already initialized
try:
    _patch_client_cache()
except Exception:
    pass


def _get_platform_modules():
    """Iterate over all application modules and their platform.py modules."""
    _patch_client_cache()
    if frappe and hasattr(frappe, "get_module_list"):
        module_names = frappe.get_module_list(APP_NAME)
    else:
        app_dir = Path(__file__).resolve().parent.parent
        modules_txt = app_dir / "modules.txt"
        if modules_txt.is_file():
            module_names = [line.strip() for line in modules_txt.read_text(encoding="utf-8").splitlines() if line.strip()]
        else:
            module_names = []

    scanned = []
    modules = []

    for m in module_names:
        scrubbed = frappe.scrub(m) if (frappe and hasattr(frappe, "scrub")) else m.lower().replace(" ", "_").replace("-", "_")
        if scrubbed == "hf_core":
            scrubbed = "core"
        mod_name = f"{APP_NAME}.{scrubbed}.platform"
        if mod_name not in scanned:
            scanned.append(mod_name)

    # In case tests patch sys.modules with mocked platform modules (e.g. beeone_app.company.platform)
    for mod_name in list(sys.modules.keys()):
        if mod_name.startswith(f"{APP_NAME}.") and mod_name.endswith(".platform"):
            if mod_name not in scanned:
                scanned.append(mod_name)

    for mod_name in scanned:
        try:
            mod = sys.modules.get(mod_name)
            if mod is None:
                mod = importlib.import_module(mod_name)
            modules.append(mod)
        except (ImportError, ModuleNotFoundError, AttributeError):
            continue

    return modules


def get_posted_editable() -> list[str]:
    """Collect POSTED_EDITABLE doctypes from all modules."""
    doctypes = set()
    for mod in _get_platform_modules():
        items = getattr(mod, "POSTED_EDITABLE", None)
        if items:
            for dt in items:
                doctypes.add(dt)
    return list(doctypes)


collect_posted_editable = get_posted_editable


def get_status_machines() -> dict:
    """Collect STATUS_MACHINES dictionary from all modules."""
    machines = {}
    for mod in _get_platform_modules():
        items = getattr(mod, "STATUS_MACHINES", None)
        if isinstance(items, dict):
            machines.update(items)
    return machines


collect_status_machines = get_status_machines


def get_basis_map() -> list[dict]:
    """Collect BASIS commands from all modules."""
    entries = []
    seen = {}
    for mod in _get_platform_modules():
        items = getattr(mod, "BASIS", None)
        if isinstance(items, list):
            for entry in items:
                key = (entry.get("source"), entry.get("target"), entry.get("label"))
                if key in seen:
                    entries[seen[key]] = entry
                else:
                    seen[key] = len(entries)
                    entries.append(entry)
    return entries


collect_basis_map = get_basis_map
collect_basis = get_basis_map


def get_change_log() -> list[str]:
    """Collect CHANGE_LOG doctypes from all modules."""
    doctypes = set()
    for mod in _get_platform_modules():
        items = getattr(mod, "CHANGE_LOG", None)
        if items:
            for dt in items:
                doctypes.add(dt)
    return list(doctypes)


collect_change_log = get_change_log


def get_desk_sections(user: str | None = None) -> dict:
    """Collect DESK sections from all modules."""
    try:
        from beeone_app.core import desk as _desk
        return _desk.get_desk_sections(user=user)
    except Exception:
        pass

    sections = {}
    for mod in _get_platform_modules():
        items = getattr(mod, "DESK", None)
        if isinstance(items, dict):
            for sec_name, sec_items in items.items():
                if sec_name not in sections:
                    sections[sec_name] = []
                for item in sec_items:
                    if item not in sections[sec_name]:
                        sections[sec_name].append(item)
    return sections


collect_desk_sections = get_desk_sections
get_sections = get_desk_sections


def get_beeone_sections(user: str | None = None) -> list:
    """beeone_sections hook: list of section dicts in the beeone contract."""
    from beeone_app.core import desk as _desk
    return _desk.beeone_sections(user=user)


def get_role_desks() -> dict:
    """Collect ROLE_DESKS from all modules merged with standard ROLE_DESKS."""
    roles = {}
    try:
        from beeone_app.core import desk as _desk
        if hasattr(_desk, "ROLE_DESKS"):
            roles.update(_desk.ROLE_DESKS)
    except Exception:
        pass

    for mod in _get_platform_modules():
        items = getattr(mod, "ROLE_DESKS", None)
        if isinstance(items, dict):
            for role_name, sec_list in items.items():
                if role_name not in roles:
                    roles[role_name] = []
                if isinstance(roles[role_name], list):
                    for sec in sec_list:
                        if sec not in roles[role_name]:
                            roles[role_name].append(sec)
                elif isinstance(roles[role_name], dict) and isinstance(sec_list, list):
                    cur_secs = roles[role_name].get("sections", [])
                    if isinstance(cur_secs, list):
                        for sec in sec_list:
                            if sec not in cur_secs:
                                cur_secs.append(sec)
                else:
                    roles[role_name] = sec_list
    return roles


collect_role_desks = get_role_desks


def get_beeone_role_desks() -> dict:
    """beeone_role_desks hook: {role: {"sections": [...] | "*"}} for every role."""
    out = {}
    for role, row in get_role_desks().items():
        if isinstance(row, dict):
            row = dict(row)
            row.setdefault("sections", [])
        elif row == "*":
            row = {"sections": "*"}
        else:
            row = {"sections": list(row or [])}
        out[role] = row
    return _fop_tiles(out)


def _fop_tiles(desks: dict) -> dict:
    """Simple FOP mode (T-2904): the tiles of the main actions replace the tile «Налаштування» of the desktop."""
    try:
        from beeone_app.company.fop_mode import FOP_TILES, is_fop_mode

        if not is_fop_mode():
            return desks
    except Exception:
        return desks
    # the sections of the mode (fop-*) are not the ids of HUBS: the roles of the mode see exactly them. T-3100: not «*» —
    # that would add the platform section «Реєстри» of the core, which a sole proprietor does not need (menu «Ще» of a phone)
    from beeone_app.core.desk import FOP_HUBS

    sections = [hub[0] for hub in FOP_HUBS]
    return {role: {**row, "sections": sections, "tiles": [dict(tile) for tile in FOP_TILES]} if role in FOP_TILE_ROLES else row
            for role, row in desks.items()}


FOP_TILE_ROLES = ("Керівник", "Бухгалтер-обліковець", "Адміністратор")


def get_accounting_totals() -> dict:
    """Collect ACCOUNTING_TOTALS from all modules."""
    totals = {}
    for mod in _get_platform_modules():
        items = getattr(mod, "ACCOUNTING_TOTALS", None)
        if isinstance(items, dict):
            totals.update(items)
    return totals


collect_accounting_totals = get_accounting_totals


def get_beeone_validators() -> dict:
    """beeone_validators hook: EDRPOU, RNOKPP, IBAN."""
    from beeone_app.core.localization import get_beeone_validators as _get_val
    return _get_val()


def get_beeone_formats() -> dict:
    """beeone_formats hook: date and number formats for uk and en."""
    from beeone_app.core.localization import get_beeone_formats as _get_fmt
    return _get_fmt()


def get_amount_in_words_hooks() -> dict:
    """amount_in_words hook: handlers for uk and en."""
    from beeone_app.core.localization import get_amount_in_words_hooks as _get_aiw
    return _get_aiw()


def get_doc_events() -> dict:
    """Collect and merge DOC_EVENTS from all modules, and attach global totals validate handler."""
    merged = {
        "*": {
            "validate": ["beeone_app.core.forms.validate_doc_totals"]
        }
    }
    for mod in _get_platform_modules():
        items = getattr(mod, "DOC_EVENTS", None)
        if isinstance(items, dict):
            for dt, events in items.items():
                if dt not in merged:
                    merged[dt] = {}
                if isinstance(events, dict):
                    for event_name, handler in events.items():
                        if event_name not in merged[dt]:
                            merged[dt][event_name] = []
                        elif isinstance(merged[dt][event_name], str):
                            merged[dt][event_name] = [merged[dt][event_name]]

                        if isinstance(handler, (list, tuple)):
                            for h in handler:
                                if h not in merged[dt][event_name]:
                                    merged[dt][event_name].append(h)
                        else:
                            if handler not in merged[dt][event_name]:
                                merged[dt][event_name].append(handler)
    return merged


collect_doc_events = get_doc_events


def get_permissions(kind: str) -> dict:
    """Collect PERMISSIONS[kind] ("has_permission" or "permission_query_conditions") from all modules."""
    merged = {}
    for mod in _get_platform_modules():
        items = getattr(mod, "PERMISSIONS", None)
        if isinstance(items, dict) and isinstance(items.get(kind), dict):
            merged.update(items[kind])
    return merged


def get_extend_classes() -> dict:
    """Collect EXTEND_CLASSES from all modules."""
    classes = {}
    for mod in _get_platform_modules():
        items = getattr(mod, "EXTEND_CLASSES", None)
        if isinstance(items, dict):
            for dt, mixin in items.items():
                classes[dt] = mixin
    return classes


collect_extend_classes = get_extend_classes


def boot_session(bootinfo):
    """Call BOOT functions of all modules and populate beeone_app forms."""
    # DocTypes with the change log: the form offers «Історія змін» (docs/адміністрування/журнал-змін.md)
    bootinfo.beeone_change_log_doctypes = get_change_log()
    try:
        from beeone_app.core import forms as _forms
        _forms.boot_session(bootinfo)
    except Exception:
        pass

    try:
        from beeone_app.company import report_organization

        report_organization.boot_session(bootinfo)
    except Exception:
        pass

    try:
        from beeone_app.company import first_run

        first_run.fop_boot(bootinfo)
    except Exception:
        frappe.log_error(title="beeone fop first run boot")

    for mod in _get_platform_modules():
        boot_path = getattr(mod, "BOOT", None)
        if boot_path:
            if callable(boot_path):
                boot_fn = boot_path
            else:
                boot_fn = frappe.get_attr(boot_path)
            boot_fn(bootinfo)


extend_bootinfo = boot_session


def sync_custom_fields():
    """Find and create Custom Fields from beeone_app/<module>/custom/<doctype>.json files."""
    app_path = Path(frappe.get_app_path(APP_NAME))
    custom_fields = {}

    for custom_file in app_path.glob("*/custom/*.json"):
        try:
            data = json.loads(custom_file.read_text(encoding="utf-8"))
            if isinstance(data, list):
                for row in data:
                    dt = row.get("dt") or custom_file.stem.replace("_", " ").title()
                    if dt not in custom_fields:
                        custom_fields[dt] = []
                    custom_fields[dt].append(row)
            elif isinstance(data, dict):
                if "custom_fields" in data and data.get("doctype"):
                    custom_fields.setdefault(data["doctype"], []).extend(data["custom_fields"])
                else:
                    for dt, rows in data.items():
                        if dt not in custom_fields:
                            custom_fields[dt] = []
                        if isinstance(rows, list):
                            custom_fields[dt].extend(rows)
                        else:
                            custom_fields[dt].append(rows)
        except Exception:
            continue

    if custom_fields:
        create_custom_fields(custom_fields, update=True)


def after_migrate():
    """Hook called after migrate: sync custom fields, basis map, and roles."""
    sync_custom_fields()
    try:
        from beeone_app.core import desk as _desk
        if hasattr(_desk, "ensure_roles"):
            _desk.ensure_roles()
    except Exception:
        pass
    from beeone_app.company.doctype.currency import ensure_currency_metadata

    ensure_currency_metadata()
    from beeone_app.ledger.chart import ensure_chart_of_accounts
    from beeone_app.ledger.install import install_accounts_class56, install_subconto_kinds, install_tax_kinds

    install_subconto_kinds()
    install_accounts_class56()
    install_tax_kinds()
    ensure_chart_of_accounts()

    from beeone_app.company.setup.user_fields import ensure_user_fields

    ensure_user_fields()


def get_movement_extenders() -> list:
    """Collect MOVEMENT_EXTENDERS (dotted paths of functions ``f(doc, unpost=False)``) from all modules."""
    extenders = []
    for mod in _get_platform_modules():
        for path in getattr(mod, "MOVEMENT_EXTENDERS", None) or []:
            if path not in extenders:
                extenders.append(path)
    return extenders


def get_exchange_handlers() -> dict:
    """beeone_exchange_handlers hook: collect EXCHANGE_HANDLERS (name -> dotted path) from all modules."""
    handlers = {}
    for mod in _get_platform_modules():
        items = getattr(mod, "EXCHANGE_HANDLERS", None)
        if isinstance(items, dict):
            handlers.update(items)
    return handlers


def get_scheduled_jobs() -> list[dict]:
    """Collect SCHEDULED_JOBS ({"cron", "method"}) from all modules."""
    jobs = []
    for mod in _get_platform_modules():
        items = getattr(mod, "SCHEDULED_JOBS", None)
        if isinstance(items, list):
            jobs.extend(j for j in items if isinstance(j, dict) and j.get("cron") and j.get("method"))
    return jobs
