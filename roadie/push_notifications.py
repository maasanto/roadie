import re
from html import unescape
from urllib.parse import quote, urlsplit

import frappe
from frappe.frappeclient import FrappeException
from frappe.push_notification import PushNotification
from frappe.utils import get_url, strip_html

from roadie.api import (
	DRIVE_FILE_NOTIFICATIONS,
	DRIVE_NOTIFICATION,
	DIRECTORY_DOCTYPES,
	DRIVE_ROLE,
	EMAIL_FILTERS,
	MAILBOX_ROLES,
	SEARCH_DOCTYPES,
	_thread_of,
	drive_document_paths,
	suite_document_path,
)
from roadie.mentions import record_path

# The relay keys its Firebase credentials by project, so this must match the project registered there.
PUSH_PROJECT = "roadie"
SPA_ROUTE = "/roadie"
PUSH_ICON = "/assets/roadie/pwa/icon-192.png"
# How the relay says a user has no device. Matching the message keeps every other relay error loud.
NOT_SUBSCRIBED = "not subscribed to push notifications"
# Without a break, the paragraphs of a comment or a reminder run into one another once the tags are gone.
PARAGRAPH_BREAK = re.compile(r"<br\s*/?>|</(?:p|div|li)>", re.IGNORECASE)
# A user default rather than a field: the choice is the member's own, whichever device they turned push on.
EMAIL_PUSH_DEFAULT = "roadie_push_received_emails"


def is_push_configured() -> bool:
	"""A restored backup keeps Push Notification Settings enabled but loses the relay URL, which lives in site config."""
	return bool(frappe.conf.push_relay_server_url) and PushNotification(PUSH_PROJECT).is_enabled()


def queue_push(notification_log, method=None):
	"""Every Notification Log is a row in the in-app panel, so each one also reaches the member's devices."""
	if is_push_configured():
		frappe.enqueue(
			"roadie.push_notifications.send_push",
			queue="short",
			enqueue_after_commit=True,
			notification_log=notification_log.name,
		)


def queue_drive_push(drive_notification, method=None):
	"""Drive's own notifications are rows in the panel too, for those who can open Drive."""
	if (
		drive_notification.notif_doctype == DRIVE_FILE_NOTIFICATIONS["notif_doctype"]
		and DRIVE_ROLE in frappe.get_roles(drive_notification.to_user)
		and is_push_configured()
	):
		frappe.enqueue(
			"roadie.push_notifications.send_drive_push",
			queue="short",
			enqueue_after_commit=True,
			drive_notification=drive_notification.name,
		)


@frappe.whitelist()
def are_email_pushes_enabled() -> bool:
	frappe.only_for(MAILBOX_ROLES)
	return bool(frappe.defaults.get_user_default(EMAIL_PUSH_DEFAULT))


@frappe.whitelist(methods=["POST"])
def set_email_pushes_enabled(enabled: bool) -> None:
	frappe.only_for(MAILBOX_ROLES)
	if enabled:
		frappe.defaults.set_user_default(EMAIL_PUSH_DEFAULT, 1)
	else:
		frappe.defaults.clear_user_default(EMAIL_PUSH_DEFAULT)


def queue_email_push(communication, method=None):
	"""Opt-in only: a band mailbox gets far more mail than most members want on their phone."""
	if not (_is_new_received_email(communication) and is_push_configured()):
		return
	# One job per member, so a relay error for one device doesn't cost the others their push.
	for user in _email_push_recipients(communication):
		frappe.enqueue(
			"roadie.push_notifications.send_email_push",
			queue="short",
			enqueue_after_commit=True,
			communication=communication.name,
			user=user,
		)


