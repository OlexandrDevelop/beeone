"""Source: docs/адміністрування/групи-доступу.md:43, 173–180.

An applicable access kind with no allowed values must not become unrestricted.
"""
import frappe
from hivefirm.tests.base import HiveFirmTestCase
from hivefirm.tests.factories.administration import make_access_profile, make_access_group
from hivefirm.counterparties.access import allowed_access_groups


class TestEmptyAccessGroup(HiveFirmTestCase):
    def test_empty_union_denies_nonempty_counterparty_groups(self):
        with self.as_user(["Менеджер з продажу"]):
            user = frappe.session.user
            profile = make_access_profile(access_kinds=[{"access_kind": "counterparty_group"}])
            make_access_group(
                profile=profile.name, users=[{"user": user}],
                all_counterparty_groups=0, counterparty_groups=[],
            )
            self.assertEqual(allowed_access_groups(user), [], "Empty allowed union must deny grouped counterparties")
