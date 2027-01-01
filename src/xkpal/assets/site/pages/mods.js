/* The mods of the server: what is there, more of them from the websites the owner turned on, and a page for each.
 *
 * The address says which of the three is open: #mods, #mods/find, or #mods/nexus/1204. So the way back of the browser works.
 */

import { button, card, choice, empty, line, make, picture, say, sure, table, tabs, toggle } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { cover, show as showMod } from "/site/pages/modpage.js";
import { picker, upload } from "/site/pages/sending.js";
import { number } from "/site/words.js";

const RESTARTS = "A running server restarts once to load it. It comes from its authors' GitHub page.";
// The last search, so that the way back from the page of a mod leads to the same place in it.
let dicLast = { server: null, source: "", sort: "likes", words: "", pages: 0, total: 0, mods: [], top: 0 };

const where = (strSource, strId) => `#mods/${encodeURIComponent(strSource)}/${encodeURIComponent(strId)}`;

/** What is on the server. */
async function installed(elmPage, elmBody) {
  const elmSending = make("div", { class: "page" });
  const elmAll = make("div", { class: "page" });
  elmBody.append(elmSending, elmAll);

  const change = async (strPath, dicWhat) => {
    say((await post(strPath, dicWhat)).said);
    await read();
  };

  /** One mod with what can be done to it. One from a website leads to its page. */
  function row(dicOne) {
    const uninstall = async () => (await sure(`Uninstall ${dicOne.name}?`, "Its files are deleted from the server. A running server restarts once.", "Uninstall", true)) && change("/api/mods/remove", { id: dicOne.id });
    const elmName = dicOne.at ? make("a", { href: where(...dicOne.at), translate: "no" }, dicOne.name) : make("span", { translate: "no" }, dicOne.name);
    return [
      make("div", { class: "words" }, elmName, make("small", { class: "soft" }, [dicOne.version, dicOne.author && `by ${dicOne.author}`].filter(Boolean).join(" ")), dicOne.newer !== null && dicOne.newer !== undefined ? make("small", { class: "pill info" }, dicOne.newer ? `Version ${dicOne.newer} is out.` : "A newer version is out.") : null),
      dicOne.kind,
      dicOne.ready ? "" : "Not made for servers",
      make("div", { class: "controls" }, dicOne.switch ? toggle(dicOne.on, dicOne.name, (blnOn) => change("/api/mods/switch", { id: dicOne.id, on: blnOn })) : null, dicOne.fixed ? null : picture("trash-2", `Uninstall ${dicOne.name}`, uninstall, "bad")),
    ];
  }

  /** Installs a loader after asking. */
  async function load(dicOne) {
    if (!(await sure(`Install ${dicOne.name}?`, RESTARTS, "Install"))) return;
    say((await post("/api/mods/addons", { ids: [dicOne.id] })).said);
  }

  async function read() {
    const [dicAll, lstAddons] = await Promise.all([get("/api/mods"), get("/api/mods/addons")]);
    elmAll.replaceChildren(
      card("", "", line("Load mods", "After the next restart.", toggle(dicAll.allowed, "Load mods", (blnOn) => change("/api/mods/switch", { on: blnOn })))),
      card("", "", dicAll.mods.length ? table(["Mod", "Type", "Note", ""], dicAll.mods.map(row)) : empty("puzzle", "No mods yet")),
      card("Loaders", "", ...lstAddons.filter((dicOne) => dicOne.fits || dicOne.version).map((dicOne) => line(dicOne.name, dicOne.text, dicOne.version ? make("span", { class: "soft" }, dicOne.version) : button("Install", () => load(dicOne))))),
    );
  }

  const lstPicker = picker(elmPage, "Add mod", ".zip,.7z,.rar,.pak", (lstFiles) => upload(elmSending, lstFiles, (strName) => `/api/mods/upload?name=${encodeURIComponent(strName)}`, read));
  elmPage.querySelector(".top").append(...lstPicker);
  await read();
}

