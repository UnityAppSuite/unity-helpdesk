# Copyright (c) 2026, Frappe Technologies and Contributors
# See license.txt
"""Ticket-type routing (issue #48): a type's Team / Default Assignee / Default
Status follow the ticket when it gets the type, from every write path (insert,
Desk save, SPA update_ticket, bulk edit), and explicit choices win.

Uses a throwaway HD Team and two existing agents that belong to no team: one is
made a member (the default assignee), the other stays an outsider. Creating
User / HD Agent rows is pathologically slow on a full Walnut bench (see
test_unity_agent_candidates.py), so the agents are borrowed, not created.
"""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.api.unity_helpdesk import bulk_update_tickets, update_ticket_type_routing
from helpdesk.api.unity_helpdesk_ext import update_ticket

TEAM = "RouteTest Transport"
ROUTED_TYPE = "RouteTest Transport"
PLAIN_TYPE = "RouteTest Plain"


def _teamless_agents(count):
	return frappe.db.sql_list(
		"""SELECT a.name FROM `tabHD Agent` a
		   JOIN `tabUser` u ON u.name = a.name AND u.enabled = 1
		   WHERE a.is_active = 1 AND NOT EXISTS (
		       SELECT 1 FROM `tabHD Team Member` m
		       WHERE m.parenttype = 'HD Team' AND m.user = a.name)
		   ORDER BY a.name LIMIT %s""",
		count,
	)


def _delete(doctype, name):
	if frappe.db.exists(doctype, name):
		frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)


def _no_assignment_rules():
	"""Site Assignment Rules run after routing (frappe's "*" on_update) and are
	site data: walnut's "Calling Team - Support Rotation" matches every open
	ticket, so it would assign its own agent and pull the team back. Routing's
	job ends at clearing the outsider; that is what these tests pin."""
	return patch("frappe.automation.doctype.assignment_rule.assignment_rule.apply")


