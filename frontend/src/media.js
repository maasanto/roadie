import { onUnmounted, ref } from "vue";

const standalone = window.matchMedia("(display-mode: standalone)");
let isStandalone = standalone.matches;
// Full screen hides whether the window is the installed app or a browser's, so what it was before still counts.
standalone.addEventListener("change", ({ matches }) => {
	if (!window.matchMedia("(display-mode: fullscreen)").matches) isStandalone = matches;
});

export const isInstalledApp = () => isStandalone;

export function useIsPhone() {
	const phone = window.matchMedia("(max-width: 639px)");
	const isPhone = ref(phone.matches);
	const onPhoneChange = (event) => (isPhone.value = event.matches);
	phone.addEventListener("change", onPhoneChange);
	onUnmounted(() => phone.removeEventListener("change", onPhoneChange));
	return isPhone;
}
