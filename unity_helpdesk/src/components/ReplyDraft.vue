<template>
  <div v-if="data" class="reply-draft">
    <p class="reply-draft-line" role="status">
      <template v-if="usedHtml && !composerEmpty">
        <strong>{{ picked ? "From an earlier reply." : "Draft." }}</strong>
        <span :class="{ 'reply-draft-old': isOld }">{{ about }}</span>
        Read it before you send it.
        <button type="button" class="link-btn" @click="clear">Clear</button>
      </template>
      <span v-else class="muted">{{
        data.draft
          ? "A draft is available."
          : data.no_draft_because !== "No good match"
          ? `${data.no_draft_because}.`
          : data.suggestions.length
          ? "No draft: no earlier reply is close enough."
          : "No earlier reply is similar. The system learns the reply that you send."
      }}</span>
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
        :aria-expanded="open"
        @click="open = !open"
      >
        {{ open ? "Hide" : "Show" }} suggestions ({{ data.suggestions.length }})
      </button>
    </p>
    <ul v-if="open" class="reply-draft-list">
      <li v-for="item in data.suggestions" :key="item.answer">
        <div class="muted">{{ describe(item) }}</div>
        <!-- eslint-disable-next-line vue/no-v-html -->
        <div class="reply-draft-text" v-html="sanitize(item.html)" />
        <div v-if="item.broken_links?.length" class="error">
          The page in this reply was not found.
        </div>
        <button type="button" class="btn secondary small" @click="use(item)">
          Use this
        </button>
      </li>
    </ul>
  </div>
</template>

<script setup>
import { computed, ref, watch } from "vue";
import { call, formatDate, sanitize, stripHtml } from "../api";

const props = defineProps({
  ticketId: { type: String, required: true },
  html: { type: String, default: "" }, // what is in the reply box now
  composerEmpty: { type: Boolean, default: true },
  refreshKey: { type: [String, Number], default: "" },
});
const emit = defineEmits(["fill"]);

const API = "unity_helpdesk_intelligence.api.";
const LAYER = { Archive: "Old answer" };
const data = ref(null);
const open = ref(false);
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
const about = computed(() => (source.value ? describe(source.value) : ""));

function describe(item) {
  const last = item.last_used_on
    ? `last used ${formatDate(item.last_used_on)}`
    : "date not known";
  return `${LAYER[item.layer] || item.layer}, ${item.match} match, ${last}.`;
}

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
  if (!mayReplace()) return;
  picked.value = item;
  open.value = false;
  fill(item.html);
  // Tells the system which reply was chosen. The reply works without it.
  call(`${API}select_answer`, {
    ticket: props.ticketId,
    answer: item.answer,
  }).catch(() => {});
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
  open.value = false;
  picked.value = null;
  usedHtml.value = remembered();
  let result;
  try {
    result = await call(`${API}get_draft`, { ticket: props.ticketId });
  } catch {
    return; // the reply box works without a draft
  }
  if (current !== request || !result?.enabled) return;
  data.value = result;
  const untouched =
    props.composerEmpty || (usedHtml.value && same(props.html, usedHtml.value));
  if (!untouched) return;
  if (result.draft) fill(result.draft.html);
  else if (!props.composerEmpty) fill(""); // the old draft no longer applies
}

watch(() => [props.ticketId, props.refreshKey], load, { immediate: true });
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
.reply-draft-list {
  list-style: none;
  margin: 10px 0 0;
  padding: 0;
  max-height: 320px;
  overflow: auto;
}
.reply-draft-list li {
  border-top: 1px solid var(--border);
  padding: 10px 0;
}
.reply-draft-text {
  margin: 4px 0 8px;
  overflow-wrap: anywhere;
}
</style>