class TestTicketTypeRouting(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.db.has_column("HD Ticket Type", "custom_team"):
			raise cls.skipException("routing fields not migrated (unity_ticket_type_routing_fields)")
		agents = _teamless_agents(2)
		if len(agents) < 2:
			raise cls.skipException("needs two active HD Agents outside every team")
		cls.member, cls.outsider = agents
		frappe.get_doc(
			{"doctype": "HD Team", "team_name": TEAM, "users": [{"user": cls.member}]}
		).insert(ignore_permissions=True)
		for name in (ROUTED_TYPE, PLAIN_TYPE):
			if not frappe.db.exists("HD Ticket Type", name):
				frappe.get_doc({"doctype": "HD Ticket Type", "name": name}).insert(ignore_permissions=True)
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		for name in (ROUTED_TYPE, PLAIN_TYPE):
			_delete("HD Ticket Type", name)
		_delete("HD Team", TEAM)
		frappe.db.commit()
		super().tearDownClass()

	def setUp(self):
		self._tickets = []
		self._route(team=TEAM, default_assignee=self.member, default_status="Replied")

	def tearDown(self):
		for name in self._tickets:
			frappe.db.delete("ToDo", {"reference_type": "HD Ticket", "reference_name": name})
			_delete("HD Ticket", name)
		frappe.db.commit()

	def _route(self, **values):
		update_ticket_type_routing(ROUTED_TYPE, **values)

	def _ticket(self, ticket_type=PLAIN_TYPE):
		doc = frappe.get_doc(
			{
				"doctype": "HD Ticket",
				"subject": "routing test",
				"raised_by": "routing-test@example.com",
				"description": "parent wrote in",
				"ticket_type": ticket_type,
			}
		).insert(ignore_permissions=True)
		self._tickets.append(doc.name)
		return doc

	def _assign_outsider(self, name):
		update_ticket(name=name, assignee=self.outsider)

	def _state(self, name):
		row = frappe.db.get_value("HD Ticket", name, ["agent_group", "status", "_assign"], as_dict=True)
		open_todos = frappe.get_all(
			"ToDo",
			filters={"reference_type": "HD Ticket", "reference_name": name, "status": "Open"},
			pluck="allocated_to",
		)
		return row.agent_group, row.status, sorted(open_todos), sorted(frappe.parse_json(row._assign or "[]"))

	def _change_type(self, name, ticket_type=ROUTED_TYPE, **fields):
		doc = frappe.get_doc("HD Ticket", name)
		doc.ticket_type = ticket_type
		doc.update(fields)
		doc.save(ignore_permissions=True)

	def test_insert_routes_team_and_assignee_but_not_status(self):
		t = self._ticket(ROUTED_TYPE)
		team, status, todos, assign = self._state(t.name)
		self.assertEqual(team, TEAM)
		self.assertEqual(todos, [self.member])
		self.assertEqual(assign, [self.member])
		self.assertEqual(status, "Open", "a new ticket must not start in the default status")

	def test_type_change_moves_team_assignee_and_status(self):
		t = self._ticket()
		self._assign_outsider(t.name)
		self._change_type(t.name)
		self.assertEqual(self._state(t.name), (TEAM, "Replied", [self.member], [self.member]))

	def test_without_default_assignee_outsider_is_cleared(self):
		self._route(team=TEAM, default_status="")
		t = self._ticket()
		self._assign_outsider(t.name)
		with _no_assignment_rules():
			self._change_type(t.name)
		team, status, todos, _ = self._state(t.name)
		self.assertEqual(team, TEAM)
		self.assertEqual(todos, [])
		self.assertEqual(status, "Open", "blank default status keeps the status")

	def test_member_assignee_is_kept_without_default_assignee(self):
		self._route(team=TEAM)
		t = self._ticket()
		update_ticket(name=t.name, assignee=self.member)
		self._change_type(t.name)
		self.assertEqual(self._state(t.name)[2], [self.member])

	def test_stale_default_assignee_is_not_assigned(self):
		# Default assignee stored while a member, then removed from the team.
		frappe.db.set_value("HD Ticket Type", ROUTED_TYPE, "custom_default_assignee", self.outsider)
		t = self._ticket()
		self._assign_outsider(t.name)
		with _no_assignment_rules():
			self._change_type(t.name)
		team, _, todos, _ = self._state(t.name)
		self.assertEqual(team, TEAM)
		self.assertEqual(todos, [], "an outsider default would drag the ticket out of the team")

	def test_status_chosen_in_same_save_wins(self):
		t = self._ticket()
		self._change_type(t.name, status="Resolved")
		self.assertEqual(self._state(t.name)[1], "Resolved")

	def test_team_chosen_in_same_save_wins(self):
		t = self._ticket()
		frappe.db.set_value("HD Ticket", t.name, "agent_group", None, update_modified=False)
		self._change_type(t.name, agent_group="Calling Team")
		self.assertEqual(self._state(t.name)[0], "Calling Team")

	def test_unchanged_type_does_not_reroute(self):
		t = self._ticket(ROUTED_TYPE)
		self._assign_outsider(t.name)
		doc = frappe.get_doc("HD Ticket", t.name)
		doc.subject = "edited subject"
		doc.save(ignore_permissions=True)
		self.assertEqual(self._state(t.name)[2], [self.outsider])

	def test_spa_update_with_unchanged_assignee_still_routes(self):
		# The detail page always resends the current assignee with every save.
		t = self._ticket()
		self._assign_outsider(t.name)
		update_ticket(name=t.name, ticket_type=ROUTED_TYPE, assignee=self.outsider)
		self.assertEqual(self._state(t.name), (TEAM, "Replied", [self.member], [self.member]))

	def test_spa_update_with_new_assignee_keeps_that_assignee(self):
		t = self._ticket()
		update_ticket(name=t.name, ticket_type=ROUTED_TYPE, assignee=self.outsider)
		team, status, todos, _ = self._state(t.name)
		self.assertEqual(todos, [self.outsider])
		# The outsider has no team, so the ToDo hook (unity_agent_group rule 1)
		# owns the group, not routing.
		self.assertNotEqual(team, TEAM)
		self.assertEqual(status, "Replied")

	def test_bulk_type_change_routes(self):
		a, b = self._ticket(), self._ticket()
		for t in (a, b):
			self._assign_outsider(t.name)
		result = bulk_update_tickets(names=[a.name, b.name], field="ticket_type", value=ROUTED_TYPE)
		self.assertEqual(result["failed"], [])
		for t in (a, b):
			self.assertEqual(self._state(t.name), (TEAM, "Replied", [self.member], [self.member]))

	def test_settings_reject_assignee_outside_team(self):
		with self.assertRaises(frappe.ValidationError):
			self._route(team=TEAM, default_assignee=self.outsider)
		with self.assertRaises(frappe.ValidationError):
			self._route(team="", default_assignee=self.member)
