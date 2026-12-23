import { call, useCall } from "frappe-ui";
import { onMounted, onUnmounted, ref } from "vue";

const SIGNATURE_TIMEOUT_MS = 2000;

// Awaited before a composer opens: the page's signature dates from when Roadie was opened, and Desk may have changed
// it since. On a failed or slow request the email opens with the one the page has.
export function refreshSignature() {
	const refresh = call("roadie.api.get_current_signature")
		.then((signature) => (window.email_signature = signature))
		.catch((error) => console.error("Could not refresh the email signature", error));
	return Promise.race([refresh, new Promise((resolve) => setTimeout(resolve, SIGNATURE_TIMEOUT_MS))]);
}

// One request shared by every screen, so the sidebar's Inbox badge drops as soon as one of them marks mail read.
export const unreadEmailCount = useCall({ url: "/api/v2/method/roadie.api.get_unread_email_count" });

// Module scope: a delete still waiting on its toast must outlive the thread it was made from, which remounts when
// the reader moves on. Threads hide these emails and the mailbox the rows they empty. An email stays hidden once
// deleted, its name never comes back.
export const deletedEmails = ref(new Set());

// Nothing tells the app that mail arrived, so it asks again whenever the member may be looking at it.
const MAIL_REFRESH_INTERVAL_MS = 60 * 1000;

export function refreshWhileVisible(reload) {
	function refresh() {
		// Offline, the failed request would swap what is shown for an error.
		if (document.visibilityState === "visible" && navigator.onLine) reload();
	}

	let refreshTimer = null;
	onMounted(() => {
		document.addEventListener("visibilitychange", refresh);
		window.addEventListener("online", refresh);
		refreshTimer = setInterval(refresh, MAIL_REFRESH_INTERVAL_MS);
	});
	onUnmounted(() => {
		document.removeEventListener("visibilitychange", refresh);
		window.removeEventListener("online", refresh);
		clearInterval(refreshTimer);
	});
}
