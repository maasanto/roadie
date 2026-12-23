<script setup>
import { computed, reactive, ref, watch } from "vue";
import { useRouter } from "vue-router";
import {
	Button,
	call,
	ErrorMessage,
	FormControl,
	Rating,
	Skeleton,
	TabButtons,
	toast,
	useCall,
} from "frappe-ui";
import ActivityTimeline from "./ActivityTimeline.vue";
import FormCustomiser from "./FormCustomiser.vue";
import { RATING_STARS, splitList, toStars } from "../directory";
import { useRecordDrafts } from "../draft";
import { useMeta } from "../meta";
import { fieldsFromMeta, isStalePick, optionsFor, toStoredValue, valuesFromPick } from "../metaFields";
import { followLinkInInstalledApp } from "../openRecord";
import { resultRoute } from "../search";

const props = defineProps({
	doctype: { type: String, required: true },
	name: { type: String, default: null },
	controls: { type: Object, default: () => ({}) },
	// Given the values about to be saved; returning false leaves the form as it is.
	confirmSave: { type: Function, default: null },
});
const emit = defineEmits(["saved"]);

const entryName = ref(null);
const form = reactive({});
const meta = computed(() => useMeta(props.doctype));
const fields = computed(() => fieldsFromMeta(meta.value.data?.fields ?? [], props.controls));
const visibleFields = computed(() => fields.value.filter((field) => !field.hidden));
const isCustomising = ref(false);
const tab = ref("details");
const tabs = [
	{ label: __("Details"), value: "details" },
	{ label: __("Activity"), value: "activity" },
];
const documentUrl = computed(() => `/api/v2/document/${props.doctype}/${entryName.value}`);

const loadEntry = useCall({ url: documentUrl, immediate: false });
const createEntry = useCall({
	url: computed(() => `/api/v2/document/${props.doctype}`),
	method: "POST",
	immediate: false,
});
const updateEntry = useCall({ url: documentUrl, method: "PUT", immediate: false });

// Saving only what changed keeps a stale form from reverting what a bandmate or a drag changed since.
// A modified-timestamp check would also refuse the save whenever an email lands on the record.
let loadedForm = {};
let loadedDoc = null;

// A loaded record's own picks fill nothing, so opening a gig leaves its form untouched. What each picker filled is
// kept, so another pick can replace it as long as the member left it alone.
let knownPicks = {};
let pickFills = {};
let formVersion = 0;

// The way back from what toStoredValue writes to the database.
const FORM_VALUE = { multiselect: splitList, rating: toStars };

const toFormValue = (field, value) => FORM_VALUE[field.type]?.(value) ?? value ?? "";

// Two multiselections holding the same genres are unchanged, so they cannot be compared by reference.
const sameValue = (a, b) =>
	Array.isArray(a) && Array.isArray(b)
		? a.length === b.length && a.every((item, index) => item === b[index])
		: a === b;

function fillFields(newFields) {
	for (const field of newFields) {
		const { fieldname, type, default: defaultValue } = field;
		const value = loadedDoc ? loadedDoc[fieldname] ?? "" : defaultValue ?? "";
		// A checkbox emits booleans, so a stored 0 must load as false for an untouched box to read as unchanged.
		form[fieldname] = type === "checkbox" ? Boolean(Number(value)) : toFormValue(field, value);
		loadedForm[fieldname] = form[fieldname];
		if (field.fillsForm) knownPicks[fieldname] = form[fieldname];
	}
}

function fillForm(doc) {
	loadedDoc = doc;
	pickFills = {};
	formVersion += 1;
	fillFields(fields.value);
}

const changedFields = () =>
	Object.fromEntries(
		Object.entries(form).filter(([fieldname, value]) => !sameValue(value, loadedForm[fieldname]))
	);

// Leaving a blank or hidden field out lets the server apply its default, e.g. "Today" or the current user.
const filledFields = () =>
	Object.fromEntries(
		visibleFields.value
			.map(({ fieldname }) => [fieldname, form[fieldname]])
			.filter(([, value]) => value !== "")
	);

// The form holds what the control shows; the database takes the value it stores.
const storedFields = (values) => {
	const byName = Object.fromEntries(fields.value.map((field) => [field.fieldname, field]));
	return Object.fromEntries(
		Object.entries(values).map(([fieldname, value]) => [
			fieldname,
			toStoredValue(byName[fieldname], value),
		])
	);
};

// The meta may land after the record: fill only the newcomers, so it never overwrites what the member typed.
watch(fields, (newFields) => fillFields(newFields.filter(({ fieldname }) => !(fieldname in loadedForm))));

// When the member changes or clears what a pick depends on, a pick that no longer matches goes, rather than have
// the server refuse it or put the cleared value back on save. Watched as one string, so only a changed value fires
// it: an edition picked before any festival stays when the field list reloads.
watch(
	() =>
		fields.value
			.filter(({ dependsOn }) => dependsOn)
			.map(({ dependsOn }) => form[dependsOn])
			.join(),
	() => {
		for (const field of fields.value) if (isStalePick(field, form)) form[field.fieldname] = "";
	}
);

async function fillFromPick(field, name) {
	const version = formVersion;
	try {
		const pickedDoc = name ? await call("frappe.client.get", { doctype: field.linkTo, name }) : {};
		// The member may have picked another record, or saved, while this one loaded.
		if (form[field.fieldname] !== name || formVersion !== version) return;
		const values = valuesFromPick(visibleFields.value, form, pickedDoc, pickFills[field.fieldname]);
		pickFills[field.fieldname] = {};
		for (const target of visibleFields.value) {
			if (!(target.fieldname in values)) continue;
			form[target.fieldname] = toFormValue(target, values[target.fieldname]);
			// A festival an edition filled in is the member's pick from then on, so clearing the edition keeps it.
			if (target.type !== "combobox")
				pickFills[field.fieldname][target.fieldname] = form[target.fieldname];
		}
	} catch (error) {
		toast.error(error.messages?.join("\n") || error.message);
	}
}

