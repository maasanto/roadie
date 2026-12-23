app_name = "roadie"
app_title = "Roadie"
app_publisher = "Antoine Maas"
app_description = "Track the people, places and deadlines that get the band booked"
app_email = "antoine.maas@okte.io"
app_license = "agpl-3.0"
app_logo_url = "/assets/roadie/logo.svg"

add_to_apps_screen = [
	{
		"name": app_name,
		"logo": app_logo_url,
		"title": app_title,
		"route": "/roadie",
		"has_permission": "roadie.api.has_app_permission",
	}
]

use_json_request_body = True
require_type_annotated_api_methods = True

website_route_rules = [{"from_route": "/roadie/<path:app_path>", "to_route": "roadie"}]
page_renderer = ["roadie.page_renderers.RoadieServiceWorker"]

# The app was called Band CRM and served at /band: keep old bookmarks working
website_redirects = [{"source": r"/band(/.*)?", "target": r"/roadie\1", "forward_query_parameters": True}]

# Members are website users: logging in lands them on the SPA, never on Desk
role_home_page = {"Band Member": "roadie"}

# A band has no admin: any member brings in the next one, who joins as a member and nothing more
user_invitation = {"allowed_roles": {"Band Member": ["Band Member"], "System Manager": ["Band Member"]}}

# Tests only: they look members up by email, while Dodock now gives new users a random ID, as live sites do
email_as_user_id_in_tests = True

after_install = "roadie.install.after_install"
after_uninstall = "roadie.install.after_uninstall"

# Read by the dokos_ai app to serve the agent skill in roadie/roadie/skills; inert on a site without it
dokos_ai_skills = ["roadie"]

extend_doctype_class = {"Email Account": ["roadie.sent_folder.SentFolderEmailAccount"]}

doc_events = {
	"Comment": {
		"before_insert": "roadie.comments.set_author",
		"after_insert": "roadie.mentions.notify_mentioned_members",
	},
	"User": {"validate": "roadie.mailbox_access.link_new_member_to_every_mailbox"},
	"Email Account": {"after_insert": "roadie.mailbox_access.link_every_member"},
	"User Invitation": {"before_insert": "roadie.invitations.keep_invitee_in_roadie"},
	"Notification Log": {"after_insert": "roadie.push_notifications.queue_push"},
	"Communication": {"after_insert": "roadie.push_notifications.queue_email_push"},
	# Only fires on sites with Suite, the app that defines it.
	"Drive Notification": {"after_insert": "roadie.push_notifications.queue_drive_push"},
	# The forms Roadie edits, so a URL field added in Desk takes acme.com too.
	**{
		doctype: {"before_validate": "roadie.urls.imply_https"}
		for doctype in ("Gig", "Festival Edition", "Festival", "Venue", "Promoter", "Band")
	},
}

fixtures = [
	{"dt": "Role", "filters": [["name", "=", "Band Member"]]},
	{"dt": "Notification", "filters": [["module", "=", "Roadie"]]},
	# By name: the fields a band adds to its own forms are Custom Fields too, and are theirs, not the app's.
	{"dt": "Custom Field", "filters": [["name", "=", "User-roadie_confirms_availability"]]},
]
