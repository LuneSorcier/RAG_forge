import { element, getJson, postJson } from "/api.js";

async function fillPacks(select) {
  const reply = await getJson("/api/packs");
  select.replaceChildren();
  const packs = reply.ok ? reply.data.packs : [];
  for (const pack of packs) {
    const option = element("option", `${pack.canonical_title} (${pack.topic_slug})`);
    option.value = pack.topic_slug;
    select.append(option);
  }
}

function showHits(list, hits) {
  list.replaceChildren();
  for (const hit of hits) {
    const page = hit.page_start === null ? "n/a" : hit.page_start;
    const item = element("li", `${hit.title} (page ${page}, score ${hit.score.toFixed(3)})`);
    item.append(element("div", hit.snippet));
    list.append(item);
  }
}

export function startSearchPage() {
  const select = document.getElementById("search-pack");
  const status = document.getElementById("search-status");
  const list = document.getElementById("search-results");
  document.addEventListener("pageshown", (shown) => {
    if (shown.detail === "search") {
      fillPacks(select);
    }
  });
  document.getElementById("search-form").addEventListener("submit", async (submitEvent) => {
    submitEvent.preventDefault();
    status.textContent = "Searching...";
    const body = { topic_slug: select.value, query_text: document.getElementById("search-query").value };
    const reply = await postJson("/api/search", body);
    if (!reply.ok) {
      status.textContent = typeof reply.data.detail === "string" ? reply.data.detail : "Search failed";
      list.replaceChildren();
      return;
    }
    status.textContent = `${reply.data.hits.length} result(s)`;
    showHits(list, reply.data.hits);
  });
}
