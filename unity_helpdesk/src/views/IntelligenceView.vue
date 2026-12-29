<template>
  <section class="page intelligence">
    <div v-if="canReview" class="intelligence-tabs" role="tablist">
      <button
        v-for="item in tabs"
        :key="item.value"
        type="button"
        role="tab"
        class="filter-chip"
        :class="{ active: tab === item.value }"
        :aria-selected="tab === item.value"
        @click="tab = item.value"
      >
        {{ item.label }}
      </button>
    </div>
    <p v-if="error" class="error" role="alert">{{ error }}</p>

    <section v-if="tab === 'find'" class="detail-section">
      <h3>Find an answer</h3>
      <div class="detail-body stack">
        <form class="intelligence-search" @submit.prevent="find">
          <input
            v-model="question"
            type="text"
            aria-label="Question"
            placeholder="Type the question of the parent"
          />
          <button class="btn" :disabled="busy || !question.trim()">Find</button>
        </form>
        <p v-if="found && !found.length" class="muted">
          No earlier reply is similar.
        </p>
        <article v-for="item in found || []" :key="item.answer">
          <div class="muted">{{ describe(item) }}</div>
          <!-- eslint-disable-next-line vue/no-v-html -->
          <div class="intelligence-text" v-html="sanitize(item.html)" />
          <div v-if="item.matched_question" class="muted">
            Earlier question: {{ item.matched_question }}
          </div>
          <template v-if="fixing === item.answer">
            <label>
              Correct answer. Leave it empty if there is none.
              <textarea v-model="correction" rows="4"></textarea>
            </label>
            <div class="intelligence-actions">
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
          <button
            v-else
            type="button"
            class="btn secondary small"
            @click="startCorrection(item)"
          >
            Wrong or old
          </button>
        </article>
        <p v-if="notice" role="status">{{ notice }}</p>
      </div>
    </section>

    <template v-if="tab === 'review'">
      <div v-if="insights" class="metrics">
        <div v-for="m in metrics" :key="m.label" class="metric">
          <b>{{ m.value }}</b>
          <span>{{ m.label }}</span>
        </div>
      </div>
      <section class="detail-section">
        <h3>Corrections</h3>
        <div class="detail-body stack">
          <p v-if="!queue.corrections.length" class="muted">
            No corrections to review.
          </p>
          <article v-for="c in queue.corrections" :key="c.name">
            <div class="muted">
              {{ c.reason || "Reported by an agent" }}
              <template v-if="c.requested_by">({{ c.requested_by }})</template>
            </div>
            <div class="intelligence-compare">
              <div>
                <strong>Now</strong>
                <div class="intelligence-text plain">{{ c.current_text }}</div>
              </div>
              <div>
                <strong>New</strong>
                <div class="intelligence-text plain">
                  {{ c.new_answer || "Remove this answer" }}
                </div>
              </div>
            </div>
            <div class="intelligence-actions">
              <button
                type="button"
                class="btn small"
                :disabled="busy"
                @click="reviewCorrection(c, 1)"
              >
                Approve
              </button>
              <button
                type="button"
                class="btn secondary small"
                :disabled="busy"
                @click="reviewCorrection(c, 0)"
              >
                Reject
              </button>
            </div>
          </article>
        </div>
      </section>
      <section class="detail-section">
        <h3>New answers to check</h3>
        <div class="detail-body stack">
          <p v-if="!queue.answers.length" class="muted">No answers to check.</p>
          <article v-for="a in queue.answers" :key="a.name">
            <div class="muted">
              {{ a.pending_reason || "New answer" }}. Sent
              {{ times(a.times_used) }}.
            </div>
            <textarea
              v-model="a.answer"
              rows="4"
              aria-label="Answer"
            ></textarea>
            <div class="intelligence-actions">
              <button
                type="button"
                class="btn small"
                :disabled="busy || !a.answer.trim()"
                @click="reviewAnswer(a, 'approve', a.answer)"
              >
                Approve
              </button>
              <button
                type="button"
                class="btn secondary small"
                :disabled="busy"
                @click="reviewAnswer(a, 'retire')"
              >
                Do not use
              </button>
            </div>
          </article>
        </div>
      </section>
    </template>

    <section v-if="tab === 'answers'" class="detail-section">
      <h3>All answers</h3>
      <div class="detail-body stack">
        <form class="intelligence-search" @submit.prevent="loadAnswers(false)">
          <input
            v-model="search"
            type="text"
            aria-label="Search in answers"
            placeholder="Words or link in the answer"
          />
          <select
            v-model="status"
            aria-label="Status"
            @change="loadAnswers(false)"
          >
            <option value="">All</option>
            <option>Active</option>
            <option>Approved</option>
            <option>Pending</option>
            <option>Retired</option>
          </select>
          <button class="btn" :disabled="busy">Search</button>
        </form>
        <p v-if="!answers.length && !busy" class="muted">No answers found.</p>
        <article v-for="a in answers" :key="a.name">
          <div class="muted">
            <strong>{{ a.status }}</strong
            >. Sent {{ times(a.times_used) }}, last
            {{ formatDate(a.last_used_on) }}. Accepted {{ a.accepted }}, edited
            {{ a.edited }}, ignored {{ a.ignored }}.
          </div>
          <!-- eslint-disable-next-line vue/no-v-html -->
          <div class="intelligence-text" v-html="sanitize(a.html)" />
          <div v-if="a.broken_links" class="error">
            A page in this answer was not found.
          </div>
          <div class="intelligence-actions">
            <button
              v-if="a.status === 'Active'"
              type="button"
              class="btn secondary small"
              :disabled="busy"
              @click="reviewAnswer(a, 'approve')"
            >
              Approve
            </button>
            <button
              v-if="a.status === 'Retired'"
              type="button"
              class="btn secondary small"
              :disabled="busy"
              @click="reviewAnswer(a, 'restore')"
            >
              Use again
            </button>
            <button
              v-else
              type="button"
              class="btn secondary small"
              :disabled="busy"
              @click="reviewAnswer(a, 'retire')"
            >
              Do not use
            </button>
          </div>
        </article>
        <button
          v-if="more"
          type="button"
          class="btn secondary"
          :disabled="busy"
          @click="loadAnswers(true)"
        >
          Show more
        </button>
      </div>
    </section>

    <template v-if="tab === 'setup'">
      <section class="detail-section">
        <h3>1. Learn from old tickets</h3>
        <div class="detail-body stack">
          <p>
            Reads all earlier replies to guardians and students. It is safe to
            do this again.
          </p>
          <button
            type="button"
            class="btn"
            :disabled="busy || running(jobs.history)"
            @click="startJob('learn_from_history')"
          >
            {{ running(jobs.history) ? "Learning…" : "Learn from old tickets" }}
          </button>
          <p v-if="jobs.history" role="status">{{ jobLine(jobs.history) }}</p>
          <table v-if="jobs.history?.result" class="intelligence-table">
            <tr v-for="(n, reason) in jobs.history.result" :key="reason">
              <td>{{ reason }}</td>
              <td>{{ n }}</td>
            </tr>
          </table>
        </div>
      </section>
      <section class="detail-section">
        <h3>2. Measure the accuracy</h3>
        <div class="detail-body stack">
          <p>
            Takes the latest 300 questions, uses only what was known before each
            one, and compares the suggestions with the reply that staff sent.
          </p>
          <button
            type="button"
            class="btn"
            :disabled="busy || running(jobs.evaluation)"
            @click="startJob('measure_accuracy')"
          >
            {{ running(jobs.evaluation) ? "Measuring…" : "Measure" }}
          </button>
          <p v-if="jobs.evaluation" role="status">
            {{ jobLine(jobs.evaluation) }}
            <template v-if="jobs.evaluation.result">
              {{ jobs.evaluation.result.tested }} questions were tested.
            </template>
          </p>
          <table
            v-if="jobs.evaluation?.result?.tested"
            class="intelligence-table"
          >
            <tr>
              <th></th>
              <th>Latest first</th>
              <th>Without age</th>
            </tr>
            <tr v-for="[key, label] in MEASURES" :key="key">
              <td>{{ label }}</td>
              <td>{{ percent(jobs.evaluation.result.latest_first[key]) }}</td>
              <td>{{ percent(jobs.evaluation.result.without_age[key]) }}</td>
            </tr>
          </table>
        </div>
      </section>
      <p v-if="canManageSettings">
        <a class="link-btn" href="/app/hi-settings" target="_top"
          >Open the settings in Desk</a
        >
      </p>
    </template>
  </section>
