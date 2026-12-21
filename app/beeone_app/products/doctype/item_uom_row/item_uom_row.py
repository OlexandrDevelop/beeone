# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

from frappe.model.document import Document


class ItemUOMRow(Document):
    """Row of the tab «Одиниці виміру» of Item: a view of an Item UOM record, edited in cells.

    The rows are not a store: Item.on_update writes them to Item UOM and clears them, Item.onload fills them from Item UOM
    (docs/номенклатура/одиниці-виміру.md, «Вкладка в картці»).
    """
