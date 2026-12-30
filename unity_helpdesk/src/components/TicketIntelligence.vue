<template>
  <div class="ticket-intelligence">
    <p v-if="info === undefined" class="muted">Loading…</p>
    <p v-else-if="info === null" class="muted">
      Suggestions are not available now.
    </p>
    <template v-else>
      <form class="ti-row" @submit.prevent="find">
        <input
          v-model="question"
          type="text"
          aria-label="Search earlier replies"
          placeholder="Search earlier replies in your own words"
        />
        <button class="btn" :disabled="busy || !question.trim()">Search</button>
        <button
          v-if="found"
          type="button"
          class="btn secondary"
          @click="closeSearch"
        >
          Back to this ticket
        </button>
      </form>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="notice" role="status">{{ notice }}</p>
      <p v-if="!found && !info.draft" class="muted">{{ draftStatus(info) }}</p>
      <p v-else-if="found && !found.length" class="muted">
        No earlier reply is similar.
      </p>
      <article v-for="item in items" :key="item.answer">
        <div class="muted">
          <strong v-if="isDraft(item)">Draft. </strong
          >{{ describeSuggestion(item) }}
        </div>
        <!-- eslint-disable-next-line vue/no-v-html -->
        <div
          class="ti-text"
          v-html="sanitize(isDraft(item) ? info.draft.html : item.html)"
        />
        <div v-if="item.matched_question" class="muted">
          Earlier question: {{ item.matched_question }}
        </div>
        <div v-if="item.broken_links?.length" class="ti-broken">
          The page in this reply was not found.
        </div>
        <template v-if="fixing === item.answer">
          <label>
            Correct answer. Leave it empty if there is none.
            <textarea v-model="correction" rows="4"></textarea>
          </label>
          <div class="ti-row">
            <button
              type="button"
              class="btn small"
              :disabled="busy || correction.trim() === item.text.trim()"
              @click="sendCorrection(item)"
            >
              Send correction
            </button>
            <button
              type="button"
              class="btn secondary small"
              @click="fixing = ''"
            >
              Cancel
            </button>
          </div>
        </template>
        <div v-else class="ti-row">
          <button type="button" class="btn small" @click="emit('use', item)">
            Use this
          </button>
          <button
            type="button"
            class="btn secondary small"
            @click="startCorrection(item)"
          >
            Wrong or old
          </button>
        </div>
      </article>
    </template>
  </div>
</template>

<script setup>
import { computed, ref, watch } from "vue";
import { AuthRedirectError, call, sanitize } from "../api";
import { describeSuggestion, draftStatus } from "../suggestions";

const props = defineProps({
  ticketId: { type: String, required: true },
  // The answer of get_draft. undefined: loading. null: not available.
  info: { type: Object, default: undefined },
});
const emit = defineEmits(["use", "changed"]);

const API = "unity_helpdesk_intelligence.api.";
const question = ref("");
const found = ref(null); // results of a search, or null for this ticket
const fixing = ref("");
const correction = ref("");
const busy = ref(false);
const error = ref("");
const notice = ref("");

const items = computed(() => found.value || props.info?.suggestions || []);
// The draft also has the greeting and the changes that staff usually make.
const isDraft = (item) => item.answer === props.info?.draft?.answer;

async function run(fn) {
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    await fn();
  } catch (err) {
    if (!(err instanceof AuthRedirectError)) error.value = err.message;
  } finally {
    busy.value = false;
  }
}

async function search() {
  const ticket = props.ticketId;
  const res = await call(`${API}get_suggestions`, { query: question.value });
  if (ticket === props.ticketId) found.value = res.suggestions;
}

function find() {
  fixing.value = "";
  return run(search);
}

function closeSearch() {
  found.value = null;
  question.value = "";
  fixing.value = "";
  error.value = "";
}

function startCorrection(item) {
  fixing.value = item.answer;
  correction.value = item.text;
}

function sendCorrection(item) {
  return run(async () => {
    const res = await call(`${API}propose_correction`, {
      answer: item.answer,
      new_answer: correction.value.trim() || null,
    });
    fixing.value = "";
    if (res.status === "Approved") {
      emit("changed");
      if (found.value) await search();
      notice.value = "The correction is in use now.";
    } else {
      notice.value = "The correction was sent to a reviewer.";
    }
  });
}

watch(
  () => props.ticketId,
  () => {
    closeSearch();
    notice.value = "";
  }
);
</script>

<style scoped>
.ticket-intelligence article .ti-row {
  margin-top: 8px;
}
.ti-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.ti-row input {
  flex: 1 1 220px;
  width: auto;
}
.ticket-intelligence form {
  margin-bottom: 14px;
}
.ticket-intelligence article {
  border-top: 1px solid var(--border);
  padding: 12px 0;
}
.ticket-intelligence textarea {
  width: 100%;
  margin: 6px 0 8px;
}
.ti-text {
  margin: 4px 0 8px;
  overflow-wrap: anywhere;
}
.ti-broken {
  color: var(--danger);
}
</style>
