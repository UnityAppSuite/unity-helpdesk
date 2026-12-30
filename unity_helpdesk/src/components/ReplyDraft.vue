<template>
  <div v-if="data" class="reply-draft">
    <p class="reply-draft-line" role="status">
      <template v-if="usedHtml && !composerEmpty">
        <strong>{{ picked ? "From an earlier reply." : "Draft." }}</strong>
        <span :class="{ 'reply-draft-old': isOld }">{{ about }}</span>
        Read it before you send it.
        <button type="button" class="link-btn" @click="clear">Clear</button>
      </template>
      <span v-else class="muted">{{ draftStatus(data) }}</span>
      <button
        v-if="data.draft && (!usedHtml || composerEmpty)"
        type="button"
        class="link-btn"
        @click="useDraft"
      >
        Use the draft
      </button>
      <button
        v-if="data.suggestions.length"
        type="button"
        class="link-btn"
        @click="emit('open')"
      >
        See suggestions ({{ data.suggestions.length }})
      </button>
    </p>
  </div>
</template>

<script setup>
import { computed, ref, watch } from "vue";
import { call, stripHtml } from "../api";
import { describeSuggestion, draftStatus } from "../suggestions";

const props = defineProps({
  ticketId: { type: String, required: true },
  html: { type: String, default: "" }, // what is in the reply box now
  composerEmpty: { type: Boolean, default: true },
  refreshKey: { type: [String, Number], default: "" },
});
const emit = defineEmits(["fill", "open", "loaded"]);

const API = "unity_helpdesk_intelligence.api.";
const data = ref(null);
const picked = ref(null); // the suggestion that the agent chose, if any
const usedHtml = ref("");
let request = 0;

const same = (a, b) =>
  stripHtml(a).replace(/\s+/g, "") === stripHtml(b).replace(/\s+/g, "");
const memoryKey = () => `unity:autodraft:${props.ticketId}`;

function remember(html) {
  usedHtml.value = html;
  try {
    if (html) sessionStorage.setItem(memoryKey(), html);
    else sessionStorage.removeItem(memoryKey());
  } catch {
    /* sessionStorage unavailable: only the refresh of old drafts is lost */
  }
}

function remembered() {
  try {
    return sessionStorage.getItem(memoryKey()) || "";
  } catch {
    return "";
  }
}

const source = computed(
  () =>
    picked.value ||
    data.value?.suggestions.find((s) => s.answer === data.value.draft?.answer)
);
const isOld = computed(() => source.value?.layer === "Archive");
const about = computed(() =>
  source.value ? describeSuggestion(source.value) : ""
);

function fill(html) {
  remember(html);
  emit("fill", html);
}

// Text that the agent wrote is never replaced without a question.
function mayReplace() {
  return (
    props.composerEmpty ||
    same(props.html, usedHtml.value) ||
    window.confirm("Replace the text that is in the reply box?")
  );
}

function useDraft() {
  if (!mayReplace()) return;
  picked.value = null;
  fill(data.value.draft.html);
}

function use(item) {
  if (!mayReplace()) return false;
  const { draft } = data.value || {};
  const isDraft = item.answer === draft?.answer;
  picked.value = isDraft ? null : item;
  fill(isDraft ? draft.html : item.html);
  // Tells the system which suggestion was chosen. The reply works without it.
  if (data.value?.suggestions.some((s) => s.answer === item.answer)) {
    call(`${API}select_answer`, {
      ticket: props.ticketId,
      answer: item.answer,
    }).catch(() => {});
  }
  return true;
}

function clear() {
  if (!mayReplace()) return;
  picked.value = null;
  fill("");
}

async function load() {
  request += 1;
  const current = request;
  data.value = null;
  picked.value = null;
  emit("loaded", undefined);
  usedHtml.value = remembered();
  let result;
  try {
    result = await call(`${API}get_draft`, { ticket: props.ticketId });
  } catch {
    result = null; // the reply box works without a draft
  }
  if (current !== request) return;
  emit("loaded", result?.enabled ? result : null);
  if (!result?.enabled) return;
  data.value = result;
  const untouched =
    props.composerEmpty || (usedHtml.value && same(props.html, usedHtml.value));
  if (!untouched) return;
  if (result.draft) fill(result.draft.html);
  else if (!props.composerEmpty) fill(""); // the old draft no longer applies
}

watch(() => [props.ticketId, props.refreshKey], load, { immediate: true });
defineExpose({ use });
</script>

<style scoped>
.reply-draft {
  border-left: 3px solid var(--accent);
  padding: 4px 12px;
}
.reply-draft-line {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  margin: 0;
}
.reply-draft-old {
  color: var(--danger);
}
</style>