</template>

<script setup>
import { computed, inject, onBeforeUnmount, reactive, ref, watch } from "vue";
import { AuthRedirectError, call, formatDate, sanitize } from "../api";

const emit = defineEmits(["title"]);
emit("title", "Intelligence", "Answers learned from earlier replies");

const API = "unity_helpdesk_intelligence.api.";
const MEASURES = [
  ["first_correct", "First suggestion is correct"],
  ["in_first_five", "Correct answer is in the first five"],
  ["no_suggestion", "No suggestion"],
];
const session = inject("unitySession", null);
const canReview = computed(() => !!session?.capabilities?.can_view_all_tickets);
const canManageSettings = computed(
  () => !!session?.capabilities?.can_manage_unity_settings
);

const tab = ref("find");
const busy = ref(false);
const error = ref("");
const notice = ref("");
const queue = reactive({ corrections: [], answers: [] });
const insights = ref(null);
const toReview = computed(
  () => queue.corrections.length + queue.answers.length
);
const tabs = computed(() => [
  { value: "find", label: "Find an answer" },
  {
    value: "review",
    label: toReview.value ? `Review (${toReview.value})` : "Review",
  },
  { value: "answers", label: "All answers" },
  { value: "setup", label: "Set up" },
]);

// Runs one request at a time and shows its error on the page.
async function run(fn) {
  busy.value = true;
  error.value = "";
  try {
    return await fn();
  } catch (err) {
    if (!(err instanceof AuthRedirectError)) error.value = err.message;
    return undefined;
  } finally {
    busy.value = false;
  }
}

