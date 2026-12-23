import { element, getJson, postJson } from "/api.js";

const API_BASE = "/api/sources/telegram";
const HASH_PLACEHOLDER = "••••••••••••••••";
const API_ID_RE = /^[0-9]{5,10}$/;
const API_HASH_RE = /^[0-9a-fA-F]{32}$/;
const PHONE_RE = /^\+[1-9][0-9]{6,14}$/;
const HANDLE_RE = /^[a-z][a-z0-9_]{3,31}$/;
const GROUP_ID_RE = /^-[0-9]{5,20}$/;

function normalizeHandle(raw, kind) {
  let text = String(raw || "").trim();
  if (!text) {
    return "";
  }
  const lower = text.toLowerCase();
  if (lower.startsWith("tg:")) {
    text = text.slice(3);
    while (text.startsWith("/")) {
      text = text.slice(1);
    }
    if (text.toLowerCase().startsWith("resolve?domain=")) {
      text = text.slice("resolve?domain=".length);
    }
  } else if (lower.startsWith("https:") || lower.startsWith("http:")) {
    try {
      const parsed = new URL(text);
      if (["t.me", "telegram.me", "telegram.dog"].includes(parsed.hostname.toLowerCase())) {
        text = parsed.pathname.replace(/^\/+/, "");
      }
    } catch {
      return text;
    }
  } else {
    for (const host of ["t.me/", "telegram.me/", "telegram.dog/"]) {
      if (lower.startsWith(host)) {
        text = text.slice(host.length);
        break;
      }
    }
  }
  while (text.endsWith("/")) {
    text = text.slice(0, -1);
  }
  if (text.startsWith("@")) {
    text = text.slice(1);
  }
  if (kind === "group" && GROUP_ID_RE.test(text)) {
    return text;
  }
  return text.toLowerCase();
}

function validateHandleValue(value, kind, required) {
  if (!value) {
    return required ? "Enter a Telegram bot username or group chat ID" : "";
  }
  if (kind === "group" && GROUP_ID_RE.test(value)) {
    return "";
  }
  if (HANDLE_RE.test(value)) {
    return "";
  }
  return kind === "group"
    ? "Use a valid group username or numeric ID (e.g. -1001234567890)"
    : "Use a valid bot username (4–32 letters, digits, underscores)";
}

function formatSeconds(total) {
  const safe = Math.max(0, Math.floor(total));
  const mins = String(Math.floor(safe / 60)).padStart(2, "0");
  const secs = String(safe % 60).padStart(2, "0");
  return `${mins}:${secs}`;
}

