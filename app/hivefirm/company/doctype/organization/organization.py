"""Organization catalog."""

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.company.utils import next_code


class Organization(HiveFirmCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype)
        self.name = self.code
