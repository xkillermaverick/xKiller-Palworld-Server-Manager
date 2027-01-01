/* The frame of the site: signing in, the list of pages, and which one is open. */

import { menu } from "/site/menu.js";
import { button, choice, field, icon, make, say, sure } from "/site/dom.js";
import { News, get, post, use, whenSignedOut } from "/site/link.js";
import { Backdrop, mood, sky } from "/site/sky.js";
import { NAMES, choose, chosen, learn, shown } from "/site/speech.js";
import { date } from "/site/words.js";

// Every page of the site: its words, its picture and its file.
const PAGES = {
  overview: ["Overview", "gauge"],
  players: ["Players", "users"],
  console: ["Console", "square-terminal"],
  world: ["World settings", "sliders-horizontal"],
  backups: ["Backups", "archive"],
  timetable: ["Timetable", "calendar-clock"],
  worldtools: ["Save editor", "pencil"],
  mods: ["Mods", "puzzle"],
  files: ["Files", "folder"],
  events: ["Events", "bell"],
  report: ["Report", "activity"],
  help: ["Help", "circle-question-mark"],
  website: ["Website", "app-window"],
  games: ["Other games", "gamepad-2"],
  websites: ["Other websites", "panels-top-left"],
  people: ["People", "key-round"],
  friends: ["People", "key-round"],
  customers: ["Customers", "users-round"],
  account: ["Your account", "user"],
};
// The loading screen stands in the page itself. It moves out of the way of everything that is drawn meanwhile.
const elmOpening = document.getElementById("opening");
document.documentElement.append(elmOpening);
const ON_PHONE = 4; // Pages in the bar at the bottom of a phone. The rest is behind "More".

const objNews = new News();
let dicHello = {};
let dicMe = null;
let dicServer = null; // The row of the chosen server.
let fncLeave = null;
let objBackdrop = null; // The landscape behind every page, unless it only stands on the overview.

/** A mark and a name, as it stands on every screen. With several servers, the chosen one stands below. */
function brand(strBelow = "") {
  const elmWords = make("span", { class: "words", translate: "no" }, make("strong", { translate: "no" }, dicHello.title), strBelow ? make("small", { class: "soft", translate: "no" }, strBelow) : null);
  return make("span", { class: "brand" }, make("img", { src: "/images/mark.png", alt: "", width: 36, height: 36 }), elmWords);
}

/** The list of languages. The page is loaded again after a choice, so that every word of it changes. */
function languages() {
  const lstChoices = [["", "Browser language"], ...Object.entries(NAMES).map(([strOne, strName]) => [strOne, strName, strOne])];
  return choice(lstChoices, chosen(), "Language", (strCode) => {
    choose(strCode);
    location.reload();
  });
}

/* Signing in */

/** What stands behind the sign-in card: the owner's picture, or the landscape of the app at this time of day. */
function view() {
  if (dicHello.picture) return make("img", { class: "view", src: "/picture", alt: "" });
  const strMood = mood({ state: dicHello.public && !dicHello.public.up ? "stopped" : "running" });
  const elmSky = sky(strMood, dicHello.public?.players || 0, dicHello.landscape, dicHello.moves);
  elmSky.classList.add("view");
  return elmSky;
}

/** The screen for somebody who is not signed in. */
function outside(...lstInside) {
  objNews.close();
  fncLeave?.();
  fncLeave = null;
  objSite.unsaved = null;
  dicMe = null;
  const lstPublic = dicHello.public
    ? [make("p", { class: `pill ${dicHello.public.up ? "good" : ""}` }, dicHello.public.up ? `Online, ${dicHello.public.players} of ${dicHello.public.most} playing` : "Offline")]
    : [];
  document.body.replaceChildren(make("main", { class: "outside" }, view(), make("div", { class: "card door" }, brand(), ...lstPublic, ...lstInside, make("div", { class: "tongue" }, icon("globe"), languages()))));
  document.title = dicHello.title;
  document.querySelector("input")?.focus();
}