/** One mod in the results. All of it leads to its page. */
function result(strSource, dicOne) {
  const strFacts = [dicOne.author && `by ${dicOne.author}`, dicOne.downloads ? `${number(dicOne.downloads)} downloads` : ""].filter(Boolean).join(", ");
  return make(
    "a",
    { class: "mod", href: where(strSource, dicOne.id) },
    cover(strSource, dicOne.id, dicOne.picture),
    make("span", { class: "words" }, make("strong", { translate: "no" }, dicOne.name), make("small", { class: "soft" }, strFacts), make("span", { class: "about", translate: "no" }, dicOne.text), dicOne.here ? make("small", { class: "pill good" }, "Installed") : null),
  );
}

/** Looking for more. */
async function finding(elmBody, dicFirst) {
  const elmWords = make("input", { class: "field", type: "search", maxlength: 100, placeholder: "Search mods", "aria-label": "Search mods", value: dicLast.words });
  const elmList = make("div", { class: "mods" });
  const elmMore = make("div", { class: "foot" });
  if (!dicFirst.sources.some((dicOne) => dicOne.id === dicLast.source)) dicLast = { ...dicLast, source: dicFirst.sources[0].id, pages: 0, mods: [] };

  const draw = (lstMods) => {
    elmList.append(...lstMods.map((dicOne) => result(dicLast.source, dicOne)));
    elmMore.replaceChildren(...(dicLast.pages * 24 < dicLast.total ? [button("Show more", () => search(true))] : []));
  };

  async function search(blnMore = false) {
    if (!blnMore) Object.assign(dicLast, { words: elmWords.value.trim(), pages: 0, mods: [] });
    const dicAll = await get(`/api/mods/find?${new URLSearchParams({ source: dicLast.source, sort: dicLast.sort, words: dicLast.words, page: dicLast.pages })}`);
    dicLast.pages += 1;
    dicLast.total = dicAll.mods.length ? dicAll.total : 0;
    dicLast.mods.push(...dicAll.mods);
    if (!blnMore) elmList.replaceChildren(...(dicAll.mods.length ? [] : [empty("puzzle", "Nothing found")]));
    draw(dicAll.mods);
  }

  const elmGo = button("Search", () => search(), "primary");
  elmWords.addEventListener("keydown", (objEvent) => objEvent.key === "Enter" && !objEvent.isComposing && elmGo.click());
  const elmSource = choice(dicFirst.sources.map((dicOne) => [dicOne.id, dicOne.name, "no"]), dicLast.source, "Website", (strNew) => ((dicLast.source = strNew), search()));
  elmSource.hidden = dicFirst.sources.length < 2;
  const elmSort = choice(dicFirst.sorts, dicLast.sort, "Sort", (strNew) => ((dicLast.sort = strNew), search()));
  elmBody.append(card("", "", make("div", { class: "said-by finder" }, elmWords, elmGo), make("div", { class: "said-by" }, elmSource, elmSort)), elmList, elmMore);
  if (!dicLast.mods.length) return search();
  draw(dicLast.mods);
  document.querySelector("main").scrollTop = dicLast.top;
  return null;
}

export async function show(elmPage, objSite) {
  const [, strFirst = "", strId = ""] = location.hash.slice(1).split("/").map(decodeURIComponent);
  // Another server has other mods.
  if (dicLast.server !== objSite.server) Object.assign(dicLast, { server: objSite.server, pages: 0, mods: [] });
  if (strId) return showMod(elmPage, objSite, strFirst, strId, dicLast.mods.length ? "#mods/find" : "#mods");

  const elmBody = make("div", { class: "page" });
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Mods")), elmBody);
  const dicFirst = await get("/api/mods/find");
  const blnFind = strFirst === "find" && dicFirst.sources.length > 0;
  if (dicFirst.sources.length) elmBody.before(tabs([["", "Installed"], ["/find", "Find"]], blnFind ? "/find" : "", (strTab) => objSite.go(`mods${strTab}`)));
  if (!blnFind) return installed(elmPage, elmBody);
  await finding(elmBody, dicFirst);
  const elmMain = document.querySelector("main");
  const keep = () => elmPage.isConnected && (dicLast.top = elmMain.scrollTop);
  elmMain.addEventListener("scroll", keep, { passive: true });
  return () => elmMain.removeEventListener("scroll", keep);
}
