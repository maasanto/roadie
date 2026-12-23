<script setup>
import { ref } from "vue";
import { LoadingIndicator } from "frappe-ui";
import EmailComposer from "./EmailComposer.vue";
import { refreshSignature } from "../mailbox";

// The composer mounts only once the signature is in: swapped into an open editor, it would move the caret, enter the
// undo history and count as an edit.
defineOptions({ inheritAttrs: false });

const composer = ref(null);
const isSignatureReady = ref(false);
refreshSignature().then(() => (isSignatureReady.value = true));

defineExpose({ isEdited: () => Boolean(composer.value?.isEdited()) });
</script>

<template>
	<EmailComposer v-if="isSignatureReady" ref="composer" v-bind="$attrs" />
	<LoadingIndicator v-else class="mt-3 size-4 text-ink-gray-5" role="status" :aria-label="__('Loading')" />
</template>