/** Asks for a name and a password, and for a code when the account has one. */
function signIn(strWords = "") {
  if (dicHello.empty) {
    outside(make("h1", {}, "No accounts yet"), make("p", { class: "soft" }, "Make the first account in the app: Remote control, Your website."));
    return;
  }
  const objName = field("Name", { name: "username", autocomplete: "username", autocapitalize: "none", spellcheck: "false", required: true });
  const objPassword = field("Password", { name: "password", type: "password", autocomplete: "current-password", required: true });
  const objCode = field("Code from your phone", { name: "code", inputmode: "numeric", autocomplete: "one-time-code", maxlength: 20 }, "Or one of your spare codes.");
  objCode.elmAll.hidden = true;
  const elmWrong = make("p", { class: "wrong", role: "alert" }, strWords);
  const elmGo = make("button", { type: "submit", class: "button primary wide" }, "Sign in");
  const elmForm = make("form", {}, objName.elmAll, objPassword.elmAll, objCode.elmAll, elmWrong, elmGo);
  elmForm.addEventListener("submit", async (objEvent) => {
    objEvent.preventDefault();
    elmGo.disabled = true;
    elmWrong.textContent = "";
    try {
      const dicSaid = await post("/api/sign-in", { name: objName.elmInput.value, password: objPassword.elmInput.value, code: objCode.elmInput.value });
      if (dicSaid.code) {
        objCode.elmAll.hidden = false;
        objCode.elmInput.focus();
      } else {
        await inside();
      }
    } catch (objError) {
      elmWrong.textContent = shown(objError.message);
      (objCode.elmAll.hidden ? objPassword : objCode).elmInput.select();
    } finally {
      elmGo.disabled = false;
    }
  });
  const elmCompany = dicHello.company ? make("a", { class: "button wide", href: "/control/company" }, dicHello.company.name ? `Sign in with ${dicHello.company.name}` : "Sign in with your company") : null;
  outside(make("h1", {}, "Sign in"), dicHello.welcome ? make("p", { class: "soft" }, dicHello.welcome) : null, elmForm, elmCompany);
}

/** Answers an invitation with a password. The secret stands behind the # and so never reaches a log. */
async function invitation(strInvite) {
  let strName;
  try {
    strName = (await post("/api/invitation", { invite: strInvite })).name;
  } catch (objError) {
    signIn(objError.message);
    return;
  }
  const objName = field("Name", { name: "username", autocomplete: "username", value: strName, readonly: true });
  const objPassword = field("Choose a password", { name: "password", type: "password", autocomplete: "new-password", minlength: 10 }, "At least 10 characters.");
  const objAgain = field("Repeat password", { type: "password", autocomplete: "new-password" });
  const elmWrong = make("p", { class: "wrong", role: "alert" });
  const elmForm = make("form", {}, objName.elmAll, objPassword.elmAll, objAgain.elmAll, elmWrong, make("button", { type: "submit", class: "button primary wide" }, "Continue"));
  elmForm.addEventListener("submit", async (objEvent) => {
    objEvent.preventDefault();
    if (objPassword.elmInput.value !== objAgain.elmInput.value) {
      elmWrong.textContent = shown("The two passwords are not the same.");
      return;
    }
    try {
      await post("/api/accept", { invite: strInvite, password: objPassword.elmInput.value });
      await inside();
    } catch (objError) {
      elmWrong.textContent = shown(objError.message);
    }
  });
  outside(make("h1", {}, `Welcome, ${strName}`), elmForm);
}

/** Somebody comes back from the checkout. The shop's message about it can take a moment longer. */
async function bought(strOrder) {
  outside(make("h1", {}, "Thank you"), make("p", { class: "soft", role: "status" }, "Your server is being set up."), make("div", { class: "busy" }));
  for (let intTry = 0; intTry < 30; intTry += 1) {
    const dicSaid = await post("/api/claim", { order: strOrder }).catch(() => ({}));
    if (dicSaid.invite) return invitation(dicSaid.invite);
    if (dicSaid.name) return signIn();
    await new Promise((fncDone) => setTimeout(fncDone, 2000));
  }
  return outside(make("h1", {}, "This takes longer"), make("p", { class: "soft" }, "Your payment is safe. Try again in a few minutes."), button("Try again", () => bought(strOrder), "primary"));
}

/* The frame */

/** Everything a page gets to work with. */
const objSite = {
  news: objNews,
  // A page with something to save puts a function here that says if anything is not saved yet.
  unsaved: null,
  get me() {
    return dicMe;
  },
  get title() {
    return dicHello.title;
  },
  /** Which server was chosen. */
  get server() {
    return dicServer?.id || "";
  },
  /** Why the chosen server is paused for this customer, or nothing. */
  get paused() {
    return dicServer?.paused || "";
  },
  may: (strRight) => (dicServer?.rights ?? dicMe.rights).includes(strRight),
  go: (strPage) => (location.hash = strPage),
  languages,
  /** Reads again who is signed in, after something about the account changed. */
  async renew() {
    await meet();
    frame();
    await show();
  },
};

