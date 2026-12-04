import importlib
import random
import string
import frappe


def make_tag(n=6, alphabet=string.ascii_lowercase + string.digits):
    """Generate a random tag for unique codes/names in tests."""
    return "".join(random.choice(alphabet) for _ in range(n))


def make(doctype: str, **values):
    """Factory helper: finds module factory make_<scrub(doctype)> or falls back to minimal insert."""
    scrubbed = frappe.scrub(doctype)
    factory_fn_name = f"make_{scrubbed}"

    # Try to find a module factory in beeone_app.tests.factories.<module>
    meta = None
    try:
        meta = frappe.get_meta(doctype)
    except Exception:
        pass

    modules_to_try = []
    if meta and meta.module:
        modules_to_try.append(frappe.scrub(meta.module))

    for mod in modules_to_try:
        try:
            module_obj = importlib.import_module(f"beeone_app.tests.factories.{mod}")
            if hasattr(module_obj, factory_fn_name):
                factory_fn = getattr(module_obj, factory_fn_name)
                return factory_fn(**values)
        except (ImportError, ModuleNotFoundError):
            pass

    # Fallback: insert document with minimal mandatory fields
    doc_dict = {"doctype": doctype}
    doc_dict.update(values)

    if meta:
        for field in meta.fields:
            if field.reqd and field.fieldname not in doc_dict:
                if field.default is not None and field.default != "":
                    doc_dict[field.fieldname] = field.default
                elif field.fieldtype in ("Data", "Small Text", "Text", "Code"):
                    doc_dict[field.fieldname] = f"Test {doctype} {make_tag()}"
                elif field.fieldtype in ("Int", "Check"):
                    doc_dict[field.fieldname] = 0
                elif field.fieldtype in ("Currency", "Float", "Percent"):
                    doc_dict[field.fieldname] = 0.0
                elif field.fieldtype == "Date":
                    doc_dict[field.fieldname] = frappe.utils.nowdate()
                elif field.fieldtype == "Datetime":
                    doc_dict[field.fieldname] = frappe.utils.now_datetime()
                elif field.fieldtype == "Time":
                    doc_dict[field.fieldname] = "00:00:00"
                elif field.fieldtype == "Select":
                    options = (field.options or "").split("\n")
                    doc_dict[field.fieldname] = options[0] if options else ""
                elif field.fieldtype == "Link":
                    # Link to another doctype, create via make if target specified
                    if field.options:
                        try:
                            rel_doc = make(field.options)
                            doc_dict[field.fieldname] = rel_doc.name
                        except Exception:
                            pass

    doc = frappe.get_doc(doc_dict)
    doc.insert(ignore_permissions=True)
    return doc