export function startTelegramSourcePage() {
  const apiIdEl = document.getElementById("tg-api-id");
  const apiHashEl = document.getElementById("tg-api-hash");
  const phoneEl = document.getElementById("tg-phone");
  const primaryHandleEl = document.getElementById("tg-primary-handle");
  const primaryKindEl = document.getElementById("tg-primary-kind");
  const extraTargetsEl = document.getElementById("tg-extra-targets");
  const addTargetBtn = document.getElementById("tg-add-target");
  const sendBtn = document.getElementById("tg-send-code");
  const countdownEl = document.getElementById("tg-countdown");
  const sendErrEl = document.getElementById("tg-send-error");
  const verifyBox = document.getElementById("tg-verify-box");
  const codeLabel = document.getElementById("tg-code-label");
  const codeInput = document.getElementById("tg-code-input");
  const passLabel = document.getElementById("tg-password-label");
  const passInput = document.getElementById("tg-password-input");
  const verifyBtn = document.getElementById("tg-verify-btn");
  const attemptsEl = document.getElementById("tg-attempts");
  const verifyErrEl = document.getElementById("tg-verify-error");
  const stateBadge = document.getElementById("tg-connection-status");
  const loggedAtEl = document.getElementById("tg-logged-in-at");
  const fpEl = document.getElementById("tg-fingerprint");
  const signOutBtn = document.getElementById("tg-sign-out");
  const testBtn = document.getElementById("tg-test-btn");
  const testCooldownEl = document.getElementById("tg-test-cooldown");
  const testPanel = document.getElementById("tg-test-panel");
  const testStatusEl = document.getElementById("tg-test-status");
  const testMetaEl = document.getElementById("tg-test-meta");
  const enabledEl = document.getElementById("tg-enabled");
  const saveBtn = document.getElementById("tg-save-btn");
  const saveStatusEl = document.getElementById("tg-save-status");
  const idErrEl = document.getElementById("tg-identifiers-error");

  const ui = {
    hasApiHash: false,
    hasValidSession: false,
    lastTestOk: false,
    savedEnabled: false,
    verifyStage: "code",
    loginTimerId: 0,
    loginSecondsLeft: 0,
    cooldownTimerId: 0,
    cooldownLeft: 0,
  };

  function setError(id, msg) {
    const node = document.getElementById(id);
    if (node) {
      node.textContent = msg || "";
    }
  }

  function validateApiId(show) {
    const ok = API_ID_RE.test(apiIdEl.value.trim());
    if (show) {
      setError("tg-api-id-error", ok ? "" : "API ID must be 5 to 10 digits");
    }
    return ok;
  }

  function validateApiHash(show) {
    const val = apiHashEl.value.trim();
    const ok =
      API_HASH_RE.test(val) || (ui.hasApiHash && (val === "" || val === HASH_PLACEHOLDER));
    if (show) {
      setError("tg-api-hash-error", ok ? "" : "API hash must be 32 hexadecimal characters");
    }
    return ok;
  }

  function validatePhone(show) {
    const ok = PHONE_RE.test(phoneEl.value.trim());
    if (show) {
      setError("tg-phone-error", ok ? "" : "Phone must use E.164 format (e.g. +15551234567)");
    }
    return ok;
  }

  function refreshSendEnabled() {
    const ready = validateApiId(false) && validateApiHash(false) && validatePhone(false);
    sendBtn.disabled = !ready || ui.loginSecondsLeft > 0;
  }

  function refreshSaveEnabled() {
    const canEnable = ui.lastTestOk || ui.hasValidSession;
    const togglingOff = ui.savedEnabled && !enabledEl.checked;
    saveBtn.disabled = !(canEnable || togglingOff);
  }

  function createExtraRow(handle = "", kind = "bot") {
    const row = element("div", undefined, "tg-target-row");
    const wrap = element("label", "Additional handle", "tg-grow");
    const input = document.createElement("input");
    input.type = "text";
    input.autocomplete = "off";
    input.value = handle;
    input.placeholder = "backup_bot or -1001234567890";
    const err = element("span", "", "field-error");
    err.setAttribute("role", "alert");
    wrap.append(input, err);
    const kindWrap = element("label", "Kind");
    const sel = document.createElement("select");
    for (const [val, label] of [
      ["bot", "Bot (1-on-1)"],
      ["group", "Group chat"],
    ]) {
      const opt = document.createElement("option");
      opt.value = val;
      opt.textContent = label;
      sel.append(opt);
    }
    sel.value = kind === "group" ? "group" : "bot";
    kindWrap.append(sel);
    const removeBtn = element("button", "Remove", "secondary");
    removeBtn.type = "button";
    removeBtn.addEventListener("click", () => row.remove());
    input.addEventListener("blur", () => {
      const norm = normalizeHandle(input.value, sel.value);
      input.value = norm;
      err.textContent = validateHandleValue(norm, sel.value, false);
    });
    row.append(wrap, kindWrap, removeBtn);
    extraTargetsEl.append(row);
  }

  function collectTargets() {
    const list = [];
    const primary = normalizeHandle(primaryHandleEl.value, primaryKindEl.value);
    primaryHandleEl.value = primary;
    if (primary) {
      list.push({ handle: primary, kind: primaryKindEl.value, enabled: true });
    }
    for (const row of extraTargetsEl.querySelectorAll(".tg-target-row")) {
      const inp = row.querySelector("input");
      const sel = row.querySelector("select");
      const norm = normalizeHandle(inp.value, sel.value);
      inp.value = norm;
      if (norm) {
        list.push({ handle: norm, kind: sel.value, enabled: true });
      }
    }
    return list;
  }

  function collectIdentifiers() {
    const out = [];
    for (const id of ["tg-id-doi", "tg-id-isbn", "tg-id-title"]) {
      const box = document.getElementById(id);
      if (box && box.checked) {
        out.push(box.value);
      }
    }
    return out;
  }

  function stopLoginTimer() {
    if (ui.loginTimerId) {
      window.clearInterval(ui.loginTimerId);
      ui.loginTimerId = 0;
    }
    ui.loginSecondsLeft = 0;
    countdownEl.textContent = "";
    refreshSendEnabled();
  }

  function hideVerifyBox() {
    verifyBox.hidden = true;
    codeInput.value = "";
    passInput.value = "";
  }

  function startLoginTimer(seconds) {
    stopLoginTimer();
    ui.loginSecondsLeft = seconds;
    countdownEl.textContent = `Code expires in ${formatSeconds(ui.loginSecondsLeft)}`;
    refreshSendEnabled();
    ui.loginTimerId = window.setInterval(() => {
      ui.loginSecondsLeft -= 1;
      if (ui.loginSecondsLeft <= 0) {
        stopLoginTimer();
        hideVerifyBox();
        sendErrEl.textContent = "Login code expired. Send a new login code.";
        return;
      }
      countdownEl.textContent = `Code expires in ${formatSeconds(ui.loginSecondsLeft)}`;
    }, 1000);
  }

  function startCooldown(seconds) {
    if (ui.cooldownTimerId) {
      window.clearInterval(ui.cooldownTimerId);
    }
    ui.cooldownLeft = Math.max(0, Math.ceil(seconds));
    testBtn.disabled = ui.cooldownLeft > 0;
    testCooldownEl.textContent = ui.cooldownLeft > 0 ? `Wait ${ui.cooldownLeft}s` : "";
    if (ui.cooldownLeft <= 0) {
      return;
    }
    ui.cooldownTimerId = window.setInterval(() => {
      ui.cooldownLeft -= 1;
      if (ui.cooldownLeft <= 0) {
        window.clearInterval(ui.cooldownTimerId);
        ui.cooldownTimerId = 0;
        testBtn.disabled = false;
        testCooldownEl.textContent = "";
        return;
      }
      testCooldownEl.textContent = `Wait ${ui.cooldownLeft}s`;
    }, 1000);
  }

  function applyTargetRowError(field, message) {
    const match = /^targets\.([0-9]+)\.handle$/.exec(field);
    if (!match) {
      return false;
    }
    const rowIdx = Number(match[1]) - 1;
    const rows = extraTargetsEl.querySelectorAll(".tg-target-row");
    const row = rows[rowIdx];
    const errNode = row ? row.querySelector(".field-error") : null;
    if (!errNode) {
      return false;
    }
    errNode.textContent = message;
    return true;
  }

  function applyFieldErrors(detail, fallbackEl) {
    if (!Array.isArray(detail)) {
      return false;
    }
    const unmatched = [];
    let matched = 0;
    for (const item of detail) {
      if (item.field === "api_id") {
        setError("tg-api-id-error", item.message);
        matched += 1;
      } else if (item.field === "api_hash") {
        setError("tg-api-hash-error", item.message);
        matched += 1;
      } else if (item.field === "phone") {
        setError("tg-phone-error", item.message);
        matched += 1;
      } else if (item.field === "primary_handle") {
        setError("tg-primary-handle-error", item.message);
        matched += 1;
      } else if (item.field === "supported_identifiers") {
        idErrEl.textContent = item.message;
        matched += 1;
      } else if (item.field === "code" || item.field === "password") {
        verifyErrEl.textContent = item.message;
        matched += 1;
      } else if (applyTargetRowError(String(item.field || ""), item.message)) {
        matched += 1;
      } else if (item.message) {
        unmatched.push(String(item.message));
      }
    }
    if (unmatched.length > 0 && fallbackEl) {
      fallbackEl.textContent = unmatched.join("; ");
      return true;
    }
    return matched > 0;
  }

  function renderConnectionState(data) {
    ui.hasApiHash = Boolean(data.has_api_hash);
    ui.hasValidSession = Boolean(data.has_valid_session);
    ui.lastTestOk = Boolean(data.last_test_ok);
    ui.savedEnabled = Boolean(data.enabled);
    stateBadge.className = "tg-badge";
    if (data.status === "logged_in") {
      stateBadge.textContent = `Logged in as ${data.masked_phone || "Telegram account"}`;
      stateBadge.classList.add("tg-badge-ok");
      loggedAtEl.textContent = data.logged_in_at ? `Signed in: ${data.logged_in_at}` : "";
      loggedAtEl.hidden = !data.logged_in_at;
      fpEl.textContent = data.session_fingerprint ? `Session: ${data.session_fingerprint}` : "";
      fpEl.hidden = !data.session_fingerprint;
      signOutBtn.hidden = false;
    } else if (data.status === "session_invalid") {
      stateBadge.textContent = "Session invalid";
      stateBadge.classList.add("tg-badge-warn");
      loggedAtEl.hidden = true;
      fpEl.hidden = true;
      signOutBtn.hidden = false;
    } else {
      stateBadge.textContent = "Not configured";
      loggedAtEl.hidden = true;
      fpEl.hidden = true;
      signOutBtn.hidden = true;
    }
    refreshSendEnabled();
    refreshSaveEnabled();
  }

  function renderState(data) {
    if (data.api_id !== null && data.api_id !== undefined) {
      apiIdEl.value = String(data.api_id);
    }
    if (Boolean(data.has_api_hash) && !apiHashEl.value) {
      apiHashEl.value = HASH_PLACEHOLDER;
    }
    extraTargetsEl.replaceChildren();
    const targets = Array.isArray(data.targets) ? data.targets : [];
    if (targets.length > 0) {
      primaryHandleEl.value = targets[0].handle || "";
      primaryKindEl.value = targets[0].kind === "group" ? "group" : "bot";
      for (const extra of targets.slice(1)) {
        createExtraRow(extra.handle || "", extra.kind || "bot");
      }
    }
    const ids = new Set(data.supported_identifiers || ["doi", "isbn", "title"]);
    for (const name of ["doi", "isbn", "title"]) {
      const box = document.getElementById(`tg-id-${name}`);
      if (box) {
        box.checked = ids.has(name);
      }
    }
    enabledEl.checked = Boolean(data.enabled);
    renderConnectionState(data);
  }

  async function refreshState(preserveInputs = false) {
    const reply = await getJson(`${API_BASE}/state`);
    if (reply.ok) {
      if (preserveInputs) {
        renderConnectionState(reply.data);
      } else {
        renderState(reply.data);
      }
    }
  }

  for (const formId of ["tg-credentials-form", "tg-login-form"]) {
    const form = document.getElementById(formId);
    if (form) {
      form.addEventListener("submit", (event) => event.preventDefault());
    }
  }
  apiIdEl.addEventListener("blur", () => {
    validateApiId(true);
    refreshSendEnabled();
  });
  apiHashEl.addEventListener("focus", () => {
    if (apiHashEl.value === HASH_PLACEHOLDER) {
      apiHashEl.value = "";
    }
  });
  apiHashEl.addEventListener("blur", () => {
    validateApiHash(true);
    refreshSendEnabled();
  });
  phoneEl.addEventListener("blur", () => {
    validatePhone(true);
    refreshSendEnabled();
  });
  for (const field of [apiIdEl, apiHashEl, phoneEl]) {
    field.addEventListener("input", refreshSendEnabled);
  }
  primaryHandleEl.addEventListener("blur", () => {
    const norm = normalizeHandle(primaryHandleEl.value, primaryKindEl.value);
    primaryHandleEl.value = norm;
    setError("tg-primary-handle-error", validateHandleValue(norm, primaryKindEl.value, true));
  });
  primaryKindEl.addEventListener("change", () => {
    if (primaryHandleEl.value.trim()) {
      const norm = normalizeHandle(primaryHandleEl.value, primaryKindEl.value);
      primaryHandleEl.value = norm;
      setError("tg-primary-handle-error", validateHandleValue(norm, primaryKindEl.value, true));
    }
  });
  addTargetBtn.addEventListener("click", () => createExtraRow());
  enabledEl.addEventListener("change", refreshSaveEnabled);

  sendBtn.addEventListener("click", async () => {
    sendErrEl.textContent = "";
    verifyErrEl.textContent = "";
    if (!validateApiId(true) || !validateApiHash(true) || !validatePhone(true)) {
      refreshSendEnabled();
      return;
    }
    const rawHash = apiHashEl.value.trim();
    const payload = {
      api_id: Number(apiIdEl.value.trim()),
      api_hash: rawHash && rawHash !== HASH_PLACEHOLDER ? rawHash : null,
      phone: phoneEl.value.trim(),
    };
    sendBtn.disabled = true;
    const reply = await postJson(`${API_BASE}/login/send-code`, payload);
    if (!reply.ok) {
      if (!applyFieldErrors(reply.data.detail, sendErrEl)) {
        sendErrEl.textContent = String(reply.data.detail || "Unable to send login code");
      }
      refreshSendEnabled();
      return;
    }
    ui.verifyStage = "code";
    verifyBox.hidden = false;
    codeLabel.hidden = false;
    passLabel.hidden = true;
    codeInput.value = "";
    passInput.value = "";
    attemptsEl.textContent = `Attempts remaining: ${reply.data.attempts_remaining}`;
    startLoginTimer(reply.data.expires_in_seconds || 300);
    codeInput.focus();
  });

  verifyBtn.addEventListener("click", async () => {
    verifyErrEl.textContent = "";
    const payload =
      ui.verifyStage === "2fa"
        ? { password: passInput.value }
        : { code: codeInput.value.trim() };
    const reply = await postJson(`${API_BASE}/login/verify`, payload);
    if (!reply.ok) {
      if (!applyFieldErrors(reply.data.detail, verifyErrEl)) {
        verifyErrEl.textContent = String(reply.data.detail || "Verification failed");
      }
      if (reply.data.attempts_remaining !== undefined) {
        attemptsEl.textContent = `Attempts remaining: ${reply.data.attempts_remaining}`;
      }
      if (reply.data.discarded) {
        stopLoginTimer();
        hideVerifyBox();
      }
      return;
    }
    if (reply.data.status === "2fa_required") {
      ui.verifyStage = "2fa";
      codeLabel.hidden = true;
      passLabel.hidden = false;
      passInput.value = "";
      attemptsEl.textContent = `Attempts remaining: ${reply.data.attempts_remaining}`;
      passInput.focus();
      return;
    }
    stopLoginTimer();
    hideVerifyBox();
    apiHashEl.value = HASH_PLACEHOLDER;
    phoneEl.value = "";
    await refreshState(true);
  });

  signOutBtn.addEventListener("click", async () => {
    stopLoginTimer();
    hideVerifyBox();
    const reply = await postJson(`${API_BASE}/sign-out`, {});
    if (reply.ok) {
      renderState(reply.data);
    }
  });

  testBtn.addEventListener("click", async () => {
    setError("tg-primary-handle-error", "");
    const targets = collectTargets();
    testPanel.hidden = false;
    testStatusEl.textContent = "Testing connection...";
    testMetaEl.textContent = "";
    const reply = await postJson(`${API_BASE}/test`, { targets });
    if (reply.status === 429) {
      testStatusEl.textContent = String(reply.data.detail || "Test rate-limited");
      startCooldown(reply.data.retry_after_seconds || 15);
      return;
    }
    if (!reply.ok) {
      if (applyFieldErrors(reply.data.detail, testStatusEl)) {
        if (testStatusEl.textContent === "Testing connection...") {
          testStatusEl.textContent = "Test failed — check the highlighted fields.";
        }
      } else {
        testStatusEl.textContent = String(reply.data.detail || "Test failed");
      }
      return;
    }
    const label = reply.data.display_name ? `${reply.data.display_name} — ` : "";
    testStatusEl.textContent = `${label}${reply.data.status}`;
    testMetaEl.textContent = `Latency: ${reply.data.latency_ms} ms`;
    startCooldown(reply.data.cooldown_seconds || 15);
    await refreshState(true);
  });

  saveBtn.addEventListener("click", async () => {
    saveStatusEl.textContent = "";
    idErrEl.textContent = "";
    setError("tg-primary-handle-error", "");
    for (const errNode of extraTargetsEl.querySelectorAll(".field-error")) {
      errNode.textContent = "";
    }
    const targets = collectTargets();
    const supported = collectIdentifiers();
    const reply = await postJson(`${API_BASE}/save`, {
      enabled: enabledEl.checked,
      targets,
      supported_identifiers: supported,
    });
    if (!reply.ok) {
      if (!applyFieldErrors(reply.data.detail, saveStatusEl)) {
        saveStatusEl.textContent = String(reply.data.detail || "Could not save settings");
      }
      return;
    }
    saveStatusEl.textContent = enabledEl.checked ? "Saved and enabled." : "Saved (disabled).";
    renderState(reply.data);
  });

  document.addEventListener("pageshown", (event) => {
    if (event.detail === "sources-telegram") {
      refreshState();
    }
  });
}
