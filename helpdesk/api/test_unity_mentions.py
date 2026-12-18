# Copyright (c) 2026, Frappe Technologies and Contributors
# See license.txt
"""@mentions from the Unity editors (issue #49): who gets an HD Notification, and
that the customer-facing email never carries the mention markup.

Uses two existing active agents: creating a User / HD Agent is pathologically slow
on benches carrying the full Walnut app set (see test_unity_agent_candidates.py).
"""

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.api.unity_helpdesk import _get_capabilities
from helpdesk.api.unity_helpdesk_ext import add_comment, get_ticket_detail, reply, update_comment
from helpdesk.utils import extract_mentions, flatten_mentions


def _chip(email, label):
	return (
		f'<span class="mention" data-type="mention" data-id="{email}" '
		f'data-label="{label}" contenteditable="false">@{label}</span>'
	)


class TestUnityMentions(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.agents = frappe.get_all(
			"HD Agent",
			filters={"is_active": 1, "user": ["not in", ["Administrator", "Guest"]]},
			pluck="user",
			order_by="user asc",
			limit=2,
		)

	def setUp(self):
		if len(self.agents) < 2:
			self.skipTest("needs two active HD Agents on this site")
		frappe.set_user("Administrator")
		self.a, self.b = self.agents
		self.ticket = frappe.get_doc(
			{
				"doctype": "HD Ticket",
				"subject": "mention test",
				"raised_by": "mention-parent@example.com",
				"description": "opening message",
			}
		).insert(ignore_permissions=True)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.delete("HD Notification", {"reference_ticket": self.ticket.name})
		frappe.delete_doc("HD Ticket", self.ticket.name, force=True, ignore_permissions=True)

	def _notified(self):
		return sorted(
			frappe.get_all(
				"HD Notification",
				filters={"reference_ticket": self.ticket.name, "notification_type": "Mention"},
				pluck="user_to",
			)
		)

	def test_flatten_keeps_text_and_drops_user_id(self):
		html = f"<p>Hi {_chip(self.a, 'Agent A')}, please check</p>"
		self.assertEqual(extract_mentions(html)[0].email, self.a)
		flat = flatten_mentions(html)
		self.assertEqual(flat, "<p>Hi @Agent A, please check</p>")
		self.assertEqual(extract_mentions(flat), [])
		self.assertEqual(flatten_mentions("<p>no chips</p>"), "<p>no chips</p>")

	def test_note_notifies_every_mentioned_agent(self):
		add_comment(self.ticket.name, f"<p>{_chip(self.a, 'A')} {_chip(self.b, 'B')}</p>")
		self.assertEqual(self._notified(), [self.a, self.b])

	def test_editing_a_note_notifies_only_new_mentions(self):
		note = add_comment(self.ticket.name, f"<p>{_chip(self.a, 'A')}</p>")["comment"]
		# A stays first: the old dedupe `return`ed on the first already-notified user,
		# so B was never notified.
		update_comment(note["name"], f"<p>{_chip(self.a, 'A')} and {_chip(self.b, 'B')}</p>")
		self.assertEqual(self._notified(), [self.a, self.b])
		update_comment(note["name"], f"<p>only {_chip(self.a, 'A')} {_chip(self.b, 'B')}</p>")
		self.assertEqual(self._notified(), [self.a, self.b])

	def test_non_agents_and_self_are_not_notified(self):
		add_comment(
			self.ticket.name,
			f"<p>{_chip('outsider@example.com', 'X')} {_chip('Administrator', 'Me')}</p>",
		)
		self.assertEqual(self._notified(), [])

	def test_reply_notifies_agent_and_email_has_no_mention_markup(self):
		comm = reply(self.ticket.name, f"<p>Looping in {_chip(self.a, 'Agent A')}</p>")["communication"]
		self.assertEqual(self._notified(), [self.a])
		self.assertIn("@Agent A", comm["content"])
		self.assertNotIn(self.a, comm["content"])
		self.assertNotIn("data-type", comm["content"])

	def test_mentioned_agent_can_open_unassigned_ticket(self):
		viewer = next(
			(
				u
				for u in frappe.get_all("HD Agent", filters={"is_active": 1}, pluck="user")
				if not _get_capabilities(u).can_view_all_tickets
				and u not in (self.ticket.get("_assign") or "")
			),
			None,
		)
		if not viewer:
			self.skipTest("needs an active agent without view-all access")
		frappe.set_user(viewer)
		self.assertRaises(frappe.PermissionError, get_ticket_detail, self.ticket.name)
		frappe.set_user("Administrator")
		add_comment(self.ticket.name, f"<p>{_chip(viewer, 'V')}</p>")
		frappe.set_user(viewer)
		self.assertEqual(get_ticket_detail(self.ticket.name)["name"], self.ticket.name)

	def test_notification_links_to_unity_note(self):
		previous_ui = frappe.db.get_single_value("HD Settings", "helpdesk_ui")
		self.addCleanup(frappe.db.set_single_value, "HD Settings", "helpdesk_ui", previous_ui)
		frappe.db.set_single_value("HD Settings", "helpdesk_ui", "Unity Helpdesk")
		note = add_comment(self.ticket.name, f"<p>{_chip(self.a, 'A')}</p>")["comment"]
		notification = frappe.get_last_doc("HD Notification", {"reference_comment": note["name"]})
		self.assertTrue(
			notification.get_url().endswith(f"/unity-helpdesk/tickets/{self.ticket.name}#{note['name']}")
		)
