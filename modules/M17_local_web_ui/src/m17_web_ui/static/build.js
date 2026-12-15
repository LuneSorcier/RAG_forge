import { element, getJson, openEvents, postJson } from "/api.js";
import {
  hideHandoff,
  resetProgress,
  showHandoff,
  showPacks,
  showResult,
  showReview,
  showSourceFinished,
  showSourceStarted,
  showStage,
  showStaging,
  unticked,
} from "/build_views.js";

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
    parts.push(`${summary.sources_deferred_human} sources need a human sign-in. Resume in Review-Plan Mode to retry.`);
  }
  return parts.join(" ");
}

function follow(state, job) {
  state.jobId = job.job_id;
  resetProgress();
  setRunning(state, true);
  const track = (handler) => (event) => {
    showStaging(event);
    handler(event);
  };
  const finish = (event) => {
    hideHandoff();
    showResult(describe(event.summary));
    setRunning(state, false);
    showPacks((slug) => resumePack(state, slug));
  };
  openEvents(job.events_url, {
    stage_changed: track(showStage),
    source_started: track(showSourceStarted),
    source_finished: track(showSourceFinished),
    review_ready: track((event) => showReview(event, () => confirmPlan(state))),
    handoff_requested: track((event) => showHandoff(event.notice)),
    handoff_deferred: track((event) => showResult(`Sign-in deferred: ${event.title}`)),
    warning_raised: track((event) => showResult(event.message)),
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

function chosenLanguages() {
  const boxes = byId("build-languages").querySelectorAll("input:checked");
  return Array.from(boxes).map((box) => box.value);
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
  const holder = byId("build-languages");
  holder.replaceChildren();
  for (const code of defaults.search_languages) {
    const label = element("label", ` ${code}`, "inline");
    const box = element("input");
    box.type = "checkbox";
    box.value = code;
    box.checked = true;
    label.prepend(box);
    holder.append(label);
  }
}

export function startBuildPage() {
  const state = { jobId: null, running: false, defaultsLoaded: false };
  byId("build-form").addEventListener("submit", (submitEvent) => submitBuild(state, submitEvent));
  byId("build-cancel").addEventListener("click", () => {
    postJson(`/api/builds/${encodeURIComponent(state.jobId)}/cancel`);
  });
  document.addEventListener("pageshown", (shown) => {
    if (shown.detail === "build" && !state.running) {
      if (!state.defaultsLoaded) {
        loadDefaults(state);
      }
      showPacks((slug) => resumePack(state, slug));
    }
  });
}
