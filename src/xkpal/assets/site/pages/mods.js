/* The mods of the server: what is there, and more of them from the websites the owner turned on. */

import { button, card, choice, empty, line, make, open, picture, say, sure, table, tabs, toggle } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { picker, upload } from "/site/pages/sending.js";
import { ago, date, number, size } from "/site/words.js";

const RESTARTS = "A running server restarts once to load it. It comes from its authors' GitHub page.";

export async function show(elmPage) {
  const [elmBody, elmFind] = [make("div", { class: "page" }), make("div", { class: "page", hidden: true })];
  const elmSending = make("div", { class: "page" });

  const change = async (strPath, dicWhat) => {
    say((await post(strPath, dicWhat)).said);
    await read();
  };

  /** One mod with what can be done to it. */
  function row(dicOne) {
    const remove = async () => (await sure(`Remove ${dicOne.name}?`, "Its files are deleted from the server.", "Remove", true)) && change("/api/mods/remove", { id: dicOne.id });
    return [
      make("div", { class: "words" }, make("span", { translate: "no" }, dicOne.name), make("small", { class: "soft" }, [dicOne.version, dicOne.author && `by ${dicOne.author}`].filter(Boolean).join(" "))),
      dicOne.kind,
      dicOne.ready ? "" : "Not made for servers",
      make("div", { class: "controls" }, dicOne.switch ? toggle(dicOne.on, dicOne.name, (blnOn) => change("/api/mods/switch", { id: dicOne.id, on: blnOn })) : null, dicOne.fixed ? null : picture("trash-2", `Remove ${dicOne.name}`, remove, "bad")),
    ];
  }

  /** Installs loaders after asking. */
  async function load(lstAddons) {
    const strNames = lstAddons.map((dicOne) => dicOne.name).join(", ");
    if (!(await sure(`Install ${strNames}?`, RESTARTS, "Install"))) return false;
    say((await post("/api/mods/addons", { ids: lstAddons.map((dicOne) => dicOne.id) })).said);
    return true;
  }

  async function read() {
    const [dicAll, lstAddons] = await Promise.all([get("/api/mods"), get("/api/mods/addons")]);
    elmBody.replaceChildren(
      card("", "", line("Load mods", "After the next restart.", toggle(dicAll.allowed, "Load mods", (blnOn) => change("/api/mods/switch", { on: blnOn })))),
      card("", "", dicAll.mods.length ? table(["Mod", "Type", "Note", ""], dicAll.mods.map(row)) : empty("puzzle", "No mods yet")),
      card("Loaders", "", ...lstAddons.filter((dicOne) => dicOne.fits || dicOne.version).map((dicOne) => line(dicOne.name, dicOne.text, dicOne.version ? make("span", { class: "soft" }, dicOne.version) : button("Install", () => load([dicOne]))))),
    );
  }

  /* Finding more */

  /** The page of one mod, in a window of its own. */
  async function look(strSource, dicMod) {
    const dicAll = await get(`/api/mods/page?source=${encodeURIComponent(strSource)}&id=${encodeURIComponent(dicMod.id)}`);
    await open(dicAll.name, (close) => {
      const blnLoaders = dicAll.missing.length > 0;
      const files = dicAll.files.map((dicFile) => {
        const take = async () => {
          if (dicAll.here && !(await sure(`Update ${dicAll.name}?`, "The server restarts. The old version is kept.", "Update"))) return;
          say((await post("/api/mods/get", { source: strSource, id: dicMod.id, file: dicFile.id })).said);
          close();
        };
        const elmGet = dicFile.here
          ? make("span", { class: "soft" }, "Installed")
          : dicFile.no
            ? null
            : dicFile.direct
              ? button("Get", take)
              : make("a", { class: "button", href: dicFile.page, target: "_blank", rel: "noopener noreferrer" }, "Open website");
        if (elmGet?.tagName === "BUTTON") elmGet.disabled = blnLoaders;
        const strFacts = [dicFile.version, dicFile.size ? size(dicFile.size) : "", dicFile.at ? date(dicFile.at) : ""].filter(Boolean).join(", ");
        return line(dicFile.name, dicFile.no || strFacts, elmGet);
      });
      const lstCan = dicAll.missing.filter((dicOne) => dicOne.fits);
      return [
        make("p", { class: "soft" }, dicAll.author ? `by ${dicAll.author}` : ""),
        make("p", { class: `pill ${dicAll.good ? "good" : dicAll.bad ? "warning" : ""}` }, dicAll.fit),
        blnLoaders ? line(`It needs ${dicAll.missing.map((dicOne) => dicOne.name).join(", ")}.`, "", lstCan.length === dicAll.missing.length ? button("Install", async () => (await load(lstCan)) && close()) : null) : null,
        ...files,
        dicAll.files.some((dicFile) => !dicFile.direct && !dicFile.no) ? make("p", { class: "soft" }, "This website only gives its files to people who are signed in there. Download it, then press Add mod.") : null,
        ...dicAll.needs.map(([strName, strNote]) => line(strName, strNote || "It needs this as well.")),
        dicAll.text ? make("details", { class: "about-mod" }, make("summary", {}, "Description"), make("p", { class: "soft", translate: "no" }, dicAll.text)) : null,
        make("div", { class: "foot" }, dicAll.page ? make("a", { class: "button", href: dicAll.page, target: "_blank", rel: "noopener noreferrer" }, "Open page") : null, button("Close", () => close())),
      ].filter(Boolean);
    });
    await read();
  }

  /** The search. */
  function finder(dicFirst) {
    const elmWords = make("input", { class: "field", type: "search", maxlength: 100, placeholder: "Search mods", "aria-label": "Search mods" });
    const elmList = make("div", { class: "page" });
    let [strSource, strSort, intPage] = [dicFirst.sources[0].id, "likes", 0];
    async function search(blnMore = false) {
      intPage = blnMore ? intPage + 1 : 0;
      const strAsk = new URLSearchParams({ source: strSource, sort: strSort, words: elmWords.value.trim(), page: intPage });
      const dicAll = await get(`/api/mods/find?${strAsk}`);
      const lstRows = dicAll.mods.map((dicOne) =>
        line(
          dicOne.name,
          [dicOne.text, [dicOne.author && `by ${dicOne.author}`, dicOne.downloads ? `${number(dicOne.downloads)} downloads` : "", dicOne.updated ? ago(dicOne.updated) : ""].filter(Boolean).join(", ")].filter(Boolean).join(" · "),
          dicOne.here ? make("span", { class: "pill good" }, "Installed") : null,
          button("Open", () => look(strSource, dicOne)),
        ),
      );
      if (!blnMore) elmList.replaceChildren(card("", "", ...(lstRows.length ? lstRows : [empty("puzzle", "Nothing found")])));
      else elmList.querySelector(".card").append(...lstRows);
      elmList.querySelector(".foot")?.remove();
      if ((intPage + 1) * 24 < dicAll.total && lstRows.length) elmList.querySelector(".card").append(make("div", { class: "foot" }, button("Show more", () => search(true))));
    }
    elmWords.addEventListener("keydown", (objEvent) => objEvent.key === "Enter" && !objEvent.isComposing && elmGo.click());
    const elmGo = button("Search", () => search(), "primary");
    const elmSource = choice(dicFirst.sources.map((dicOne) => [dicOne.id, dicOne.name, "no"]), strSource, "Website", (strNew) => ((strSource = strNew), search()));
    elmSource.hidden = dicFirst.sources.length < 2;
    elmFind.replaceChildren(card("", "", make("div", { class: "said-by" }, elmWords, elmGo), make("div", { class: "said-by" }, elmSource, choice(dicFirst.sorts, strSort, "Sort", (strNew) => ((strSort = strNew), search())))), elmList);
    return search();
  }

  const lstPicker = picker(elmPage, "Add mod", ".zip,.7z,.rar,.pak", (lstFiles) => upload(elmSending, lstFiles, (strName) => `/api/mods/upload?name=${encodeURIComponent(strName)}`, read));
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Mods"), ...lstPicker), elmSending, elmBody, elmFind);
  const [dicFirst] = await Promise.all([get("/api/mods/find"), read()]);
  if (!dicFirst.sources.length) return;
  let blnSearched = false;
  const elmTabs = tabs([["here", "Installed"], ["find", "Find"]], "here", async (strTab) => {
    [elmBody.hidden, elmFind.hidden] = [strTab !== "here", strTab !== "find"];
    if (strTab === "find" && !blnSearched) {
      blnSearched = true;
      await finder(dicFirst);
    }
  });
  elmSending.before(elmTabs);
}
