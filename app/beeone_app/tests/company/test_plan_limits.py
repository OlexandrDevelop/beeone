# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""BeeOne Cloud: the plan limits the number of organizations (frappe.beeone.plan_limits); the demo organization and the
ones marked for deletion are not counted."""

from unittest.mock import patch

import frappe
from frappe.beeone import plan_limits

from beeone_app.company.first_run import DEMO_TAG
from beeone_app.tests.base import BeeOneTestCase
from beeone_app.tests.factories.company import make_organization


def active_organizations():
    return frappe.db.count("Organization", {"deletion_mark": 0})


class TestPlanLimits(BeeOneTestCase):
    def limit(self, organizations):
        return patch.object(plan_limits, "limits", return_value={"users": 0, "organizations": organizations})

    def test_new_organization_over_the_limit_is_refused(self):
        with self.limit(active_organizations() + 1):
            make_organization()
            with self.assertRaises(frappe.ValidationError):
                make_organization()

    def test_no_limit(self):
        with self.limit(0):
            make_organization()
            make_organization()

    def test_demo_and_marked_organizations_are_not_counted(self):
        demo = make_organization()
        frappe.db.set_value("Organization", demo.name, "_user_tags", f",{DEMO_TAG}", update_modified=False)
        marked = make_organization()
        make_organization()  # deletion_mark needs one more organization that stays
        marked.reload()
        marked.deletion_mark = 1
        marked.save(ignore_permissions=True)
        with self.limit(active_organizations()):  # the demo one is free: one more fits
            make_organization()
            # unmarking the marked one is one more organization
            marked.reload()
            marked.deletion_mark = 0
            with self.assertRaises(frappe.ValidationError):
                marked.save(ignore_permissions=True)

    def test_usage_counts_the_organizations_through_the_hook(self):
        from beeone_app.company.doctype.organization.organization import count_plan_organizations

        make_organization()
        self.assertEqual(plan_limits.usage()["organizations"], count_plan_organizations())
        self.assertEqual(count_plan_organizations(), active_organizations())