const times = (n) => (n === 1 ? "1 time" : `${n || 0} times`);
const percent = (n) => `${Math.round((n || 0) * 100)}%`;
function describe(item) {
  const layer = item.layer === "Archive" ? "Old answer" : item.layer;
  return `${layer}, ${item.match} match, sent ${times(
    item.times_used
  )}, last ${formatDate(item.last_used_on)}.`;
}

// ---- Find -------------------------------------------------------------------
const question = ref("");
const found = ref(null);
const fixing = ref("");
const correction = ref("");

function find() {
  notice.value = "";
  fixing.value = "";
  return run(async () => {
    const res = await call(`${API}get_suggestions`, { query: question.value });
    found.value = res.suggestions;
    if (!res.enabled) notice.value = "Suggestions are turned off in settings.";
  });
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
    await find();
    notice.value =
      res.status === "Approved"
        ? "The correction is in use now."
        : "The correction was sent to a reviewer.";
    if (canReview.value) await loadReview();
  });
}

// ---- Review -----------------------------------------------------------------
const metrics = computed(() => {
  const { drafts, questions, used_share: used } = insights.value;
  return [
    { label: "Questions learned", value: questions },
    {
      label: "Replies that used a suggestion",
      value: used === null ? "-" : percent(used),
    },
    { label: "Tickets answered with a draft", value: drafts.answered },
    { label: "Drafts sent unchanged", value: drafts.sent_unchanged },
    { label: "Drafts edited", value: drafts.edited },
  ];
});

async function loadReview() {
  const [q, numbers] = await Promise.all([
    call(`${API}get_review_queue`),
    call(`${API}get_insights`),
  ]);
  queue.corrections = q.corrections;
  queue.answers = q.answers;
  insights.value = numbers;
}

function reviewCorrection(item, approve) {
  return run(async () => {
    await call(`${API}review_correction`, { name: item.name, approve });
    await loadReview();
  });
}

function reviewAnswer(item, action, text) {
  return run(async () => {
    await call(`${API}review_answer`, { name: item.name, action, text });
    await loadReview();
    if (tab.value === "answers") await fetchAnswers(0);
  });
}

// ---- All answers --------------------------------------------------------------
const search = ref("");
const status = ref("");
const answers = ref([]);
const more = ref(false);

async function fetchAnswers(start) {
  const res = await call(`${API}list_answers`, {
    search: search.value,
    status: status.value,
    start,
  });
  answers.value = start ? [...answers.value, ...res.answers] : res.answers;
  more.value = res.more;
}
const loadAnswers = (next) =>
  run(() => fetchAnswers(next ? answers.value.length : 0));

// ---- Set up --------------------------------------------------------------------
const jobs = reactive({ history: null, evaluation: null });
const running = (job) => job?.state === "Running";
let timer = null;

function jobLine(job) {
  if (job.state === "Running") return "The job runs in the background.";
  if (job.state === "Failed") return "The job failed. See Error Log in Desk.";
  return `Finished on ${formatDate(job.at)}.`;
}

async function loadJobs() {
  window.clearTimeout(timer);
  Object.assign(jobs, await call(`${API}get_jobs`));
  if (tab.value === "setup" && Object.values(jobs).some(running)) {
    timer = window.setTimeout(() => run(loadJobs), 5000);
  }
}

const startJob = (method) =>
  run(async () => {
    await call(API + method);
    await loadJobs();
  });

onBeforeUnmount(() => {
  tab.value = "";
  window.clearTimeout(timer);
});

watch(
  [tab, canReview],
  () => {
    if (!canReview.value || !tab.value) return;
    run(async () => {
      if (tab.value === "answers") await fetchAnswers(0);
      else if (tab.value === "setup") await loadJobs();
      else await loadReview();
    });
  },
  { immediate: true }
);
</script>

<style scoped>
.intelligence-tabs,
.intelligence-actions,
.intelligence-search {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.intelligence-tabs {
  margin-bottom: 18px;
}
.intelligence-search input {
  flex: 1 1 220px;
}
.intelligence-search select {
  width: auto;
}
.intelligence .detail-section {
  margin-bottom: 18px;
}
.intelligence article {
  border-top: 1px solid var(--border);
  padding: 12px 0;
}
.intelligence .error {
  padding: 4px 0;
  color: var(--danger);
}
.intelligence article:first-of-type {
  border-top: 0;
  padding-top: 0;
}
.intelligence .stack > .btn {
  justify-self: start;
  align-self: flex-start;
}
.intelligence textarea {
  width: 100%;
  margin: 6px 0 8px;
}
.intelligence-text {
  margin: 4px 0 8px;
  overflow-wrap: anywhere;
}
.intelligence-text.plain {
  white-space: pre-wrap;
}
.intelligence-compare {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 16px;
  margin: 8px 0;
}
.intelligence-table {
  max-width: 640px;
  min-width: 0;
}
.intelligence-table td,
.intelligence-table th {
  border-bottom: 1px solid var(--border);
  padding: 6px 12px 6px 0;
  text-align: left;
  white-space: normal;
  overflow-wrap: anywhere;
}
</style>
