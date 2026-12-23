import { element, getJson, openEvents, postFile, postJson } from "/api.js";
import {
  hideHandoff,
  resetProgress,
  showBuildHealth,
  showHandoff,
  showPacks,
  showReadingList,
  showReadingListProblem,
  showResult,
  showReview,
  showSourceFinished,
  showSourceStarted,
  showStage,
  showStaging,
  showWarning,
  unticked,
} from "/build_views.js";

const LANGUAGE_WARNING_THRESHOLD = 10;
const FALLBACK_LANGUAGE_COUNT = 6;
const LANGUAGE_PRESETS = {
  core6: ["en", "pt", "es", "fr", "de", "nl"],
  western: ["en", "de", "fr", "es", "pt", "it", "nl", "pl"],
  global12: ["en", "zh", "ru", "de", "fr", "es", "pt", "hi", "ar", "ja", "ko", "nl"],
};

function byId(name) {
  return document.getElementById(name);
}

function setRunning(state, running) {
  state.running = running;
  byId("build-start").disabled = running;
  byId("build-cancel").hidden = !running;
}

function describe(summary) {
  const parts = [
    `Finished: ${summary.status}. Saved ${summary.sources_committed} of ${summary.sources_planned} sources.`,
  ];
  if (summary.failure_message) {
    parts.push(summary.failure_message);
  }
  if (summary.sources_deferred_human > 0) {
    parts.push(
      `${summary.sources_deferred_human} sources need a human sign-in. Resume in Review-Plan Mode to retry.`
    );
  }
  return parts.join(" ");
}

function follow(state, job) {
  state.jobId = job.job_id;
  state.readingSlug = null;
  resetProgress();
  setRunning(state, true);
  const track = (handler) => (event) => {
    showStaging(event);
    handler(event);
  };
  const finish = (event) => {
    hideHandoff();
    showBuildHealth(event.summary);
    showResult(describe(event.summary));
    setRunning(state, false);
    refreshPacks(state);
    if (event.summary.topic_slug) {
      openReadingList(state, event.summary.topic_slug, { ignoreMissing: true });
    }
  };
  openEvents(job.events_url, {
    stage_changed: track(showStage),
    source_started: track(showSourceStarted),
    source_finished: track(showSourceFinished),
    review_ready: track((event) => showReview(event, () => confirmPlan(state))),
    handoff_requested: track((event) => showHandoff(event.notice)),
    handoff_deferred: track((event) => showResult(`Sign-in deferred: ${event.title}`)),
    warning_raised: track((event) => showWarning(event.message)),
    run_finished: track(finish),
    error: () => {
      hideHandoff();
      setRunning(state, false);
      showResult("Lost the connection to the build. You can start it again.");
    },
  });
}

function errorText(detail) {
  if (typeof detail === "string") {
    return detail;
  }
  if (Array.isArray(detail) && detail.length > 0 && typeof detail[0].message === "string") {
    return detail[0].message;
  }
  return "The request failed";
}

function contactEmail() {
  const value = byId("build-contact-email").value.trim();
  return value ? value : null;
}

async function launch(state, path, body) {
  const reply = await postJson(path, body);
  if (!reply.ok) {
    showResult(errorText(reply.data.detail));
    return;
  }
  follow(state, reply.data);
}

function confirmPlan(state) {
  byId("review-panel").hidden = true;
  launch(state, `/api/builds/${encodeURIComponent(state.jobId)}/confirm`, {
    excluded_numbers: unticked(),
  });
}

function resumePack(state, topicSlug) {
  launch(state, `/api/builds/${encodeURIComponent(topicSlug)}/resume`, {
    execution_mode: byId("build-review").checked ? "review_plan" : null,
    contact_email: contactEmail(),
  });
}

function refreshPacks(state) {
  return showPacks(
    (slug) => resumePack(state, slug),
    (slug) => openReadingList(state, slug)
  );
}

async function openReadingList(state, topicSlug, { ignoreMissing = false } = {}) {
  const previousSlug = state.readingSlug;
  state.readingSlug = topicSlug;
  const reply = await getJson(`/api/packs/${encodeURIComponent(topicSlug)}/reading-list`);
  if (state.readingSlug !== topicSlug) {
    return;
  }
  if (ignoreMissing && reply.status === 404) {
    state.readingSlug = previousSlug;
    return;
  }
  if (!reply.ok) {
    showReadingListProblem(errorText(reply.data.detail));
    return;
  }
  showReadingList(reply.data, (entry, file) => attachFile(state, topicSlug, entry, file));
}

