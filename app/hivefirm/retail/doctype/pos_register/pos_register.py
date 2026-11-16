# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""POS Register (ROZ-003): retail cash register of a store with its cashiers table.

Single source of truth: docs/роздріб/каси-рро.md.
Value checks and field filters belong to later tasks (ROZ-040…ROZ-044).
"""

from hivefirm.company.utils import next_code
from hivefirm.core.catalog import HiveFirmCatalog


class POSRegister(HiveFirmCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype)
        self.name = self.code

    def validate(self):
        super().validate()
        # `disabled` is the docs identifier of the deletion mark: keep it as a mirror
        self.disabled = 1 if self.deletion_mark else 0