/** Reads who is signed in, and finds the server they looked at last. */
async function meet() {
  dicMe = await get("/api/me");
  let strLast = "";
  try {
    strLast = localStorage.getItem("palworld-server") || "";
  } catch {
    /* A browser that keeps nothing begins with the first server. */
  }
  dicServer = dicMe.servers.find((dicOne) => dicOne.id === strLast) ?? dicMe.servers[0] ?? null;
  const blnAway = dicServer && !dicServer.own;
  use(blnAway ? dicServer.id : "", dicMe.passes);
  dicMe.pages = [...(dicServer?.pages ?? dicMe.pages), ...(dicMe.friends ? ["friends"] : [])];
}

/** Goes on with another server. */
async function turnTo(strId) {
  if (strId === dicServer.id || (objSite.unsaved?.() && !(await sure("Leave without saving?", "What you changed on this page is lost.", "Leave", true)))) return;
  try {
    localStorage.setItem("palworld-server", strId);
  } catch {
    /* Then it counts until the page is loaded again. */
  }
  objSite.unsaved = null;
  await meet();
  frame();
  objNews.turn();
  await show();
}

/** The mark as a button. Behind it are the other servers, every page on a phone, and the links of whoever runs this. */
function home(blnPhone = false) {
  const strServer = dicMe.servers.length > 1 ? dicServer.name : "";
  const elmBrand = brand(strServer);
  // Without anything behind it, it is no button. On a phone the pages are always there.
  if (!blnPhone && !strServer && !dicMe.home && !dicMe.links.length && !dicMe.brand) return elmBrand;
  const elmButton = make("button", { type: "button", class: "mark", "aria-haspopup": "dialog", "aria-label": "Menu" }, elmBrand, icon("chevron-down"));
  elmButton.addEventListener("click", () => menu(elmButton, objSite, { title: dicHello.title, server: dicServer, pages: dicMe.pages.map((strId) => entry(strId, ...PAGES[strId])), turnTo }));
  return elmButton;
}

/** What a customer has to know about the chosen server: that it is paused, or until when it is paid. */
function plan() {
  if (dicServer?.paused) return make("div", { class: "lost", role: "status" }, icon("clock"), make("div", {}, make("span", {}, "This server is paused."), " ", make("span", {}, dicServer.paused)));
  return null;
}

/** Says to one of the owner's people whose view this is, and leads back. */
function looking() {
  if (!dicMe.looking) return null;
  const end = async () => {
    await post("/api/look/end", {}, "");
    location.hash = "customers";
    await objSite.renew();
    objNews.turn();
  };
  return make("div", { class: "lost looking", role: "status" }, icon("eye"), make("span", {}, `You see what ${dicMe.name} sees.`), button("Back to your view", end));
}

/** One entry of the list of pages. In the bar of a phone its picture stands without the colored tile. */
function entry(strId, strWords, strIcon, blnPlain = false) {
  return make("a", { href: `#${strId}`, "data-page": strId }, blnPlain ? icon(strIcon) : make("span", { class: "tile" }, icon(strIcon)), make("span", { class: "label" }, blnPlain ? strWords.split(" ")[0] : strWords));
}

/** Draws the list of pages, for this person. */
function frame() {
  const lstPages = dicMe.pages.map((strId) => entry(strId, ...PAGES[strId]));
  const lstPlugins = dicMe.plugins.map((dicOne) => entry(`plug-in-${dicOne.id}`, dicOne.name, dicOne.icon));
  const elmMe = dicMe.looking ? make("span", {}) : entry("account", dicMe.name, "user");
  if (dicServer?.until && !dicMe.looking) elmMe.querySelector(".label").append(make("small", { class: "soft" }, `Paid until ${date(dicServer.until)}`));
  else if (!dicMe.looking) elmMe.append(make("small", { class: "soft" }, dicMe.role));
  const elmLost = make("div", { class: "lost", role: "status", hidden: true }, icon("wifi"), "The connection is gone. Trying again.");
  const lstBottom = [...dicMe.pages.slice(0, ON_PHONE).map((strId) => entry(strId, ...PAGES[strId], true)), entry("more", "More", "ellipsis", true)];
  document.documentElement.dataset.whole = dicMe.whole;
  document.body.replaceChildren(
    make("a", { class: "skip", href: "#page", onclick: (objEvent) => (objEvent.preventDefault(), document.querySelector("main").focus()) }, "Skip to content"),
    make("nav", { class: "side", "aria-label": "Pages" }, home(), make("div", { class: "pages" }, ...lstPages, lstPlugins.length ? make("h3", {}, "Plug-ins") : null, ...lstPlugins), elmMe),
    make("main", { tabindex: "-1" }, make("div", { class: "chooser" }, home(true)), looking(), plan(), elmLost, make("div", { class: "page" })),
    make("nav", { class: "bottom", "aria-label": "Pages" }, ...lstBottom),
  );
  if (dicMe.whole) (objBackdrop ??= new Backdrop(dicMe)).place();
  let intLost = 0;
  objNews.on("link", (blnThere) => {
    clearTimeout(intLost);
    // A blink of a second is not worth a message.
    if (blnThere) elmLost.hidden = true;
    else intLost = setTimeout(() => (elmLost.hidden = false), 3000);
  });
}

