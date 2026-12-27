/* What happened, and who asked for it. */

import { button, card, empty, make } from "/site/dom.js";
import { get } from "/site/link.js";
import { when } from "/site/words.js";

export async function show(elmPage, objSite) {
  const elmFind = make("input", { type: "search", class: "field", placeholder: "Find an event or a name", "aria-label": "Find an event" });
  const elmList = make("div", {});
  const elmMore = button("Show older ones", () => read(false));
  let lstShown = [];
  let intAsked = 0;

  /** One event. */
  const row = (dicOne) =>
    make(
      "div",
      { class: "line" },
      make("div", { class: "words" }, make("span", { class: `pill ${dicOne.level}` }, dicOne.title), dicOne.detail ? make("small", { class: "soft" }, dicOne.detail) : null, dicOne.by ? make("small", { class: "soft" }, `Asked for by ${dicOne.by}`) : null),
      make("small", { class: "soft number" }, when(dicOne.at)),
    );

  /** Reads the newest events again, or older ones after them. */
  async function read(blnNew = true) {
    const intMine = (intAsked += 1);
    const dicAsk = new URLSearchParams({ find: elmFind.value.trim() });
    if (!blnNew && lstShown.length) dicAsk.set("before", lstShown.at(-1).at);
    const lstFound = await get(`/api/events?${dicAsk}`);
    // While somebody types, an earlier answer can arrive after a later one.
    if (intMine !== intAsked) return;
    lstShown = blnNew ? lstFound : [...lstShown, ...lstFound];
    elmList.replaceChildren(...(lstShown.length ? lstShown.map(row) : [empty("bell", elmFind.value ? "No event fits" : "Nothing happened yet")]));
    elmMore.hidden = lstFound.length < 200;
  }

  let intWait = 0;
  elmFind.addEventListener("input", () => {
    clearTimeout(intWait);
    intWait = setTimeout(() => read(), 250);
  });
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Events")), elmFind, card("", "", elmList, make("div", { class: "foot" }, elmMore)));
  await read();
  return objSite.news.on("event", (dicNew) => {
    if (elmFind.value) return;
    if (!lstShown.length) elmList.replaceChildren();
    lstShown.unshift(dicNew);
    elmList.prepend(row(dicNew));
  });
}
