"""Add routing custom fields to HD Ticket Type: Team, Default Assignee, Default Status.

When a ticket gets a type (by keyword on insert, or by an agent changing it)
helpdesk/api/unity_ticket_routing.py moves it to the type's team, assigns the
type's default assignee (or clears an assignee who is not in that team), and on
a type change applies the type's default status. See issue #48.

Idempotent: `create_custom_fields` with `update=True` is a no-op when the
fields already exist. The execute() body is invoked both from patches.txt
(existing sites) and from `ensure_unity_custom_fields` (fresh installs).

Prints to stdout in the [unity-patch:NAME] format so deploy-time failures
surface inline in the migrate output rather than getting buried in the
Error Log doctype.
"""
import time
import traceback

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


_PATCH_NAME = "unity_ticket_type_routing_fields"
_DOCTYPE = "HD Ticket Type"
_FIELDS = [
	{
		"fieldname": "custom_team",
		"fieldtype": "Link",
		"options": "HD Team",
		"label": "Team",
		"description": "Tickets of this type move to this team when the type is set or changed.",
		"insert_after": "priority",
	},
	{
		"fieldname": "custom_default_assignee",
		"fieldtype": "Link",
		"options": "HD Agent",
		"label": "Default Assignee",
		"description": (
			"Assigned when a ticket moves to this type. Must be a member of the Team. "
			"Blank: an assignee outside the Team is cleared and the Team's Assignment Rule picks."
		),
		"depends_on": "custom_team",
		"insert_after": "custom_team",
	},
	{
		"fieldname": "custom_default_status",
		"fieldtype": "Select",
		"options": "\nOpen\nReplied\nResolved\nClosed",
		"label": "Default Status",
		"description": "Applied when an agent changes a ticket to this type. Blank keeps the status.",
		"insert_after": "custom_default_assignee",
	},
]


def _report(level, message):
	prefix = f"[unity-patch:{_PATCH_NAME}]"
	line = f"{prefix} {level}: {message}"
	print(line, flush=True)
	if level == "ERROR":
		frappe.logger().error(line)
	else:
		frappe.logger().info(line)


def _missing_columns():
	return [f["fieldname"] for f in _FIELDS if not frappe.db.has_column(_DOCTYPE, f["fieldname"])]


def execute():
	start = time.monotonic()
	try:
		if not frappe.db.exists("DocType", _DOCTYPE):
			_report("INFO", f"{_DOCTYPE} doctype not present yet - nothing to do")
			return

		if not _missing_columns():
			_report("INFO", "routing columns already present on tabHD Ticket Type - skipping")
			return

		create_custom_fields({_DOCTYPE: _FIELDS}, update=True)
		frappe.clear_cache(doctype=_DOCTYPE)
		frappe.db.commit()

		# Same belt-and-braces as unity_ticket_type_color_field: if the deferred
		# meta reload didn't materialise a column, add it directly. Link and
		# Select fields are both VARCHAR(140).
		for fieldname in _missing_columns():
			_report("INFO", f"{fieldname} column missing after create_custom_fields; falling back to ALTER TABLE")
			frappe.db.sql(f"ALTER TABLE `tabHD Ticket Type` ADD COLUMN `{fieldname}` varchar(140) DEFAULT NULL")
			frappe.db.commit()

		missing = _missing_columns()
		if missing:
			_report(
				"ERROR",
				f"columns still missing after fallback ALTER TABLE: {', '.join(missing)} - "
				"check tabPatch Log + tabCustom Field for inconsistent state",
			)
		else:
			_report("INFO", "routing fields ensured on HD Ticket Type")
	except Exception as exc:
		_report("ERROR", f"add_custom_fields failed: {exc}")
		frappe.log_error(title=f"{_PATCH_NAME}: add_custom_fields", message=traceback.format_exc())
		# Logged above; do NOT re-raise - migrate must continue (deploy-safety).
	finally:
		_report("INFO", f"done in {time.monotonic() - start:.2f}s")
