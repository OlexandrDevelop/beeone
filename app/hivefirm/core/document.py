# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""HiveFirmDocument: base class for document doctypes posting to BeeOne registers.

Features:
- make_movements(self) -> dict[str, list[dict]]
- on_submit / on_cancel / repost via frappe.beeone.registers.posting
- Zero resource rows are skipped before writing movements
- Calls self.check_balances() after movements are written
- Blocks posting of documents marked for deletion (deletion_mark == 1)
- Blocks posting/unposting in locked periods via check_period_lock
- «Відображати в управлінському обліку» (`reflect_in_management`) off: only the ledger entries and the VAT registers
  stay; both it and «Відображати в бухобліку» off is refused, and so is the only flag of a document off
  (docs/бухоблік/проводки-документів.md, А1б)
"""

import inspect
import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint
from frappe.beeone.registers import meta as reg_meta
from frappe.beeone.registers import totals
from frappe.beeone.registers import posting
from frappe.beeone.registers.record_set import RecordSet, register_write


LEDGER_FLAG = "reflect_in_ledger"
MANAGEMENT_FLAG = "reflect_in_management"


def kept_without_management(register: str) -> bool:
    """Registers a document without management accounting still writes, as in UTP: the ledger entries and VAT."""
    return register == "Ledger Entry" or register.startswith("VAT ")


def _flag_off(doc, fieldname: str) -> bool:
    return doc.meta.has_field(fieldname) and doc.get(fieldname) is not None and not cint(doc.get(fieldname))


def reflects_in_management(doc) -> bool:
    """False when the document has «Відображати в управлінському обліку» and it is off."""
    return not _flag_off(doc, MANAGEMENT_FLAG)


def check_reflect_flags(doc) -> None:
    """A posted document always has movements: every flag the document has off is refused (А1б п. 4, 6). A document
    with entries only has just «Відображати в бухобліку», and it cannot be off; the documents without entries (and the
    documents without movements, NO_MOVEMENTS of the guard test) have no flag and are never refused."""
    flags = [fieldname for fieldname in (LEDGER_FLAG, MANAGEMENT_FLAG) if doc.meta.has_field(fieldname)]
    if not flags or not all(_flag_off(doc, fieldname) for fieldname in flags):
        return
    if len(flags) == 2:
        frappe.throw(
            _("Документ не можна провести без рухів: позначте «Відображати в бухобліку» або «Відображати в управлінському обліку»"),
            title=_("Відображення документа"),
        )
    label = _("Відображати в бухобліку") if flags == [LEDGER_FLAG] else _("Відображати в управлінському обліку")
    frappe.throw(
        _("Документ не можна провести без рухів: позначте «{0}»").format(label),
        title=_("Відображення документа"),
    )


class HiveFirmDocument(Document):
    """Base class for HiveFirm submittable documents writing BeeOne registers."""

    def make_movements(self) -> dict[str, list[dict]]:
        """Override in subclasses to declare movements for registers.

        Returns dict mapping register name to list of movement row dicts.
        """
        return {}

    def check_balances(self) -> None:
        """Override in subclasses to perform register balance checks."""
        pass

    def _submit(self):
        """Submit the document under a savepoint so failed balance checks leave no register rows."""
        savepoint = f"hivefirm_post_{frappe.generate_hash(length=8)}"
        frappe.db.savepoint(savepoint)
        try:
            res = super()._submit()
        except Exception:
            frappe.db.rollback(save_point=savepoint)
            frappe.clear_document_cache(self.doctype, self.name)
            raise
        else:
            frappe.db.release_savepoint(savepoint)
            return res

    def _cancel(self):
        """Cancel under a savepoint so a rejected unposting leaves the document submitted."""
        savepoint = f"hivefirm_unpost_{frappe.generate_hash(length=8)}"
        frappe.db.savepoint(savepoint)
        try:
            res = super()._cancel()
        except Exception:
            frappe.db.rollback(save_point=savepoint)
            frappe.clear_document_cache(self.doctype, self.name)
            raise
        else:
            frappe.db.release_savepoint(savepoint)
            return res

    def post_movements(self) -> None:
        """BeeOne post hook override: validate and post movements, then check balances."""
        self._check_before_post()
        self._post_movements()
        self.check_balances()

    def unpost_movements(self) -> None:
        """BeeOne unpost hook override: check period lock and unpost movements."""
        self._check_before_unpost()
        self._unpost_movements()
        self.check_balances()

    def repost(self) -> None:
        """Repost a submitted document.

        `flags.reposting` is set while the movements are replaced: the balances are controlled once, by the new
        movements (as in 1C), so the checks of an unposting (e.g. «stock already used») do not apply."""
        self._check_before_post()
        if self.docstatus != 1:
            frappe.throw(_("Only a submitted document can be reposted"))
        savepoint = f"hivefirm_repost_{frappe.generate_hash(length=8)}"
        frappe.db.savepoint(savepoint)
        reposting = self.flags.get("reposting")
        self.flags.reposting = True
        try:
            self._unpost_movements()
            self._post_movements()
            self.check_balances()
        except Exception:
            frappe.db.rollback(save_point=savepoint)
            raise
        else:
            frappe.db.release_savepoint(savepoint)
        finally:
            self.flags.reposting = reposting

    def _check_before_post(self) -> None:
        if self.get("deletion_mark"):
            frappe.throw(_("Документ позначено на видалення"))
        check_reflect_flags(self)
        posting.check_period_lock(self)

    def _check_before_unpost(self) -> None:
        posting.check_period_lock(self)

    def _collect_movements(self) -> dict[str, list[dict]]:
        """Call make_movements, filter zero-resource rows, and normalize to dict[register, list[row]]."""
        registers = reg_meta.movement_registers(self.doctype)
        if not registers:
            return {}

        sig = inspect.signature(self.make_movements)
        params = list(sig.parameters.values())
        if len(params) >= 1:
            mov_obj = posting.Movements(self, registers)
            result = self.make_movements(mov_obj)
            raw_rows = mov_obj.rows if (result is None or not isinstance(result, dict)) else result
        else:
            raw_rows = self.make_movements() or {}

        cleaned_movements = {}
        for reg_name in registers:
            rows = raw_rows.get(reg_name) or []
            reg = reg_meta.get_register(reg_name)
            res_fields = totals.resources(reg) if reg else []
            filtered_rows = []
            for row in rows:
                if res_fields:
                    has_nonzero = False
                    for rf in res_fields:
                        val = row.get(rf)
                        if val is None or val == "":
                            continue
                        try:
                            nonzero = float(val) != 0.0
                        except (TypeError, ValueError):
                            # a non-numeric resource (a link of an information register, e.g. the department of
                            # Employee History on a dismissal with «is_working» = 0) is a value, not a zero
                            nonzero = True
                        if nonzero:
                            has_nonzero = True
                            break
                    if not has_nonzero:
                        continue
                filtered_rows.append(row)
            cleaned_movements[reg_name] = filtered_rows

        return cleaned_movements

    def _run_extenders(self, unpost: bool = False) -> None:
        """Movement extenders of the subsystems (MOVEMENT_EXTENDERS of platform.py), e.g. the ledger entries."""
        from hivefirm.core.platform import get_movement_extenders

        for path in get_movement_extenders():
            frappe.get_attr(path)(self, unpost=unpost)

    def _post_movements(self) -> None:
        self._post_management_movements()
        self._run_extenders()
        if not reflects_in_management(self):
            self._remove_management_movements()

    def _remove_management_movements(self) -> None:
        """«Відображати в управлінському обліку» off: the rows of the management registers are deleted in the same
        transaction, after the ledger entries are formed from them (А1 reads the stock and settlement movements)."""
        with register_write():
            for reg_name in reg_meta.movement_registers(self.doctype):
                if not kept_without_management(reg_name):
                    RecordSet(reg_name, self.doctype, self.name).delete()

    def _post_management_movements(self) -> None:
        registers = reg_meta.movement_registers(self.doctype)
        if not registers:
            return

        cleaned_movements = self._collect_movements()
        moment = posting.document_moment(self)

        with register_write():
            for reg_name in registers:
                rows = cleaned_movements.get(reg_name, [])
                RecordSet(reg_name, self.doctype, self.name, moment).replace(rows)

    def _unpost_movements(self) -> None:
        self._run_extenders(unpost=True)
        posting.unpost(self, _check_period=False)
