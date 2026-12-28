/* The windows of the save editor: a list to search in, and the sheet with everything about a Pal.
 *
 * Nothing is sent while the sheet is open. It collects what was touched in one table, and that is the change. With
 * several Pals chosen, everything nobody touched stays as each of them has it.
 */

import { button, icon, line, make, open, tabs, toggle } from "/site/dom.js";
import { shown } from "/site/speech.js";
import { number } from "/site/words.js";

const NEUTRAL = ["circle", "gray", "Neutral"];
const OTHER_ITEM = ["package", "gray", "Item"];
const RARITY = ["gray", "green", "blue", "purple", "orange"];
/** What can be special about a Pal: its picture, its color and its name. */
export const MARKS = {
  odd: ["circle-alert", "orange", "Unusual"],
  lucky: ["sparkles", "yellow", "Lucky"],
  alpha: ["crown", "red", "Alpha"],
  awake: ["sun", "orange", "Awakened"],
  ill: ["heart", "red", "Not healthy"],
  Female: ["venus", "pink", "Female"],
  Male: ["mars", "blue", "Male"],
};
const TALENTS = [["health", "Health"], ["attack", "Attack"], ["defense", "Defense"]];
const SOULS = [...TALENTS, ["work", "Work speed"]];
const SHOWN_AT_ONCE = 80; // Lines of a list that are made before somebody scrolls.
const LETTERS = 24; // The longest name the game takes.

/** The color of a mark, as a variable of the style sheet. */
export const shade = (strShade) => `var(--${strShade})`;

/** The marks of a Pal's elements. A Pal nobody knows is neutral. */
export function elements(dicLists, lstElements) {
  const lstMarks = lstElements.slice(0, 2).map((strOne) => dicLists.marks.elements[strOne] ?? NEUTRAL);
  return lstMarks.length ? lstMarks : [NEUTRAL];
}

/** A round badge in the colors of its marks, with the picture of the first one. */
export function badge(lstMarks, strLook = "") {
  const elmBadge = make("span", { class: `badge ${strLook}`, "aria-hidden": "true" }, icon(lstMarks[0][0]));
  elmBadge.style.setProperty("--first", shade(lstMarks[0][1]));
  if (lstMarks[1]) elmBadge.style.setProperty("--last", shade(lstMarks[1][1]));
  return elmBadge;
}

/** The picture of an item, in the color for how rare it is. */
export function itemMark(dicLists, dicItem) {
  const [strIcon] = dicLists.marks.items[dicItem.kind] ?? OTHER_ITEM;
  return [strIcon, RARITY[Math.max(0, Math.min(dicItem.rarity, RARITY.length - 1))], ""];
}

/** The picture of a passive skill, in the color for how good it is. */
function passiveMark(dicPassive) {
  const intRank = dicPassive?.rank ?? 1;
  const strShade = intRank < 0 ? "red" : intRank < 2 ? "gray" : intRank < 4 ? "yellow" : "teal";
  return [intRank < 0 ? "arrow-down" : "arrow-up", strShade, ""];
}

/* A list to search in */

/** Asks for one thing from a list. Typing, the arrows and Return are enough.
 *
 * An offer is {id, name, text, side, marks, square, single}. With `blnCount` it also asks how many. Gives {id, count}.
 */
