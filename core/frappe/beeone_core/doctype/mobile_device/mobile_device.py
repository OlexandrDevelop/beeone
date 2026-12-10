# Copyright (c) 2026, beeone contributors
# License: MIT. See LICENSE

from frappe.model.document import Document


class MobileDevice(Document):
	"""A device of the mobile interface (`/m`) of a user: the Web Push subscription, the events it receives and the hash
	of its session (frappe/beeone/mobile). The user manages their own devices through the API, not the form."""

	pass
