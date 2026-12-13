import { element, getJson, postJson } from "/api.js";

function byId(name) {
  return document.getElementById(name);
}

export function resetProgress() {
  byId("progress-panel").hidden = false;
  byId("progress-bar").value = 0;
  byId("progress-bar").max = 1;
  byId("progress-label").textContent = "Starting";
  byId("staging-count").textContent = "0";
  byId("source-list").replaceChildren();
  byId("review-panel").hidden = true;
  byId("handoff-panel").hidden = true;
  byId("build-result").textContent = "";
}

export function showStaging(event) {
  byId("staging-count").textContent = String(event.staging_files_active);
}

export function showStage(event) {
  byId("progress-label").textContent = `Stage: ${event.stage}`;
}

export function showSourceStarted(event) {
  byId("progress-bar").max = event.total;
  byId("progress-label").textContent = `Source ${event.number} of ${event.total}: ${event.title}`;
}

export function showSourceFinished(event) {
  const bar = byId("progress-bar");
  bar.value = Math.min(bar.value + 1, bar.max);
  const failed = event.outcome !== "committed";
  const line = `Source ${event.number}: ${event.title} - ${event.outcome}`;
  byId("source-list").append(element("li", line, failed ? "failed" : ""));
}

export function showReview(event, onConfirm) {
  const list = byId("review-list");
  list.replaceChildren();
  for (const item of event.plan.items) {
    const label = element("label", `${item.number}. [${item.role}] ${item.title}`, "inline");
    const box = element("input");
    box.type = "checkbox";
    box.checked = item.included;
    box.dataset.number = String(item.number);
    label.prepend(box);
    const row = element("li");
    row.append(label);
    list.append(row);
  }
  byId("review-confirm").onclick = () => onConfirm();
  byId("review-panel").hidden = false;
}

export function unticked() {
  const boxes = byId("review-list").querySelectorAll("input[type=checkbox]");
  return Array.from(boxes)
    .filter((box) => !box.checked)
    .map((box) => Number(box.dataset.number));
}

export function showHandoff(notice) {
  byId("handoff-title").textContent = notice.title;
  byId("handoff-instruction").textContent = notice.instruction;
  const link = byId("handoff-link");
  link.textContent = notice.page_url;
  link.href = notice.page_url;
  const answer = async (action) => {
    byId("handoff-panel").hidden = true;
    await postJson(`/api/handoffs/${encodeURIComponent(notice.handoff_id)}`, { action });
  };
  byId("handoff-done").onclick = () => answer("done");
  byId("handoff-skip").onclick = () => answer("skip");
  byId("handoff-panel").hidden = false;
}

export function hideHandoff() {
  byId("handoff-panel").hidden = true;
}

export function showResult(text) {
  byId("build-result").textContent = text;
}

export async function showPacks(onResume) {
  const reply = await getJson("/api/packs");
  const list = byId("pack-list");
  list.replaceChildren();
  const packs = reply.ok ? reply.data.packs : [];
  for (const pack of packs) {
    const item = element("li", `${pack.canonical_title} - ${pack.source_count} sources `);
    const button = element("button", "Resume");
    button.type = "button";
    button.onclick = () => onResume(pack.topic_slug);
    item.append(button);
    list.append(item);
  }
}
