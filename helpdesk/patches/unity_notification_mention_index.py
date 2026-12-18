"""Add an index on `tabHD Notification` (reference_ticket, user_to).

An @mention grants the mentioned agent access to the ticket, so the Unity
ticket-access check looks up "was this user mentioned on this ticket?" on every
ticket request from a non-admin who isn't assigned. Without an index that is a
full scan of the notification table (~380 ms at 42k rows).

Idempotent — `frappe.db.add_index` is a no-op when the named index exists.
"""

import frappe

from helpdesk.patches._unity_patch import run_patch


def execute():
	run_patch("unity_notification_mention_index", _run)


def _run():
	if not frappe.db.exists("DocType", "HD Notification"):
		return
	frappe.db.add_index(
		"HD Notification", ["reference_ticket", "user_to"], index_name="ticket_user_to_unity_idx"
	)
	frappe.db.commit()
