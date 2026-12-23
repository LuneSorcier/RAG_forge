import { loadToken } from "/api.js";
import { startBuildPage } from "/build.js";
import { startSearchPage } from "/search.js";
import { startSetupPage } from "/setup.js";
import { startTelegramSourcePage } from "/telegram_source.js";

const PAGES = ["setup", "sources-telegram", "build", "search"];
const TELEGRAM_PATH = "/settings/sources/telegram";

function resolveCurrentPage() {
  const hashName = window.location.hash.replace("#", "");
  if (PAGES.includes(hashName)) {
    return hashName;
  }
  if (window.location.pathname === TELEGRAM_PATH) {
    return "sources-telegram";
  }
  return "setup";
}

function showPage() {
  const current = resolveCurrentPage();
  for (const section of document.querySelectorAll("section[data-page]")) {
    section.hidden = section.dataset.page !== current;
  }
  for (const link of document.querySelectorAll("nav a")) {
    const active = link.dataset.page === current;
    link.classList.toggle("active", active);
    if (active) {
      link.setAttribute("aria-current", "page");
    } else {
      link.removeAttribute("aria-current");
    }
  }
  document.dispatchEvent(new CustomEvent("pageshown", { detail: current }));
}

loadToken();
startSetupPage();
startTelegramSourcePage();
startBuildPage();
startSearchPage();
window.addEventListener("hashchange", showPage);
window.addEventListener("popstate", showPage);
showPage();
