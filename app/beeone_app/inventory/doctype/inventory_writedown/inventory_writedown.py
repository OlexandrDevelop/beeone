# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Controller for the Inventory Writedown document, «Уцінка запасів» (T-2834, НП(С)БО 9 п. 24-28).

Source: docs/склад/уцінка-запасів.md. A row is a ledger batch of a stock account (item, warehouse, batch — the subconto of
the account) on the moment of the document:
- `writedown`: the cost of the batch (`book_value`) is reduced to the net realizable value — `amount` = book value − NRV
  (УЦ-1 Дт 946 Кт stock);
- `reversal`: the NRV of a batch written down before grew — `amount` = NRV − book value, but not more than the writedown of
  the batch not yet reversed for its part in stock (`writedown_balance`, п. 28; УЦ-2 Дт stock Кт 719).
The document writes only the ledger entries (beeone_app.ledger.postings.inventory_writedown); the management register
«Запаси» does not change (the management cost is not the cost of the ledger). It needs the accounting policy «Собівартість у
бухобліку — партіями при проведенні»: only then the next sale writes off the cost of the batch after the writedown.
"""

from decimal import ROUND_HALF_UP, Decimal

import frappe
from frappe import _

from beeone_app.core.document import BeeOneDocument
from beeone_app.core.numbering import name_for
from beeone_app.ledger import stock_batches as sb

DEFAULT_PREFIX = "УЗ"
DOCTYPE = "Inventory Writedown"
WRITEDOWN = "writedown"
REVERSAL = "reversal"
STOCK_PREFIXES = ("20", "22", "26", "28")
CENT = Decimal("0.01")


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def writedown_accounts() -> list[str]:
    """Stock accounts (20x, 22, 26, 28x) kept by item and batch: the accounts a writedown row can name."""
    from beeone_app.ledger.postings.batches import has_batch

    accounts = frappe.get_all(
        "Ledger Account", filters={"is_group": 0, "off_balance": 0}, fields=["name", "code"], order_by="code asc",
        ignore_permissions=True,
    )
    out = []
    for account in accounts:
        if not (account.code or account.name).startswith(STOCK_PREFIXES) or not has_batch(account.name):
            continue
        kinds = {row.subconto_kind for row in frappe.get_cached_doc("Ledger Account", account.name).get("subconto") or []}
        if "item" in kinds:
            out.append(account.name)
    return out


def writedown_balance(organization, account, item, warehouse, batch, date, time, qty, exclude=None) -> Decimal:
    """The writedown of the batch not yet reversed, for its part in stock (`qty` now): the posted writedowns and reversals
    of the row key up to the moment, in order; a quantity written off since an event reduces the writedown left in the same
    proportion (the part sold took its share of the writedown into the cost of sales)."""
    rows = frappe.db.sql(
        """select p.operation_kind, i.qty, i.amount
        from `tabInventory Writedown Item` i join `tabInventory Writedown` p on p.name = i.parent
        where p.docstatus = 1 and p.reflect_in_ledger = 1 and p.organization = %(organization)s and p.name != %(exclude)s
        and i.account = %(account)s and i.item = %(item)s and coalesce(i.warehouse, '') = %(warehouse)s
        and i.batch_type = %(batch_type)s and i.batch = %(batch)s
        and (p.posting_date < %(date)s or (p.posting_date = %(date)s and p.posting_time <= %(time)s))
        order by p.posting_date, p.posting_time, p.name""",
        {"organization": organization, "exclude": exclude or "", "account": account, "item": item,
            "warehouse": warehouse or "", "batch_type": batch[0], "batch": batch[1], "date": date, "time": time},
        as_dict=True,
    )
    left, last_qty = Decimal(0), None

    def scaled(value, now):
        if last_qty is None or last_qty <= 0 or now >= last_qty:
            return value
        return (value * max(now, Decimal(0)) / last_qty).quantize(CENT, rounding=ROUND_HALF_UP)

    for row in rows:
        now = Decimal(str(row.qty or 0))
        left = scaled(left, now)
        left += _money(row.amount) if row.operation_kind == WRITEDOWN else -_money(row.amount)
        left = max(left, Decimal(0))
        last_qty = now
    return scaled(left, Decimal(str(qty or 0)))


class InventoryWritedown(BeeOneDocument):
    def autoname(self):
        self.name = name_for(self, DEFAULT_PREFIX)

    def before_insert(self):
        # the author is the current user and is never taken from the caller
        self.owner = frappe.session.user

    def _moment(self):
        return str(self.posting_date)[:10], str(self.posting_time or "23:59:59")[:8]

    def _exclude(self):
        return (DOCTYPE, self.name or "")

    def _balances(self, accounts, item=None) -> dict:
        date, time = self._moment()
        return sb.subconto_balances(self.organization, accounts, date, time, self._exclude(), item=item)

    def validate(self):
        if not self.get("operation_kind"):
            self.operation_kind = WRITEDOWN
        total = Decimal(0)
        cache = {}
        date, time = self._moment()
        for row in self.get("items") or []:
            if not row.get("account") and row.get("item") and self.get("organization"):
                from beeone_app.ledger.resolver import account_for

                row.account = account_for(
                    "stock", self.organization, obj=row.item, warehouse=row.get("warehouse") or self.get("warehouse")
                ).account
            if not (row.get("account") and row.get("item") and row.get("batch") and self.get("organization")):
                row.amount = 0
                continue
            key = (row.account, row.item)
            if key not in cache:
                cache[key] = self._balances([row.account], item=row.item)
            batch = (row.batch_type, row.batch)
            qty, value = cache[key].get((row.account, row.item, row.get("warehouse") or None, batch), (0, 0))
            row.qty = float(qty)
            row.book_value = float(_money(value))
            row.writedown_balance = float(writedown_balance(
                self.organization, row.account, row.item, row.get("warehouse"), batch, date, time, qty, self.name,
            ))
            row.amount = float(self._row_amount(row))
            total += _money(row.amount)
        self.total_amount = float(total)

    def _row_amount(self, row) -> Decimal:
        book, nrv = _money(row.book_value), _money(row.get("net_realizable_value"))
        if Decimal(str(row.qty or 0)) <= 0 or nrv < 0:
            return Decimal(0)
        if self.operation_kind == WRITEDOWN:
            return max(book - nrv, Decimal(0))
        return max(min(nrv - book, _money(row.writedown_balance)), Decimal(0))

    def before_submit(self):
        from beeone_app.ledger.postings.sales_shipment_cost import ledger_cost_on_posting

        if not ledger_cost_on_posting(self):
            frappe.throw(_(
                "Уцінка запасів змінює собівартість партій бухобліку: увімкніть в обліковій політиці організації "
                "«Собівартість у бухобліку — партіями при проведенні»"
            ))
        rows = self.get("items") or []
        if not rows:
            frappe.throw(_("Заповніть партії документа"))
        seen = set()
        for row in rows:
            key = (row.account, row.item, row.get("warehouse") or "", row.batch_type, row.batch)
            if key in seen:
                frappe.throw(_("Рядок {0}: партію {1} вже вказано в документі").format(row.idx, row.batch))
            seen.add(key)
            if Decimal(str(row.qty or 0)) <= 0:
                frappe.throw(_("Рядок {0}: партії {1} немає в залишку на дату документа").format(row.idx, row.batch))
            if _money(row.get("net_realizable_value")) < 0:
                frappe.throw(_("Рядок {0}: чиста вартість реалізації не може бути від'ємною").format(row.idx))
            if _money(row.amount) > 0:
                continue
            if self.operation_kind == WRITEDOWN:
                frappe.throw(_("Рядок {0}: чиста вартість реалізації не нижча за собівартість партії — уцінка не потрібна").format(row.idx))
            if _money(row.writedown_balance) <= 0:
                frappe.throw(_("Рядок {0}: партію {1} раніше не уцінювали — відновлювати нічого").format(row.idx, row.batch))
            frappe.throw(_("Рядок {0}: чиста вартість реалізації не вища за собівартість партії — відновлення немає").format(row.idx))

    @frappe.whitelist()
    def fill_batches(self, item=None):
        """Rows: the batches in stock on the moment (of the warehouse of the document, of `item` when given); a reversal
        takes only the batches with a writedown not yet reversed. The NRV starts equal to the book value."""
        self.check_permission("write")
        if not self.get("organization"):
            frappe.throw(_("Вкажіть організацію"))
        date, time = self._moment()
        found = []
        for (account, row_item, warehouse, batch), (qty, value) in self._balances(writedown_accounts(), item=item).items():
            if not batch or qty <= sb.EPS or (self.get("warehouse") and warehouse != self.warehouse):
                continue
            left = writedown_balance(self.organization, account, row_item, warehouse, batch, date, time, qty, self.name)
            if self.operation_kind == REVERSAL and left <= 0:
                continue
            found.append((row_item, sb._batch_moment(batch, {}), account, warehouse, batch, qty, value, left))
        self.set("items", [])
        for row_item, _moment, account, warehouse, batch, qty, value, left in sorted(found, key=lambda r: (r[0], r[1], r[4])):
            self.append("items", {
                "item": row_item, "warehouse": warehouse, "account": account, "batch_type": batch[0], "batch": batch[1],
                "qty": float(qty), "book_value": float(_money(value)), "net_realizable_value": float(_money(value)),
                "writedown_balance": float(left),
            })
        self.validate()
        return self.as_dict()
