import { loadToken } from "/api.js";
import { startBuildPage } from "/build.js";
import { startSearchPage } from "/search.js";
import { startSetupPage } from "/setup.js";

const PAGES = ["setup", "build", "search"];

function showPage() {
  const wanted = window.location.hash.replace("#", "");
  const current = PAGES.includes(wanted) ? wanted : "setup";
  for (const section of document.querySelectorAll("section[data-page]")) {
    section.hidden = section.dataset.page !== current;
  }
  for (const link of document.querySelectorAll("nav a")) {
    link.classList.toggle("active", link.dataset.page === current);
  }
  document.dispatchEvent(new CustomEvent("pageshown", { detail: current }));
}

loadToken();
startSetupPage();
startBuildPage();
startSearchPage();
window.addEventListener("hashchange", showPage);
showPage();
