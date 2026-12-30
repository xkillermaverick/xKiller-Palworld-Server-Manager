/* Breeding: which parents a Pal needs, the shortest way to it from the Pals somebody has, and what two Pals can have.
 *
 * The app works it out; this only asks and shows. Nothing is changed here.
 */

import { button, choice, line, make, tabs } from "/site/dom.js";
import { get } from "/site/link.js";
import { badge, elements, pickPal } from "/site/pages/palsheet.js";
import { shown } from "/site/speech.js";
import { count } from "/site/words.js";

const AT_ONCE = 100; // So many lines are shown before a button brings the next ones.

/** Everything under the title. `lstPeople` are the players and bases of the open world. */
export function breeding(dicLists, lstPeople) {
  const dicPals = new Map(dicLists.pals.map((dicOne) => [dicOne.id.toLowerCase(), dicOne]));
  const dicAsked = { to: null, one: null, other: null, who: "" };
  let strPart = "to";
  const elmBody = make("div", { class: "shelves" });

  const kind = (strId) => dicPals.get(strId.toLowerCase()) ?? { id: strId, name: strId, elements: [] };
  const both = ([strOne, strOther]) => `${kind(strOne).name} + ${kind(strOther).name}`;
  const female = ([strOne, , , blnFemale]) => (blnFemale ? shown(`Female: ${kind(strOne).name}`) : "");

  /** One line: a Pal's badge, what is said about it, and a word at the end. */
  function row(strId, strName, strText, strSide = "") {
    return make("div", { class: "offer still", role: "listitem" },
      badge(elements(dicLists, kind(strId).elements)),
      make("span", { class: "words" }, make("strong", { translate: "no" }, strName), strText ? make("small", { class: "soft", translate: "no" }, strText) : null),
      strSide ? make("small", { class: "soft" }, strSide) : null);
  }

  /** A heading with lines under it. */
  const shelf = (strTitle, strText, ...lstInside) => make("section", { class: "shelf" }, make("header", {}, make("h2", {}, strTitle), strText ? make("small", { class: "soft" }, strText) : null), ...lstInside);

  /** A button that shows the chosen Pal, and asks for another one. */
  function chooser(strField) {
    return button(dicAsked[strField] ? shown(dicAsked[strField].name) : "Choose", async () => {
      const dicChosen = await pickPal(dicLists, "Choose a Pal", "Choose");
      if (dicChosen) dicAsked[strField] = kind(dicChosen.id);
      await draw();
    });
  }

  /** The eggs one after the other, or why there are none. */
  function way(lstWay) {
    const strText = !lstWay ? "These Pals do not lead there." : lstWay.length ? count(lstWay.length, "egg") : "That Pal is already there.";
    return shelf("Shortest way", strText, make("div", { role: "list" }, ...(lstWay ?? []).map((lstPair) => row(lstPair[2], kind(lstPair[2]).name, [both(lstPair), female(lstPair)].filter(Boolean).join(", ")))));
  }

  /** Every pair a Pal comes from, with a field to search in. */
  function parents(lstParents) {
    const elmList = make("div", { role: "list" });
    const elmFind = make("input", { class: "field", type: "search", placeholder: "Search Pals", "aria-label": "Search Pals", autocomplete: "off", spellcheck: "false" });
    const btnMore = button("Show more", () => more());
    let lstFound = lstParents;
    const more = () => {
      const intFrom = elmList.children.length;
      elmList.append(...lstFound.slice(intFrom, intFrom + AT_ONCE).map((lstPair) => row(lstPair[0], both(lstPair), female(lstPair), lstPair[4] === 2 ? "Both there" : "")));
      btnMore.hidden = elmList.children.length >= lstFound.length;
    };
    elmFind.addEventListener("input", () => {
      const lstWords = elmFind.value.toLocaleLowerCase().split(/\s+/).filter(Boolean);
      lstFound = lstParents.filter((lstPair) => lstWords.every((strWord) => both(lstPair).toLocaleLowerCase().includes(strWord)));
      elmList.replaceChildren();
      more();
    });
    more();
    return shelf("Parents", "", ...(lstParents.length > 8 ? [elmFind] : []), elmList, btnMore);
  }

  /** Asks the app, and shows what it says. */
  async function draw() {
    const lstCards = [];
    if (strPart === "to") {
      const lstWho = [["", "Everybody"], ...lstPeople.filter((dicOne) => dicOne.kind === "player").map((dicOne) => [dicOne.id, dicOne.name, "no"])];
      const elmWho = choice(lstWho, dicAsked.who, "Whose Pals", (strNew) => ((dicAsked.who = strNew), draw()));
      lstCards.push(make("section", { class: "card" }, line("The Pal", "", chooser("to")), line("Whose Pals", "", elmWho)));
      if (dicAsked.to) {
        const dicSaid = await get(`/api/worldtools/breeding?to=${encodeURIComponent(dicAsked.to.id)}&who=${encodeURIComponent(dicAsked.who)}`);
        lstCards.push(way(dicSaid.way), parents(dicSaid.parents));
      }
    } else {
      lstCards.push(make("section", { class: "card" }, line("First parent", "", chooser("one")), line("Second parent", "", chooser("other"))));
      if (dicAsked.one && dicAsked.other) {
        const { children } = await get(`/api/worldtools/breeding?one=${encodeURIComponent(dicAsked.one.id)}&other=${encodeURIComponent(dicAsked.other.id)}`);
        lstCards.push(shelf("What hatches", "", make("div", { role: "list" }, ...children.map((lstPair) => row(lstPair[2], kind(lstPair[2]).name, female(lstPair))))));
      }
    }
    elmBody.replaceChildren(tabs([["to", "One Pal"], ["from", "Two parents"]], strPart, (strNew) => ((strPart = strNew), draw())), ...lstCards);
  }

  draw();
  return elmBody;
}
