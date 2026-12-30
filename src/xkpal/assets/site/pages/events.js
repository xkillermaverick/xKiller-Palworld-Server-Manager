/* What happened, and who asked for it. */

import { button, card, empty, icon, make } from "/site/dom.js";
import { get } from "/site/link.js";
import { day, hour } from "/site/words.js";

export async function show(elmPage, objSite) {
  const elmFind = make("input", { type: "search", class: "field", placeholder: "Search events", "aria-label": "Search events" });
  const elmList = make("div", {});
  const elmMore = button("Show more", () => read(false));
  let lstShown = [];
  let intAsked = 0;

  /** The picture of a message to everybody: one from its sender, or an icon with a color. */
  function picture(strPicture) {
    if (/^[0-9a-f]{64}$/.test(strPicture)) return make("img", { class: "greeting", src: `/greeting/${strPicture}`, alt: "" });
    const [strIcon, strShade] = (strPicture || "megaphone:blue").split(":");
    return make("span", { class: `tile greeting ${strShade}` }, icon(strIcon));
  }

  /** One event. */
  const row = (dicOne) =>
    make(
      "div",
      { class: "line" },
      dicOne.kind === "greeting" ? picture(dicOne.picture) : null,
      make("div", { class: "words" }, make("span", { class: `pill ${dicOne.level}` }, dicOne.title), dicOne.detail ? make("small", { class: "soft" }, dicOne.detail) : null, dicOne.by ? make("small", { class: "soft" }, `Requested by ${dicOne.by}`) : null),
      make("small", { class: "soft number" }, hour(dicOne.at)),
    );

  /** All events, with the name of the day above the events of each day. */
  function draw() {
    if (!lstShown.length) return elmList.replaceChildren(empty("bell", elmFind.value ? "No matches" : "No events yet"));
    const lstRows = [];
    let strDay = "";
    for (const dicOne of lstShown) {
      if (day(dicOne.at) !== strDay) lstRows.push(make("h2", { class: "day", translate: "no" }, (strDay = day(dicOne.at))));
      lstRows.push(row(dicOne));
    }
    return elmList.replaceChildren(...lstRows);
  }

  /** Reads the newest events again, or older ones after them. */
  async function read(blnNew = true) {
    const intMine = (intAsked += 1);
    const dicAsk = new URLSearchParams({ find: elmFind.value.trim() });
    if (!blnNew && lstShown.length) dicAsk.set("before", lstShown.at(-1).at);
    const lstFound = await get(`/api/events?${dicAsk}`);
    // While somebody types, an earlier answer can arrive after a later one.
    if (intMine !== intAsked) return;
    lstShown = blnNew ? lstFound : [...lstShown, ...lstFound];
    draw();
    elmMore.hidden = lstFound.length < 200;
  }

  /** Saves what is shown as a text file. */
  async function keep() {
    const dicSaid = await get(`/api/events/text?${new URLSearchParams({ find: elmFind.value.trim() })}`);
    const strUrl = URL.createObjectURL(new Blob([dicSaid.text], { type: "text/plain;charset=utf-8" }));
    make("a", { href: strUrl, download: "Palworld events.txt" }).click();
    URL.revokeObjectURL(strUrl);
  }

  let intWait = 0;
  elmFind.addEventListener("input", () => {
    clearTimeout(intWait);
    intWait = setTimeout(() => read(), 250);
  });
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Events"), button("Save as text", keep)), elmFind, card("", "", elmList, make("div", { class: "foot" }, elmMore)));
  await read();
  return objSite.news.on("event", (dicNew) => {
    if (elmFind.value) return;
    lstShown.unshift(dicNew);
    draw();
  });
}