async function attachFile(state, topicSlug, entry, file) {
  const query = new URLSearchParams({ filename: file.name, canonical_id: entry.canonical_id });
  const reply = await postFile(
    `/api/packs/${encodeURIComponent(topicSlug)}/import?${query}`,
    file
  );
  if (!reply.ok) {
    return errorText(reply.data.detail);
  }
  refreshPacks(state);
  if (state.readingSlug === topicSlug) {
    await openReadingList(state, topicSlug);
  }
  return "";
}

function languageCheckboxes() {
  return Array.from(byId("build-languages").querySelectorAll('input[type="checkbox"]'));
}

function chosenLanguages() {
  const boxes = byId("build-languages").querySelectorAll("input:checked");
  return Array.from(boxes).map((box) => box.value);
}

function updateLanguageWarning() {
  const warning = byId("language-warning");
  const count = chosenLanguages().length;
  if (count > LANGUAGE_WARNING_THRESHOLD) {
    warning.textContent =
      `${count} languages selected. Selecting more than ${LANGUAGE_WARNING_THRESHOLD} languages slows harvesting and increases translation or off-topic noise.`;
    warning.hidden = false;
    return;
  }
  warning.textContent = "";
  warning.hidden = true;
}

function resolveInitialLanguages(defaults) {
  const available = Array.isArray(defaults.search_languages) ? defaults.search_languages : [];
  const configured = Array.isArray(defaults.default_selected_languages)
    ? defaults.default_selected_languages.filter((code) => available.includes(code))
    : [];
  if (configured.length > 0) {
    return new Set(configured);
  }
  return new Set(available.slice(0, FALLBACK_LANGUAGE_COUNT));
}

function applyLanguagePreset(presetName) {
  const boxes = languageCheckboxes();
  if (presetName === "all") {
    for (const box of boxes) {
      box.checked = true;
    }
    updateLanguageWarning();
    return;
  }
  const target = new Set(LANGUAGE_PRESETS[presetName] || []);
  for (const box of boxes) {
    box.checked = target.has(box.value);
  }
  if (chosenLanguages().length === 0) {
    for (const box of boxes.slice(0, FALLBACK_LANGUAGE_COUNT)) {
      box.checked = true;
    }
  }
  updateLanguageWarning();
}

function submitBuild(state, submitEvent) {
  submitEvent.preventDefault();
  launch(state, "/api/builds", {
    prompt: byId("build-prompt").value,
    depth_profile: byId("build-depth").value,
    execution_mode: byId("build-review").checked ? "review_plan" : "full_auto",
    search_languages: chosenLanguages(),
    demo: byId("build-demo").value,
    contact_email: contactEmail(),
  });
}

async function loadDefaults(state) {
  const reply = await getJson("/api/build-defaults");
  if (!reply.ok) {
    return;
  }
  state.defaultsLoaded = true;
  const defaults = reply.data;
  byId("build-depth").value = defaults.depth_profile;
  byId("build-review").checked = defaults.execution_mode === "review_plan";
  const initial = resolveInitialLanguages(defaults);
  const holder = byId("build-languages");
  holder.replaceChildren();
  for (const code of defaults.search_languages) {
    const label = element("label", ` ${code}`, "inline");
    const box = element("input");
    box.type = "checkbox";
    box.value = code;
    box.checked = initial.has(code);
    box.addEventListener("change", updateLanguageWarning);
    label.prepend(box);
    holder.append(label);
  }
  updateLanguageWarning();
}

export function startBuildPage() {
  const state = { jobId: null, running: false, defaultsLoaded: false, readingSlug: null };
  byId("build-form").addEventListener("submit", (submitEvent) => submitBuild(state, submitEvent));
  byId("build-cancel").addEventListener("click", () => {
    postJson(`/api/builds/${encodeURIComponent(state.jobId)}/cancel`);
  });
  byId("build-languages").addEventListener("change", updateLanguageWarning);
  for (const button of byId("language-presets").querySelectorAll("button[data-lang-preset]")) {
    button.addEventListener("click", () => applyLanguagePreset(button.dataset.langPreset));
  }
  document.addEventListener("pageshown", (shown) => {
    if (shown.detail === "build" && !state.running) {
      if (!state.defaultsLoaded) {
        loadDefaults(state);
      }
      refreshPacks(state);
    }
  });
}