watch(
	() => fields.value.filter(({ fillsForm }) => fillsForm).map((field) => [field, form[field.fieldname]]),
	(picks) => {
		for (const [field, name] of picks) {
			if (name === knownPicks[field.fieldname]) continue;
			knownPicks[field.fieldname] = name;
			fillFromPick(field, name);
		}
	}
);

watch(
	() => props.name,
	async (name) => {
		entryName.value = name;
		tab.value = "details";
		fillForm(null);
		if (!name) return;
		await loadEntry.execute();
		fillForm(loadEntry.data);
	},
	{ immediate: true }
);

const router = useRouter();

const linkedRecordRoute = (field) =>
	field.linkTo && resultRoute({ doctype: field.linkTo, name: form[field.fieldname] });

// Opened in a new tab, as leaving would lose what the form holds unsaved.
function linkedRecordHref(field) {
	const route = linkedRecordRoute(field);
	return route ? router.resolve(route).href : null;
}

const hasRecordDraft = useRecordDrafts();
const hasUnsavedChanges = () => Object.keys(changedFields()).length > 0 || hasRecordDraft();

const followLinkedRecord = (event, field) =>
	followLinkInInstalledApp(event, router, linkedRecordRoute(field), hasUnsavedChanges());

// The button goes with the value, so focus moves to the picker rather than falling back to the page.
function clearPick(field, event) {
	event.currentTarget.closest("[data-slot=trigger]")?.querySelector("input")?.focus();
	form[field.fieldname] = "";
}

const saveCall = computed(() => (entryName.value ? updateEntry : createEntry));

async function save() {
	const call = saveCall.value;
	const values = entryName.value ? changedFields() : filledFields();
	if (props.confirmSave && !props.confirmSave(values)) return;
	await call.submit(storedFields(values));
	if (call.error) return;
	entryName.value = call.data.name;
	fillForm(call.data);
	toast.success(__("Saved"));
	emit("saved");
}

defineExpose({ form, entryName });
</script>

<template>
	<ErrorMessage v-if="meta.error && !meta.data" :message="meta.error" />
	<div
		v-else-if="loadEntry.loading || !meta.data"
		class="grid grid-cols-2 gap-4"
		aria-busy="true"
		:aria-label="__('Loading')"
	>
		<Skeleton
			v-for="field in visibleFields"
			:key="field.fieldname"
			class="h-14 rounded"
			:class="field.type === 'textarea' ? 'col-span-2' : ''"
		/>
	</div>
	<ErrorMessage v-else-if="loadEntry.error" :message="loadEntry.error" />
	<div v-else class="space-y-6">
		<TabButtons v-if="entryName" v-model="tab" :options="tabs" type="underline" />
		<ActivityTimeline v-if="tab === 'activity'" :doctype="doctype" :name="entryName" />
		<!-- Hidden rather than unmounted, so a half-typed field, comment or email survives a look at the activity. -->
		<div v-show="tab === 'details'" class="space-y-6">
			<FormCustomiser
				v-if="isCustomising"
				:doctype="doctype"
				:fields="fields"
				@done="isCustomising = false"
			/>
			<form v-else class="grid grid-cols-2 gap-4" @submit.prevent="save">
				<template v-for="field in visibleFields" :key="field.fieldname">
					<!-- FormControl has no rating type, so the stars are frappe-ui's own Rating. -->
					<Rating
						v-if="field.type === 'rating'"
						v-model="form[field.fieldname]"
						:label="field.label"
						:max="RATING_STARS"
						:disabled="field.disabled"
					/>
					<FormControl
						v-else
						v-model="form[field.fieldname]"
						:type="field.type"
						:label="field.label"
						:required="field.required"
						:options="optionsFor(field, form)"
						:disabled="field.disabled"
						:class="field.type === 'textarea' ? 'col-span-2' : ''"
					>
						<template v-if="field.type === 'combobox' && form[field.fieldname]" #suffix>
							<a
								v-if="linkedRecordHref(field)"
								:href="linkedRecordHref(field)"
								target="_blank"
								rel="noopener"
								class="lucide-arrow-up-right size-4 shrink-0 text-ink-gray-5 hover:text-ink-gray-8"
								:aria-label="__('Open {0}', [__(field.linkTo)])"
								@click="followLinkedRecord($event, field)"
							/>
							<button
								v-if="!field.disabled"
								type="button"
								class="lucide-x size-4 shrink-0 text-ink-gray-5 hover:text-ink-gray-8"
								:aria-label="__('Clear')"
								@click="clearPick(field, $event)"
							/>
						</template>
					</FormControl>
				</template>
				<ErrorMessage class="col-span-2" :message="saveCall.error" />
				<div class="col-span-2 flex justify-between">
					<slot name="actions">
						<Button
							icon-left="lucide-settings-2"
							variant="ghost"
							:label="__('Customise form')"
							@click="isCustomising = true"
						/>
					</slot>
					<Button
						type="submit"
						variant="solid"
						:loading="saveCall.loading"
						:label="entryName ? __('Save') : __('Create')"
					/>
				</div>
			</form>
			<slot v-if="entryName" :entry-name="entryName" :form="form" />
		</div>
	</div>
</template>