/** What stands on a page that does not work now. A page that moved to the commercial license says so until it is closed. */
function closed(elmPage, strPage, dicWhy) {
  const strKept = `palworld-read-${strPage}`;
  let blnRead = !dicWhy.first;
  try {
    blnRead ||= localStorage.getItem(strKept) === dicWhy.first;
  } catch {
    /* A browser that keeps nothing says it again next time. */
  }
  const close = () => {
    try {
      localStorage.setItem(strKept, dicWhy.first);
    } catch {
      /* Then it is closed until the page is opened again. */
    }
    closed(elmPage, strPage, { now: dicWhy.now, first: "" });
    elmPage.querySelector("h1").focus();
  };
  const elmCard = make("div", { class: "empty" }, icon("lock"), make("h3", {}, blnRead ? dicWhy.now : dicWhy.first), blnRead ? null : button("Close", close));
  elmPage.replaceChildren(make("h1", { tabindex: "-1" }, PAGES[strPage][0]), make("div", { class: "card", role: "status" }, elmCard));
}

/** On a phone, every page that has no place in the bar. */
function more(elmPage) {
  const lstRest = dicMe.pages.slice(ON_PHONE).map((strId) => entry(strId, ...PAGES[strId]));
  const lstPlugins = dicMe.plugins.map((dicOne) => entry(`plug-in-${dicOne.id}`, dicOne.name, dicOne.icon));
  elmPage.append(make("h1", {}, "More"), make("div", { class: "card pages" }, ...lstRest, ...lstPlugins, dicMe.looking ? null : entry("account", "Your account", "user")));
}

/** Opens the page the address names. */
async function show() {
  if (!dicMe) return;
  const strWanted = location.hash.slice(1).split("/")[0];
  const lstMay = [...dicMe.pages, ...dicMe.plugins.map((dicOne) => `plug-in-${dicOne.id}`), "account", "more"];
  const strPage = dicMe.needs_two_step ? "account" : lstMay.includes(strWanted) ? strWanted : (dicMe.pages[0] ?? "account");
  fncLeave?.();
  fncLeave = null;
  objSite.unsaved = null;
  const elmPage = make("div", { class: "page", "data-page": strPage });
  document.querySelector("main .page").replaceWith(elmPage);
  document.querySelector("main").scrollTop = 0;
  for (const elmEntry of document.querySelectorAll("nav a[data-page]")) {
    const blnMore = elmEntry.dataset.page === "more" && !dicMe.pages.slice(0, ON_PHONE).includes(strPage);
    if (elmEntry.dataset.page === strPage || blnMore) elmEntry.setAttribute("aria-current", "page");
    else elmEntry.removeAttribute("aria-current");
  }
  if (strPage === "more") {
    more(elmPage);
    return;
  }
  const dicPlugin = dicMe.plugins.find((dicOne) => strPage === `plug-in-${dicOne.id}`);
  document.title = `${dicPlugin?.name || shown(PAGES[strPage][0])}, ${dicHello.title}`;
  const dicWhy = (dicServer?.closed ?? dicMe.closed)[strPage];
  if (dicWhy) {
    closed(elmPage, strPage, dicWhy);
    return;
  }
  try {
    const objPage = await import(dicPlugin ? "/site/pages/plugin.js" : `/site/pages/${strPage}.js`);
    // Somebody may have gone on to another page while this one was fetched.
    if (elmPage.isConnected) fncLeave = (await objPage.show(elmPage, objSite, dicPlugin)) || null;
  } catch (objError) {
    if (objError.quiet) return;
    elmPage.replaceChildren(make("h1", {}, dicPlugin?.name || PAGES[strPage][0]), make("div", { class: "card" }, make("div", { class: "empty" }, icon("circle-alert"), make("h3", {}, "This page could not open"), make("p", { class: "soft" }, objError.message), button("Try again", show))));
  }
}

/** Opens the site for whoever is signed in. */
async function inside() {
  await meet();
  frame();
  objNews.open(false);
  await show();
  if (dicMe.license) await (await import("/site/pages/license.js")).remind(dicMe.license);
}