def _is_new_received_email(communication) -> bool:
	"""A mailbox's first sync backfills hundreds of old emails, and mail read elsewhere arrives seen. A reply the band
	wrote from another mail client is pulled back as received too, from the mailbox's own address."""
	return (
		communication.sent_or_received == "Received"
		and all(communication.get(field) == value for field, value in EMAIL_FILTERS.items())
		and bool(communication.email_account)
		and not communication.seen
		and not frappe.flags.initial_sync
		and communication.sender
		!= frappe.db.get_value("Email Account", communication.email_account, "email_id")
	)


def send_email_push(communication: str, user: str) -> None:
	# Deleting spam from the Inbox can beat the queue to it.
	if not frappe.db.exists("Communication", communication):
		return
	email = frappe.get_doc("Communication", communication)
	# Read once the email is committed: Frappe threads it and links its contacts' records during the insert.
	directory_links = [link for link in email.timeline_links if link.link_doctype in DIRECTORY_DOCTYPES]
	thread = _thread_of(email, directory_links)
	_send_to_user(
		user,
		title=email.sender_full_name or email.sender,
		body=_plain_text(email.subject),
		link=get_url(f"{SPA_ROUTE}/inbox/{quote(thread['doctype'])}/{quote(thread['name'], safe='')}"),
		icon=get_url(PUSH_ICON),
		strip_html=False,
	)


def _email_push_recipients(communication) -> list[str]:
	"""Frappe only opens an email to the users linked to its Email Account, and Roadie's Inbox to its roles."""
	opted_in = frappe.get_all(
		"DefaultValue", filters={"defkey": EMAIL_PUSH_DEFAULT, "defvalue": "1"}, pluck="parent"
	)
	if not opted_in:
		return []
	return frappe.get_all(
		"User",
		filters=[
			["name", "in", opted_in],
			# A member copied on their own email needs no push about it.
			["name", "!=", communication.sender],
			["enabled", "=", 1],
			["User Email", "email_account", "=", communication.email_account],
			["Has Role", "role", "in", MAILBOX_ROLES],
		],
		pluck="name",
		distinct=True,
	)


def send_drive_push(drive_notification: str) -> None:
	notification = frappe.get_doc(DRIVE_NOTIFICATION, drive_notification)
	file_name = notification.notif_doctype_name
	_send_to_user(
		notification.to_user,
		title=notification.message,
		body="",
		link=get_url(drive_document_paths([file_name]).get(file_name, SPA_ROUTE)),
		icon=get_url(PUSH_ICON),
		strip_html=False,
	)


def send_push(notification_log: str) -> None:
	notification = frappe.get_doc("Notification Log", notification_log)
	_send_to_user(
		notification.for_user,
		title=_plain_text(notification.subject),
		body=_plain_text(notification.email_content),
		link=get_url(_push_path(notification)),
		icon=get_url(PUSH_ICON),
		# Already plain: a second pass would delete text like "doors < 18h" that the first one unescaped
		strip_html=False,
	)


def _send_to_user(user: str, **message) -> None:
	"""Most members never turn push on, and the relay refuses those as an error: an Error Log per notification."""
	try:
		PushNotification(PUSH_PROJECT).send_notification_to_user(user, **message)
	except FrappeException as error:
		if NOT_SUBSCRIBED not in str(error):
			raise


def _push_path(notification) -> str:
	"""A push about a record opens it, as the in-app panel does (openNotification in NotificationPanel.vue)."""
	if notification.document_name and notification.document_type in SEARCH_DOCTYPES:
		return record_path(notification.document_type, notification.document_name)
	return suite_document_path(notification) or _spa_path(notification.link)


def _spa_path(link: str | None) -> str:
	"""Reminders link to the Desk form, which members can't open, so their push opens Roadie instead."""
	path = urlsplit(link or "").path
	return path if path.startswith(SPA_ROUTE) else SPA_ROUTE


def _plain_text(html: str | None) -> str:
	"""A system notification shows text verbatim, and subjects carry markup like <strong>John Doe</strong>."""
	paragraphs = PARAGRAPH_BREAK.sub("\n", html or "")
	return unescape(strip_html(paragraphs)).strip()
