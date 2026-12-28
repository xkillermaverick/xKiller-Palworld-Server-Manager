/* Opens the page for a visitor, and keeps its live values new for as long as somebody looks at it. */

import { make } from "/site/dom.js";
import { learn } from "/site/speech.js";
import { View } from "/site/home/view.js";

const EVERY = 15000;
const SOON = 2500; // Some values are only asked for once somebody looks at the website, so they come a moment later.

const dicSite = JSON.parse(document.getElementById("content").textContent);
const elmLoader = document.getElementById("loader");
let intTimer = 0;

/** Asks for the newest values. When the website itself was changed meanwhile, the page is loaded again. */
async function refresh(objView) {
  clearTimeout(intTimer);
  if (document.hidden) return;
  try {
    const objAnswer = await fetch(`/api/website/live?page=${encodeURIComponent(dicSite.page.slug)}`, { cache: "no-store" });
    if (objAnswer.ok) {
      const dicNew = await objAnswer.json();
      if (dicNew.stamp !== dicSite.stamp) {
        location.reload();
        return;
      }
      objView.update(dicNew.values);
    }
  } catch {
    // The connection is gone for a moment. What is on the page stays there.
  }
  intTimer = setTimeout(refresh, EVERY, objView);
}

/** Takes the loading screen away. */
function open() {
  if (!elmLoader) return;
  elmLoader.classList.add("gone");
  elmLoader.addEventListener("transitionend", () => elmLoader.remove(), { once: true });
}

/** Lets elements come in softly when they are scrolled to. Without movement they are simply there. */
function appear(elmWeb) {
  if (document.documentElement.hasAttribute("data-still") || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const objWatch = new IntersectionObserver((lstSeen) => {
    for (const objSeen of lstSeen.filter((objOne) => objOne.isIntersecting)) {
      objSeen.target.classList.remove("waiting");
      objWatch.unobserve(objSeen.target);
    }
  }, { rootMargin: "0px 0px -40px" });
  for (const elmBlock of elmWeb.querySelectorAll(".block")) {
    // What can be seen at once is never hidden first.
    if (elmBlock.getBoundingClientRect().top < innerHeight) continue;
    elmBlock.classList.add("waiting");
    objWatch.observe(elmBlock);
  }
}

/** Says once a day that this app is used for a business without a license. */
function remind() {
  const strToday = new Date().toDateString();
  try {
    if (localStorage.getItem("palworld-reminder") === strToday) return;
    localStorage.setItem("palworld-reminder", strToday);
  } catch {
    /* A browser that keeps nothing shows it each time. */
  }
  const elmClose = make("button", { type: "button", class: "go" }, "OK");
  const elmDialog = make("dialog", { class: "reminder" }, make("p", {}, dicSite.reminder), elmClose);
  elmClose.addEventListener("click", () => elmDialog.close());
  elmDialog.addEventListener("close", () => elmDialog.remove());
  document.body.append(elmDialog);
  elmDialog.showModal();
}

await learn();
const objView = new View(dicSite);
document.body.append(...objView.draw());
objView.tick();
open();
appear(objView.elmWeb);
if (location.hash.length > 1) document.getElementById(location.hash.slice(1))?.scrollIntoView();
if (dicSite.reminder) remind();
if (dicSite.page) {
  intTimer = setTimeout(refresh, Object.values(objView.values).includes(null) ? SOON : EVERY, objView);
  document.addEventListener("visibilitychange", () => refresh(objView));
  setInterval(() => document.hidden || objView.tick(), 1000);
}
