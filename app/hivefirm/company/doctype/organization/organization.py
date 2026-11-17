"""Organization catalog."""

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.company.utils import is_used, next_code


class Organization(HiveFirmCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype)
        self.name = self.code

    def onload(self):
        self.set_onload("has_documents", bool(self.name) and is_used(self.doctype, self.name))

    def actual_address_for_print(self):
        return self.actual_address or self.legal_address