export function pick(strTitle, strAction, lstOffers, strHint, blnCount = false) {
  return open(strTitle, (close) => {
    const lstAll = lstOffers.map((dicOne) => ({ dicOne, strText: [dicOne.name, shown(dicOne.text), shown(dicOne.side)].join(" ").toLocaleLowerCase() }));
    const elmList = make("div", { class: "offers", role: "listbox", "aria-label": strTitle, id: "offers" });
    const elmFind = make("input", { class: "field", type: "search", placeholder: strHint, "aria-label": strHint, autocomplete: "off", spellcheck: "false", role: "combobox", "aria-expanded": "true", "aria-controls": "offers", hidden: lstOffers.length <= 6 });
    const elmCount = make("input", { class: "field number", type: "number", min: 1, max: 999999, value: 1, inputmode: "numeric", "aria-label": "Number" });
    const elmGo = button(strAction, () => done(), "primary");
    let lstFound = lstAll;
    let dicChosen = null;

    /** Closes the window with what is chosen. Nothing chosen is no answer. */
    const done = () => dicChosen && close({ id: dicChosen.id, count: Math.max(1, Math.min(999999, Math.round(elmCount.valueAsNumber) || 1)) });

    /** Chooses one line. */
    function choose(dicOne) {
      dicChosen = dicOne;
      elmGo.disabled = !dicOne;
      for (const elmOne of elmList.children) elmOne.setAttribute("aria-selected", String(elmOne.dicOffer === dicOne));
      const elmNow = [...elmList.children].find((elmOne) => elmOne.dicOffer === dicOne);
      elmNow?.scrollIntoView({ block: "nearest" });
      if (elmNow) elmFind.setAttribute("aria-activedescendant", elmNow.id);
      else elmFind.removeAttribute("aria-activedescendant");
      // A weapon or an armor is always a single one.
      elmCount.disabled = Boolean(dicOne?.single);
      if (dicOne?.single) elmCount.value = 1;
    }

    /** Makes one line. */
    function row({ dicOne }, intAt) {
      const elmMark = dicOne.square ? make("span", { class: "tile large" }, icon(dicOne.marks[0][0])) : badge(dicOne.marks);
      if (dicOne.square) elmMark.style.background = shade(dicOne.marks[0][1]);
      const elmWords = make("span", { class: "words" }, make("strong", dicOne.own ? {} : { translate: "no" }, dicOne.name), dicOne.text ? make("small", { class: "soft" }, dicOne.text) : null);
      const elmRow = make("div", { class: "offer", role: "option", id: `offer-${intAt}`, "aria-selected": "false" }, elmMark, elmWords, dicOne.side ? make("small", { class: "soft" }, dicOne.side) : null);
      elmRow.dicOffer = dicOne;
      elmRow.addEventListener("click", () => choose(dicOne));
      elmRow.addEventListener("dblclick", done);
      return elmRow;
    }

    /** Adds the next lines, so that a list with thousands of items opens at once. */
    function more(intLeast = SHOWN_AT_ONCE) {
      const intFrom = elmList.children.length;
      elmList.append(...lstFound.slice(intFrom, intFrom + intLeast).map((objOne, intAt) => row(objOne, intFrom + intAt)));
    }

    /** Shows only what has every word that was typed. A name that begins with it comes first. */
    function find() {
      const lstWords = elmFind.value.toLocaleLowerCase().split(/\s+/).filter(Boolean);
      const begins = (objOne) => Number(!objOne.dicOne.name.toLocaleLowerCase().startsWith(lstWords[0]));
      lstFound = lstAll.filter(({ strText }) => lstWords.every((strWord) => strText.includes(strWord)));
      if (lstWords.length) lstFound = [...lstFound].sort((objOne, objOther) => begins(objOne) - begins(objOther));
      elmList.replaceChildren();
      more();
      if (!lstFound.length) elmList.append(make("p", { class: "soft none" }, "Nothing was found"));
      choose(lstWords.length ? (lstFound[0]?.dicOne ?? null) : null);
      elmList.scrollTop = 0;
    }

    elmList.addEventListener("scroll", () => elmList.scrollTop + elmList.clientHeight * 2 > elmList.scrollHeight && more());
    elmFind.addEventListener("input", find);
    elmFind.addEventListener("keydown", (objEvent) => {
      const intStep = { ArrowDown: 1, ArrowUp: -1, PageDown: 7, PageUp: -7 }[objEvent.key];
      if (objEvent.key === "Enter") {
        objEvent.preventDefault();
        done();
      } else if (intStep && lstFound.length) {
        objEvent.preventDefault();
        const intAt = lstFound.findIndex(({ dicOne }) => dicOne === dicChosen);
        const intNew = Math.max(0, Math.min(lstFound.length - 1, intAt < 0 ? 0 : intAt + intStep));
        if (intNew >= elmList.children.length) more(intNew + SHOWN_AT_ONCE);
        choose(lstFound[intNew].dicOne);
      }
    });
    elmCount.addEventListener("keydown", (objEvent) => objEvent.key === "Enter" && done());
    find();
    return [elmFind, elmList, blnCount ? line("Number", "", elmCount) : null, make("div", { class: "foot" }, button("Cancel", () => close()), elmGo)].filter(Boolean);
  });
}

/* The lists */

/** Asks for a kind of Pal. */
export function pickPal(dicLists, strTitle, strAction) {
  const lstOffers = dicLists.pals.map((dicOne) => {
    const lstMarks = elements(dicLists, dicOne.elements);
    return { id: dicOne.id, name: dicOne.name, text: lstMarks.map((lstMark) => shown(lstMark[2])).join(", "), side: String(dicOne.number).padStart(3, "0"), marks: lstMarks };
  });
  return pick(strTitle, strAction, lstOffers, "Search Pals");
}

