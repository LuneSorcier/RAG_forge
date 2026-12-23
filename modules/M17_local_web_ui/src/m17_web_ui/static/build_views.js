import { element, getJson, postJson } from "/api.js";

const DEGRADED_RANKING_MODES = new Set(["embedding_only", "hybrid_partial"]);
const ALERT_PROVIDER_STATUSES = new Set(["error", "timeout", "rate_limited"]);

const READING_STATUSES = {
  full_text_indexed: { label: "Full-text indexed", className: "reading-indexed" },
  cataloged_full_text_needed: {
    label: "Cataloged — Full-text needed",
    className: "reading-needed",
  },
};
const ATTACHABLE_TYPES = ".pdf,.epub,.md,.txt";
const WEB_PROTOCOLS = new Set(["http:", "https:"]);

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
  hideReadingList();
  const banner = byId("build-health-banner");
  banner.hidden = true;
  banner.className = "health-banner";
  byId("health-ranking-mode").replaceChildren();
  byId("health-providers").replaceChildren();
  byId("health-warnings").replaceChildren();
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
  const reason = failed && event.reason_code ? ` (${event.reason_code})` : "";
  const line = `Source ${event.number}: ${event.title} - ${event.outcome}${reason}`;
  byId("source-list").append(element("li", line, failed ? "failed" : ""));
}

export function showWarning(message) {
  if (!message) {
    return;
  }
  const banner = byId("build-health-banner");
  byId("health-warnings").append(element("li", message, "health-warning-item"));
  banner.hidden = false;
  if (!banner.classList.contains("health-degraded")) {
    banner.classList.add("health-warn");
  }
}

export function showBuildHealth(summary) {
  const banner = byId("build-health-banner");
  const rankingNode = byId("health-ranking-mode");
  const providerList = byId("health-providers");
  const warningList = byId("health-warnings");
  rankingNode.replaceChildren();
  providerList.replaceChildren();
  const rankingMode = summary && summary.ranking_mode ? summary.ranking_mode : null;
  const diagnostics =
    summary && Array.isArray(summary.provider_diagnostics) ? summary.provider_diagnostics : [];
  const hasWarnings = warningList.children.length > 0;
  if (!rankingMode && diagnostics.length === 0 && !hasWarnings) {
    banner.hidden = true;
    return;
  }
  const degraded = rankingMode !== null && DEGRADED_RANKING_MODES.has(rankingMode);
  const providerAlert = diagnostics.some((item) => ALERT_PROVIDER_STATUSES.has(item.status));
  banner.className = degraded
    ? "health-banner health-degraded"
    : providerAlert || hasWarnings
      ? "health-banner health-warn"
      : "health-banner health-ok";
  if (rankingMode) {
    rankingNode.className = degraded ? "ranking-degraded" : "ranking-ok";
    rankingNode.append(element("span", `Ranking mode: ${rankingMode}`));
    if (degraded) {
      rankingNode.append(element("span", "DEGRADED", "status-pill status-degraded"));
    }
  }
  for (const diag of diagnostics) {
    const item = element("li", `${diag.provider_name}: ${diag.candidate_count}`, "provider-item");
    if (diag.message) {
      item.title = diag.message;
    }
    if (diag.status && diag.status !== "ok") {
      item.append(element("span", diag.status, `status-pill status-${diag.status}`));
    }
    providerList.append(item);
  }
  banner.hidden = false;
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

export function hideReadingList() {
  byId("reading-list-panel").hidden = true;
  byId("reading-list-summary").textContent = "";
  byId("reading-list-entries").replaceChildren();
}

export function showReadingListProblem(text) {
  byId("reading-list-entries").replaceChildren();
  byId("reading-list-summary").textContent = text;
  byId("reading-list-panel").hidden = false;
}

function webHostname(address) {
  try {
    const parsed = new URL(address);
    return WEB_PROTOCOLS.has(parsed.protocol) ? parsed.hostname : "";
  } catch {
    return "";
  }
}

function lookupList(links) {
  const list = element("ul", undefined, "reading-links");
  for (const address of links.filter(webHostname)) {
    const anchor = element("a", webHostname(address).replace(/^www\./, ""));
    anchor.href = address;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    const row = element("li");
    row.append(anchor);
    list.append(row);
  }
  return list;
}

function attachControl(entry, onAttach) {
  const holder = element("div", undefined, "reading-attach");
  const label = element("label", `File for ${entry.title}`);
  const picker = element("input");
  picker.type = "file";
  picker.accept = ATTACHABLE_TYPES;
  label.append(picker);
  const button = element("button", "Attach Local PDF/EPUB");
  button.type = "button";
  const status = element("p", "", "reading-attach-status");
  button.onclick = async () => {
    const chosen = picker.files && picker.files[0];
    if (!chosen) {
      status.textContent = "Choose a file first";
      return;
    }
    button.disabled = true;
    status.textContent = "Reading and indexing the file...";
    const problem = await onAttach(entry, chosen).catch(() => "The file could not be sent");
    button.disabled = false;
    status.textContent = problem;
  };
  holder.append(label, button, status);
  return holder;
}

function readingRow(entry, onAttach) {
  const row = element("li", undefined, "reading-entry");
  const status = READING_STATUSES[entry.status];
  const heading = element("p", undefined, "reading-title");
  heading.append(
    element("strong", entry.title),
    element("span", status.label, `reading-badge ${status.className}`)
  );
  const facts = [entry.authors.join(", "), entry.publication_year, entry.isbn && `ISBN ${entry.isbn}`];
  row.append(heading, element("p", facts.filter(Boolean).join(" · "), "reading-facts"));
  if (entry.rationale) {
    row.append(element("p", entry.rationale, "reading-rationale"));
  }
  row.append(lookupList(entry.lookup_links));
  if (entry.status !== "full_text_indexed") {
    row.append(attachControl(entry, onAttach));
  }
  return row;
}

export function showReadingList(view, onAttach) {
  const entries = view.entries;
  const indexed = entries.filter((entry) => entry.status === "full_text_indexed").length;
  byId("reading-list-summary").textContent =
    entries.length === 0
      ? `${view.topic_slug}: No canonical sources cataloged yet. Resume this pack to catalog them.`
      : `${view.topic_slug}: ${indexed} of ${entries.length} canonical sources have their full text indexed.`;
  byId("reading-list-entries").replaceChildren(
    ...entries.map((entry) => readingRow(entry, onAttach))
  );
  byId("reading-list-panel").hidden = false;
}

export async function showPacks(onResume, onReadingList) {
  const reply = await getJson("/api/packs");
  const list = byId("pack-list");
  list.replaceChildren();
  const packs = reply.ok ? reply.data.packs : [];
  for (const pack of packs) {
    const item = element("li", `${pack.canonical_title} - ${pack.source_count} sources `);
    const button = element("button", "Resume");
    button.type = "button";
    button.onclick = () => onResume(pack.topic_slug);
    const readingButton = element("button", "Reading list");
    readingButton.type = "button";
    readingButton.onclick = () => onReadingList(pack.topic_slug);
    item.append(button, readingButton);
    list.append(item);
  }
}
