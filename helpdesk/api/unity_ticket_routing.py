# Copyright (c) 2026, Frappe Technologies and Contributors
# For license information, please see license.txt
"""Route an HD Ticket by its Ticket Type (issue #48).

An HD Ticket Type can carry three optional routing fields (patch
unity_ticket_type_routing_fields):

  custom_team              -> the ticket moves to this team (agent_group)
  custom_default_assignee  -> assigned on the move; must be a member of the team
  custom_default_status    -> applied when an agent CHANGES the type (not on insert)

Two halves, called from HDTicket:

  route_by_ticket_type   before_validate, after set_ticket_type(): sets
                         agent_group / status on the doc so the normal save
                         (SLA, activity log, Version) records them.
  assign_routed_ticket   on_update: the ToDo work, which needs the saved row.
                         Runs BEFORE frappe's "*" on_update assignment_rule.apply,
                         so with no default assignee the team's Assignment Rule
                         still gets to pick someone once the outsider is cleared.

Why the default assignee must be a team member: assigning fires
unity_agent_group.on_todo_change, which moves agent_group to the assignee's
team. A member keeps it on the routed team (its rule 2, a no-op); an outsider
would drag the ticket straight back out. A stale default (member removed since)
is therefore ignored rather than assigned.

Explicit choices win. On insert a team other than the DocField default
("Calling Team", an edu_quality Property Setter) is kept, as is a team changed
in the same save. Callers that assign explicitly in the same request
(unity_helpdesk_ext create_ticket / update_ticket) set
`flags.unity_explicit_assignee` to the user, or "" for an explicit clear: a
named assignee already decided the team through the ToDo hook, so neither the
team nor the assignee is routed; a clear still routes the team but assigns
nobody.
"""

import frappe
from frappe.desk.form.assign_to import _add as add_assignment
from frappe.desk.form.assign_to import clear as clear_assignments

from helpdesk.utils import publish_event

TICKET_DOCTYPE = "HD Ticket"
TICKET_TYPE_DOCTYPE = "HD Ticket Type"
ROUTING_FIELDS = ("custom_team", "custom_default_assignee", "custom_default_status")
_FINAL_STATUSES = ("Resolved", "Closed")


def get_ticket_type_routing(ticket_type):
	"""Routing fields of a ticket type as a dict, or None when it routes nothing.

	Cached doc read: frappe clears it on every HD Ticket Type save/set_value. On a
	site that hasn't run the patch the fields are simply absent, so None.
	"""
	if not ticket_type:
		return None
	routing = frappe.get_cached_value(TICKET_TYPE_DOCTYPE, ticket_type, ROUTING_FIELDS, as_dict=True)
	if not routing or not any(routing.values()):
		return None
	return routing


def is_team_member(team, user):
	return bool(
		team
		and user
		and frappe.db.exists("HD Team Member", {"parenttype": "HD Team", "parent": team, "user": user})
	)


def _team_set_explicitly(ticket):
	if ticket.is_new():
		default = ticket.meta.get_field("agent_group").default
		return bool(ticket.agent_group) and ticket.agent_group != default
	return ticket.has_value_changed("agent_group")


def route_by_ticket_type(ticket):
	if frappe.flags.in_install or frappe.flags.in_patch or frappe.flags.in_migrate:
		return
	if not ticket.is_new() and not ticket.has_value_changed("ticket_type"):
		return
	routing = get_ticket_type_routing(ticket.ticket_type)
	if not routing:
		return

	explicit_assignee = ticket.flags.get("unity_explicit_assignee")
	team = routing.custom_team
	if team and not explicit_assignee and not _team_set_explicitly(ticket):
		ticket.agent_group = team
		if explicit_assignee is None:
			ticket.flags.unity_route_to_team = team

	status = routing.custom_default_status
	# A status picked in the same save wins, and so does putting the ticket On
	# Hold (a virtual status carried by custom_is_on_hold).
	status_chosen = ticket.has_value_changed("status") or (
		ticket.get("custom_is_on_hold") and ticket.has_value_changed("custom_is_on_hold")
	)
	if status and not ticket.is_new() and not status_chosen:
		ticket.status = status
		if status in _FINAL_STATUSES and ticket.meta.has_field("custom_is_on_hold"):
			ticket.custom_is_on_hold = 0


def assign_routed_ticket(ticket):
	team = ticket.flags.pop("unity_route_to_team", None)
	if not team:
		return

	default_assignee = (get_ticket_type_routing(ticket.ticket_type) or {}).get("custom_default_assignee")
	if not is_team_member(team, default_assignee):
		default_assignee = None
	current = frappe.get_all(
		"ToDo",
		filters={"reference_type": TICKET_DOCTYPE, "reference_name": ticket.name, "status": "Open"},
		pluck="allocated_to",
	)

	if default_assignee:
		if current == [default_assignee]:
			return
		clear_assignments(TICKET_DOCTYPE, ticket.name, ignore_permissions=True)
		add_assignment(
			{"doctype": TICKET_DOCTYPE, "name": ticket.name, "assign_to": [default_assignee]},
			ignore_permissions=True,
		)
		ticket.notify_agent(default_assignee, "Assignment")
	elif any(not is_team_member(team, user) for user in current):
		clear_assignments(TICKET_DOCTYPE, ticket.name, ignore_permissions=True)
	else:
		return

	# The ToDo writes refreshed `_assign` with a raw set_value. Mirror it on this
	# doc so a later save of the same object can't write the stale value back.
	ticket._assign = frappe.db.get_value(TICKET_DOCTYPE, ticket.name, "_assign")
	publish_event("helpdesk:ticket-assignee-update", {"name": ticket.name})
