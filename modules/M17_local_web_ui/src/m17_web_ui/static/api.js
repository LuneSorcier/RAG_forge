const TOKEN_KEY = "ragForgeToken";
const TOKEN_HEADER = "X-RAG-Forge-Token";

export function loadToken() {
  const params = new URLSearchParams(window.location.search);
  const fromUrl = params.get("token");
  if (fromUrl) {
    sessionStorage.setItem(TOKEN_KEY, fromUrl);
    window.history.replaceState(null, "", window.location.pathname + window.location.hash);
  }
  return sessionStorage.getItem(TOKEN_KEY) || "";
}

async function send(method, path, body, contentType) {
  const headers = { [TOKEN_HEADER]: loadToken() };
  const options = { method, headers };
  if (body !== undefined) {
    headers["Content-Type"] = contentType;
    options.body = body;
  }
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  return { ok: response.ok, status: response.status, data };
}

export function getJson(path) {
  return send("GET", path);
}

export function postJson(path, body) {
  return send("POST", path, JSON.stringify(body === undefined ? {} : body), "application/json");
}

export function postFile(path, file) {
  return send("POST", path, file, "application/octet-stream");
}

export function openEvents(eventsUrl, handlers) {
  const source = new EventSource(`${eventsUrl}?token=${encodeURIComponent(loadToken())}`);
  const names = Object.keys(handlers).filter((name) => name !== "error");
  for (const name of names) {
    source.addEventListener(name, (message) => {
      handlers[name](JSON.parse(message.data));
    });
  }
  source.addEventListener("run_finished", () => source.close());
  source.onerror = () => {
    source.close();
    if (handlers.error) {
      handlers.error();
    }
  };
  return source;
}

export function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) {
    node.textContent = text;
  }
  if (className) {
    node.className = className;
  }
  return node;
}
