import frappe

from helpdesk.utils import extract_mentions


def notify_mentions(html, user_from, reference_ticket=None, reference_comment=None):
	"""Create one HD Notification (which emails the user) per agent mentioned in `html`.

	The mention markup comes from the client, so only active HD Agents are notified:
	a forged `data-id` can't make the server email an arbitrary user. Self-mentions are
	skipped. A comment's mentions are deduped per (comment, user), so editing a note
	notifies only the users it didn't mention before.
	"""
	emails = {m.email for m in extract_mentions(html) if m.email and m.email != user_from}
	if not emails:
		return
	agents = frappe.get_all(
		"HD Agent",
		filters={"user": ["in", sorted(emails)], "is_active": 1},
		pluck="user",
		order_by="user asc",
	)
	for user_to in agents:
		if reference_comment and frappe.db.exists(
			"HD Notification",
			{"notification_type": "Mention", "reference_comment": reference_comment, "user_to": user_to},
		):
			continue
		frappe.get_doc(
			{
				"doctype": "HD Notification",
				"notification_type": "Mention",
				"user_from": user_from,
				"user_to": user_to,
				"message": html,
				"reference_ticket": reference_ticket,
				"reference_comment": reference_comment,
			}
		).insert(ignore_permissions=True)


class HasMentions:
	def notify_mentions(self):
		"""Notify users mentioned in `mentions_field` (HTML)."""
		mentions_field = getattr(self, "mentions_field", None)
		if not mentions_field:
			return
		# Only comment (in tickets) has mentions as of now
		is_comment = self.doctype == "HD Ticket Comment"
		notify_mentions(
			self.get(mentions_field),
			self.owner,
			reference_ticket=self.reference_ticket if is_comment else None,
			reference_comment=self.name if is_comment else None,
		)