/** Asks for an item, and how many of it. */
export function pickItem(dicLists) {
  const lstOffers = dicLists.items.map((dicOne) => ({
    id: dicOne.id,
    name: dicOne.name,
    text: (dicLists.marks.items[dicOne.kind] ?? OTHER_ITEM)[2],
    side: dicLists.marks.rare[Math.max(0, Math.min(dicOne.rarity, dicLists.marks.rare.length - 1))],
    marks: [itemMark(dicLists, dicOne)],
    square: true,
    single: dicOne.single,
  }));
  return pick("Add an item", "Add", lstOffers, "Search items", true);
}

/** Asks for a passive skill the Pal does not have yet, the best ones first. */
function pickPassive(dicLists, lstHas) {
  const lstOffers = dicLists.passives
    .filter((dicOne) => !lstHas.includes(dicOne.id))
    .sort((dicOne, dicOther) => dicOther.rank - dicOne.rank || dicOne.name.localeCompare(dicOther.name))
    .map((dicOne) => ({ id: dicOne.id, name: dicOne.name, text: dicOne.what, side: dicOne.born ? "" : "Not by birth", marks: [passiveMark(dicOne)] }));
  return pick("Add a passive skill", "Add", lstOffers, "Search passive skills");
}

/** Asks for an attack the Pal does not use yet. */
function pickMove(dicLists, lstHas) {
  const lstOffers = dicLists.moves
    .filter((dicOne) => !lstHas.includes(dicOne.id))
    .map((dicOne) => {
      const lstMarks = elements(dicLists, [dicOne.element]);
      return { id: dicOne.id, name: dicOne.name, text: lstMarks[0][2], side: dicOne.power ? String(dicOne.power) : "", marks: lstMarks };
    });
  return pick("Add an attack", "Add", lstOffers, "Search attacks");
}

/* The sheet */

/** A slider with its number. It stands open while several Pals have different numbers and nobody chose one yet. */
function dial(strName, intLeast, intMost, varStart, fncMoved) {
  const elmSlide = make("input", { type: "range", class: "slide", min: intLeast, max: intMost, value: varStart ?? intLeast, "aria-label": strName });
  const elmNumber = make("output", {}, varStart === null ? "-" : number(varStart));
  if (varStart === null) elmSlide.classList.add("open");
  const show = () => {
    elmSlide.classList.remove("open");
    elmSlide.style.setProperty("--part", `${((elmSlide.valueAsNumber - intLeast) / (intMost - intLeast)) * 100}%`);
    elmNumber.textContent = number(elmSlide.valueAsNumber);
  };
  if (varStart !== null) show();
  elmSlide.addEventListener("input", () => (show(), fncMoved(elmSlide.valueAsNumber)));
  const elmAll = make("div", { class: "dial" }, elmSlide, elmNumber);
  elmAll.go = (intValue) => {
    elmSlide.value = intValue;
    show();
    fncMoved(intValue);
  };
  return elmAll;
}

/** What all of them have, or null when they differ. */
function common(lstPals, ...lstPath) {
  const lstFound = lstPals.map((dicPal) => lstPath.reduce((varValue, strPart) => varValue?.[strPart] ?? (lstPath.length > 1 ? 0 : null), dicPal));
  return lstFound.every((varOne) => JSON.stringify(varOne) === JSON.stringify(lstFound[0])) ? lstFound[0] : null;
}

/** A Pal as it is when it has just hatched. */
export function newborn(dicLists, strKind) {
  const dicKind = dicLists.pals.find((dicOne) => dicOne.id === strKind);
  const dicNone = { health: 0, attack: 0, defense: 0 };
  return {
    ...{ kind: strKind, species: dicKind.name, elements: dicKind.elements, name: "", gender: "Female", level: 1, stars: 0, talents: dicNone, souls: { ...dicNone, work: 0 } },
    ...{ passives: [], moves: dicKind.first, trust_rank: 0, alpha: false, lucky: false, awake: false, work: {} },
  };
}

