# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Fiscal Device Setting (ROZ-002): connection settings of a fiscal device / PRRO.

Single source of truth: docs/роздріб/фіскальні-пристрої.md.
Value checks (uniqueness, https, emulator ban) belong to later tasks.
"""

from hivefirm.company.utils import next_code
from frappe.utils.password import get_decrypted_password

from hivefirm.core.catalog import HiveFirmCatalog
from hivefirm.retail.fiscal.secrets import PASSWORD_FIELDS


class FiscalDeviceSetting(HiveFirmCatalog):
    def autoname(self):
        self.code = self.code or next_code(self.doctype, digits=9)
        self.name = self.code

    def validate(self):
        super().validate()
        # `disabled` is the docs identifier of the deletion mark: keep it as a mirror
        self.disabled = 1 if self.deletion_mark else 0
        self.keep_stored_secrets()

    def keep_stored_secrets(self):
        """Empty input of a Password field keeps the stored value (ROZ-023).

        Frappe removes the stored value on an empty field; here an empty field means "not changed".
        The platform dummy value (asterisks) makes _save_passwords skip the field.
        """
        if self.is_new():
            return
        for fieldname in PASSWORD_FIELDS:
            if not self.get(fieldname) and get_decrypted_password(
                self.doctype, self.name, fieldname, raise_exception=False
            ):
                self.set(fieldname, "*****")

    def as_dict(self, *args, **kwargs):
        """Do not return fields removed by apply_fieldlevel_read_permissions (not even as None).

        Secrets must be absent from API responses for users without the permlevel read right.
        """
        data = super().as_dict(*args, **kwargs)
        for df in self.meta.fields:
            if df.permlevel and df.fieldname not in self.__dict__:
                data.pop(df.fieldname, None)
        return data
