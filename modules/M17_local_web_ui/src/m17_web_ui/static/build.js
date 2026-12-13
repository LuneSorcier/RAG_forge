import { element, getJson, openEvents, postJson } from "/api.js";
import {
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

const state = { jobId: null, running: false, defaultsLoaded: false };

function byId(name) {
  return document.getElementById(name);
}

function setRunning(running) {
  state.running = running;
  byId("build-start").disabled = running;
  byId("build-cancel").hidden = !running;
}

function describe(summary) {
  return `Finished: ${summary.status}. Saved ${summary.sources_committed} of ${summary.sources_planned} sources.`;
}

function follow(job) {
  state.jobId = job.job_id;
  resetProgress();
  setRunning(true);
  const track = (handler) => (event) => {
    showStaging(event);
    handler(event);
  };
  openEvents(job.events_url, {
    stage_changed: track(showStage),
    source_started: track(showSourceStarted),
    source_finished: track(showSourceFinished),
    review_ready: track((event) => showReview(event, confirmPlan)),
    handoff_requested: track((event) => showHandoff(event.notice)),
    warning_raised: track((event) => showResult(event.message)),
    run_finished: track((event) => showResult(describe(event.summary))),
    job_status: () => {
      setRunning(false);
      showPacks(resumePack);
    },
  });
}

async function launch(path, body) {
  const reply = await postJson(path, body);
  if (!reply.ok) {
    showResult(typeof reply.data.detail === "string" ? reply.data.detail : "The request failed");
    return;
  }
  follow(reply.data);
}

function confirmPlan() {
  byId("review-panel").hidden = true;
  launch(`/api/builds/${encodeURIComponent(state.jobId)}/confirm`, { excluded_numbers: unticked() });
}

function resumePack(topicSlug) {
  launch(`/api/builds/${encodeURIComponent(topicSlug)}/resume`, {});
}

function chosenLanguages() {
  const boxes = byId("build-languages").querySelectorAll("input:checked");
  return Array.from(boxes).map((box) => box.value);
}

function submitBuild(submitEvent) {
  submitEvent.preventDefault();
  launch("/api/builds", {
    prompt: byId("build-prompt").value,
    depth_profile: byId("build-depth").value,
    execution_mode: byId("build-review").checked ? "review_plan" : "full_auto",
    search_languages: chosenLanguages(),
    demo: byId("build-demo").value,
  });
}

async function loadDefaults() {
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
  byId("build-form").addEventListener("submit", submitBuild);
  byId("build-cancel").addEventListener("click", () => {
    postJson(`/api/builds/${encodeURIComponent(state.jobId)}/cancel`);
  });
  document.addEventListener("pageshown", (shown) => {
    if (shown.detail === "build" && !state.running) {
      if (!state.defaultsLoaded) {
        loadDefaults();
      }
      showPacks(resumePack);
    }
  });
}