/** Everything about a Pal, or about several at once. Gives what is to be different, or null. */
export function palSheet(dicLists, lstPals, blnNew = false) {
  const blnOne = lstPals.length === 1;
  const dicSet = blnNew ? { kind: lstPals[0].kind, moves: lstPals[0].moves } : {};
  const dicMost = dicLists.most;
  const strTitle = blnNew ? "Add a Pal" : blnOne ? "Edit a Pal" : `Edit ${lstPals.length} Pals`;
  const lstDials = [];

  return open(strTitle, (close) => {
    const kindOf = (strKind) => dicLists.pals.find((dicOne) => dicOne.id === strKind) ?? { id: strKind, name: lstPals[0].species, number: 0, elements: lstPals[0].elements, work: {}, alpha: true };
    let dicKind = kindOf(lstPals[0].kind);
    const elmWork = make("section", { class: "part wide" });
    const elmHead = make("div", { class: "who" });
    const elmName = make("input", { class: "field", maxlength: LETTERS, value: lstPals[0].name, "aria-label": "Name", autocomplete: "off", spellcheck: "false", translate: "no" });
    elmName.addEventListener("input", () => (dicSet.name = elmName.value));

    /** One slider that goes to its end with "Make it the best". */
    const slide = (strShown, intLeast, intMost, varStart, fncMoved) => {
      const elmDial = dial(strShown, intLeast, intMost, varStart, fncMoved);
      lstDials.push(() => elmDial.go(intMost));
      return line(strShown, "", elmDial);
    };

    /** Several sliders that belong together. */
    const many = (strPart, strName, lstParts, intMost) =>
      make("section", { class: "part" }, make("h3", {}, strPart), ...lstParts.map(([strOne, strShown]) => slide(strShown, 0, intMost, common(lstPals, strName, strOne), (intTo) => ((dicSet[strName] ||= {})[strOne] = intTo))));

    /** The passive skills or the attacks, as chips. Pressing one takes it out again. */
    function skills(strPart, strName, intMost, fncPick, fncMark) {
      const elmChips = make("div", { class: "chips" });
      let lstHas = common(lstPals, strName);
      const change = (lstNew) => {
        lstHas = dicSet[strName] = lstNew;
        fill();
      };
      const fill = () => {
        const lstChips = (lstHas ?? []).map((strOne) => {
          const { strShown, strText, lstMark } = fncMark(strOne);
          return make("button", { type: "button", class: "chip", title: strText, "aria-label": `Remove ${strShown}`, onclick: () => change(lstHas.filter((strHas) => strHas !== strOne)) }, badge([lstMark], "small"), make("span", { translate: "no" }, strShown), icon("x"));
        });
        const elmAdd = button("Add", async () => {
          const dicChosen = await fncPick(dicLists, lstHas ?? []);
          if (dicChosen) change([...(lstHas ?? []), dicChosen.id]);
        });
        elmChips.replaceChildren(...(lstHas ? [] : [make("span", { class: "soft" }, "They differ. Adding one replaces them all.")]), ...lstChips, ...((lstHas ?? []).length < intMost ? [elmAdd] : []));
      };
      fill();
      return make("section", { class: "part wide" }, make("h3", {}, strPart), elmChips);
    }

    /** The work this kind can do. Several Pals can do different work, so they have none here. */
    function fillWork() {
      const dicMore = lstPals[0].work;
      const lstWork = blnOne ? dicLists.work.filter((strOne) => dicKind.work[strOne] || dicMore[strOne]) : [];
      elmWork.hidden = !lstWork.length;
      const lstLines = lstWork.map((strOne) => {
        const lstMark = dicLists.marks.work[strOne] ?? NEUTRAL;
        const elmLine = line(lstMark[2], dicKind.work[strOne] ? `Rank ${dicKind.work[strOne]}` : "", dial(lstMark[2], 0, dicMost.work, dicMore[strOne] ?? 0, (intTo) => ((dicSet.work ||= {})[strOne] = intTo)));
        elmLine.prepend(badge([lstMark], "small"));
        return elmLine;
      });
      elmWork.replaceChildren(make("h3", {}, "Work"), make("p", { class: "soft" }, "Ranks on top of its own."), ...lstLines);
    }

    /* A Lucky Pal is always an Alpha, so those two switches move together. */
    const dicSwitches = Object.fromEntries(
      ["alpha", "lucky", "awake"].map((strOne) => [
        strOne,
        toggle(Boolean(common(lstPals, strOne)), MARKS[strOne][2], (blnOn) => {
          dicSet[strOne] = blnOn;
          const strOther = { lucky: "alpha", alpha: "lucky" }[strOne];
          if (strOther && blnOn === (strOne === "lucky") && dicSwitches[strOther].checked !== blnOn) dicSet[strOther] = dicSwitches[strOther].checked = blnOn;
        }),
      ]),
    );

    /** Shows which kind it is. Its elements and its work change with it, and not every Pal has an Alpha. */
    function fillKind() {
      const lstMarks = elements(dicLists, dicKind.elements);
      const strElements = lstMarks.map((lstMark) => shown(lstMark[2])).join(", ");
      const elmWords = make("div", { class: "words" }, make("strong", { translate: "no" }, dicKind.name), make("small", { class: "soft", translate: "no" }, dicKind.number > 0 ? `${strElements}, ${String(dicKind.number).padStart(3, "0")}` : strElements));
      const elmChange = button("Change", async () => {
        const dicChosen = await pickPal(dicLists, "Choose a Pal", "Choose");
        if (!dicChosen) return;
        dicSet.kind = dicChosen.id;
        dicKind = kindOf(dicChosen.id);
        if (!dicKind.alpha) {
          for (const strOne of ["alpha", "lucky"]) if (dicSwitches[strOne].checked) dicSet[strOne] = dicSwitches[strOne].checked = false;
        }
        fillKind();
      });
      elmHead.replaceChildren(badge(lstMarks, "large"), elmWords, elmChange);
      elmName.placeholder = dicKind.name;
      for (const strOne of ["alpha", "lucky"]) dicSwitches[strOne].disabled = blnOne && !dicKind.alpha;
      fillWork();
    }
    fillKind();

    const lstTrust = dicLists.trust;
    const elmGender = tabs([["Female", "Female"], ["Male", "Male"]], common(lstPals, "gender"), (strOne) => (dicSet.gender = strOne));
    const elmBasics = make(
      "section",
      { class: "part" },
      make("h3", {}, "Pal"),
      ...(blnOne ? [elmHead, line("Name", "", elmName)] : []),
      line("Gender", "", elmGender),
      slide("Level", 1, dicMost.level, common(lstPals, "level"), (intTo) => (dicSet.level = intTo)),
      slide("Stars", 0, dicMost.stars, common(lstPals, "stars"), (intTo) => (dicSet.stars = intTo)),
      slide("Trust", lstTrust[0][0], lstTrust.at(-1)[0], common(lstPals, "trust_rank"), (intTo) => (dicSet.trust = Object.fromEntries(lstTrust)[intTo])),
    );
    const elmSpecial = make(
      "section",
      { class: "part" },
      make("h3", {}, "Special"),
      ...Object.entries(dicSwitches).map(([strOne, elmSwitch]) => {
        const elmLine = line(MARKS[strOne][2], "", elmSwitch);
        elmLine.prepend(badge([MARKS[strOne]], "small"));
        return elmLine;
      }),
    );
    const passive = (strOne) => {
      const dicOne = dicLists.passives.find((dicAny) => dicAny.id === strOne);
      return { strShown: dicOne?.name ?? strOne, strText: dicOne?.what ?? "", lstMark: passiveMark(dicOne) };
    };
    const move = (strOne) => {
      const dicOne = dicLists.moves.find((dicAny) => dicAny.id === strOne);
      const lstMark = elements(dicLists, [dicOne?.element])[0];
      return { strShown: dicOne?.name ?? strOne, strText: dicOne?.power ? `${shown(lstMark[2])}, ${dicOne.power}` : lstMark[2], lstMark };
    };
    const elmBody = make(
      "div",
      { class: "sheet" },
      make("div", { class: "column" }, elmBasics, elmSpecial),
      make("div", { class: "column" }, many("Talents", "talents", TALENTS, dicMost.talents), many("Soul upgrades", "souls", SOULS, dicMost.souls)),
      skills("Passive skills", "passives", dicMost.passives, pickPassive, passive),
      skills("Attacks", "moves", dicMost.moves, pickMove, move),
      elmWork,
    );
    const elmBest = button("Make it the best", () => lstDials.forEach((fncEnd) => fncEnd()), "apart");
    elmBest.title = shown("Highest level, stars, trust, talents and soul upgrades. Skills stay.");
    return [elmBody, make("div", { class: "foot" }, elmBest, button("Cancel", () => close()), button(blnNew ? "Add" : "Done", () => close(dicSet), "primary"))];
  });
}
