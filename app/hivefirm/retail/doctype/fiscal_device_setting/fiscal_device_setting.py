# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Fiscal Device Setting (ROZ-002): connection settings of a fiscal device / PRRO.

Single source of truth: docs/роздріб/фіскальні-пристрої.md.
Value checks (uniqueness, https, emulator ban) belong to later tasks.
"""

from hivefirm.company.utils import next_code
from hivefirm.core.catalog import HiveFirmCatalog


class FiscalDeviceSetting(HiveFirmCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype, digits=9)
        self.name = self.code

    def validate(self):
        super().validate()
        # `disabled` is the docs identifier of the deletion mark: keep it as a mirror
        self.disabled = 1 if self.deletion_mark else 0

    def as_dict(self, *args, **kwargs):
        """Do not return fields removed by apply_fieldlevel_read_permissions (not even as None).

        Secrets must be absent from API responses for users without the permlevel read right.
        """
        data = super().as_dict(*args, **kwargs)
        for df in self.meta.fields:
            if df.permlevel and df.fieldname not in self.__dict__:
                data.pop(df.fieldname, None)
        return data
