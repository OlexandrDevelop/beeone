"""Business Unit catalog: warehouses, retail stores and departments."""

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.core.choice import choice
from hivefirm.company.utils import next_code


@choice("Business Unit", "parent_business_unit", message="„{значення}“ не є групою", allow_groups=True)
def parent_business_unit_choice(doc, row=None):
    """The parent of a business unit can only be a group."""
    return {"is_group": 1}


class BusinessUnit(HiveFirmCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype)
        self.name = self.code
