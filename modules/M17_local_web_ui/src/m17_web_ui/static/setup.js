import { postJson } from "/api.js";

const SAVED_DOTS = "••••••••";

export function startSetupPage() {
  const form = document.getElementById("setup-form");
  const status = document.getElementById("setup-status");
  const keyField = document.getElementById("setup-key");
  form.addEventListener("submit", async (submitEvent) => {
    submitEvent.preventDefault();
    status.textContent = "Saving...";
    const typedKey = keyField.value.trim();
    const keyChanged = typedKey !== "" && typedKey !== SAVED_DOTS;
    const payload = {
      preset: document.getElementById("setup-preset").value,
      base_url: document.getElementById("setup-url").value.trim() || null,
      model: document.getElementById("setup-model").value.trim() || null,
      api_key: keyChanged ? typedKey : null,
    };
    const reply = await postJson("/api/setup", payload);
    if (!reply.ok || !reply.data.saved) {
      status.textContent = "Not saved. Check the AI service, address and model.";
      return;
    }
    keyField.value = keyChanged || typedKey === SAVED_DOTS ? SAVED_DOTS : "";
    status.textContent = reply.data.ai_service_reachable
      ? "Saved. The AI service answered."
      : "Saved. The AI service did not answer yet.";
  });
  keyField.addEventListener("focus", () => {
    if (keyField.value === SAVED_DOTS) {
      keyField.value = "";
    }
  });
}