/* Begin */

// Why somebody who came back from the company's sign-in page is not in.
const NOT_IN = {
  failed: "The company sign-in did not work. Try again.",
  unknown: "This account has no access here. Ask whoever looks after this site.",
  taken: "Your name already has an account here. Sign in with its password, then connect the two under your account.",
};

async function begin() {
  const strInvite = location.hash.startsWith("#invite=") ? location.hash.slice(8) : "";
  // The app opened the browser: the key, and then the page to show.
  const [strKey, strPage] = location.hash.startsWith("#here=") ? location.hash.slice(6).split("/") : [];
  const strOrder = new URLSearchParams(location.search).get("order");
  const strNotIn = location.hash.startsWith("#company=") ? NOT_IN[location.hash.slice(9)] ?? NOT_IN.failed : "";
  // The secret does not stay in the address or in the history.
  if (strInvite || strKey || strOrder || strNotIn) history.replaceState(null, "", strPage ? `${location.pathname}#${strPage}` : location.pathname);
  await learn();
  if (strKey) await post("/api/here", { key: strKey }).catch(() => {});
  if (strPage === "maker") {
    location.replace("/control/maker");
    return;
  }
  try {
    dicHello = await get("/api/hello");
  } catch (objError) {
    document.body.replaceChildren(make("main", { class: "outside" }, make("div", { class: "card door" }, make("h1", {}, "Not now"), make("p", { class: "soft" }, objError.message), button("Try again", begin, "primary"))));
    return;
  }
  if (strInvite) await invitation(strInvite);
  else if (strOrder) await bought(strOrder);
  else if (dicHello.signed) await inside().then(() => strNotIn && say(strNotIn)).catch(() => signIn());
  else signIn(strNotIn);
}

/** Says which system this is and how its lists look, so that the style sheet can follow it. */
function dress() {
  const dicRoot = document.documentElement.dataset;
  const strAgent = navigator.userAgent;
  const lstSystems = [[/iPhone|iPad/, "ios"], [/Android/, "android"], [/Macintosh/, navigator.maxTouchPoints > 1 ? "ios" : "mac"], [/Windows/, "windows"], [/./, "gnome"]];
  dicRoot.os = lstSystems.find(([rgxSystem]) => rgxSystem.test(strAgent))?.[1] ?? "gnome";
  for (const strOne of ["mark", "icons"]) dicRoot[strOne] = getComputedStyle(document.documentElement).getPropertyValue(`--${strOne}`).trim();
}
dress();

/** Gives the bar of the browser the color of the window behind the page, in light and in dark. */
function tint() {
  const strWindow = getComputedStyle(document.documentElement).getPropertyValue("--window").trim();
  if (strWindow) document.querySelector("meta[name=theme-color]").content = strWindow;
}
tint();
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", tint);

objNews.on("state", (dicState) => objBackdrop?.follow(dicState));
whenSignedOut(() => {
  if (!dicMe) return;
  signIn("You were signed out.");
});
addEventListener("hashchange", async (objEvent) => {
  // A question belongs to the page it was asked on. Leaving with the browser's own button answers it with Cancel.
  for (const elmDialog of document.querySelectorAll("dialog[open]")) elmDialog.requestClose?.();
  if (location.hash.startsWith("#invite=") || location.hash.startsWith("#here=")) {
    begin();
  } else if (!objSite.unsaved?.() || (await sure("Leave without saving?", "What you changed on this page is lost.", "Leave", true))) {
    show();
  } else {
    history.replaceState(null, "", objEvent.oldURL);
  }
});
addEventListener("beforeunload", (objEvent) => objSite.unsaved?.() && objEvent.preventDefault());
// A phone cuts the connection when the site is in the background. It is opened again when somebody looks.
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && dicMe && objNews.objSource?.readyState !== 1) objNews.open();
});
addEventListener("unhandledrejection", (objEvent) => {
  if (!objEvent.reason?.quiet) say(objEvent.reason?.message || "That did not work.", true);
});

/** The loading screen goes once there is something to see. The first time, the halves of its logo may meet before. */
function opened() {
  let blnSeen = false;
  try {
    blnSeen = sessionStorage.getItem("palworld-opened") === "1";
    sessionStorage.setItem("palworld-opened", "1");
  } catch {
    /* A browser that keeps nothing shows all of it each time. */
  }
  elmOpening.addEventListener("transitionend", () => elmOpening.remove());
  setTimeout(() => elmOpening.classList.add("gone"), blnSeen ? 0 : Math.max(0, 900 - performance.now()));
}
begin().finally(opened);
