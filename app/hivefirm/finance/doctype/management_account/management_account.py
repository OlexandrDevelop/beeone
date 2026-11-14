# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Management Account catalog controller."""

import frappe
from hivefirm.core.catalog import HiveFirmCatalog


class ManagementAccount(HiveFirmCatalog):
    """Hierarchical management account catalog."""

    nsm_parent_field = "parent_account"
