/* The save editor: players, Pals and items of the world the server loads.
 *
 * The app keeps the open world and its changes, so the window and every browser show the same. Nothing here touches the
 * world itself before "Save". Leaving the page loses nothing: the changes still wait when it is opened again.
 */

import { button, choice, empty, form, icon, line, make, open, picture, say, sure, tabs, toggle } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { breeding } from "/site/pages/breeding.js";
import { MARKS, badge, elements, itemMark, newborn, palSheet, pick, pickItem, pickPal, shade } from "/site/pages/palsheet.js";
import { face } from "/site/pages/players.js";
import { shown } from "/site/speech.js";
import { count, number, when } from "/site/words.js";

const KINDS = { team: "Team", palbox: "Palbox", base: "Pals at this base" };
const BAGS = { bag: "Bag", weapons: "Weapons", armor: "Armor and accessories", food: "Food bag", "key items": "Key items" };
const STATS = { health: "Health", stamina: "Stamina", attack: "Attack", weight: "Weight", work: "Work speed" };
const ORDERS = [["game", "As in the game"], ["level", "Level"], ["name", "Name"], ["talents", "Talents"], ["odd", "Unusual first"]];
const TALENTS = [["health", "green"], ["attack", "red"], ["defense", "blue"]];
const MOST_COPIES = 100;
// What can come back out of an older copy, and what that means.
const RECALLED = {
  character: ["Character", "Level, points, technology, everything done so far, and the place."],
  pals: ["Pals", "Those that are gone come back. Pals in a base belong to the guild and stay as they are."],
  items: ["Items", "The bags become what they were. What is in them now is gone."],
};
const MANY_PEOPLE = 8; // From this many on there is a field to search in.

/** What a Pal is called. */
const called = (dicPal) => dicPal.name || dicPal.species;

/** How the Pals are sorted, the best first. */
const SORTS = {
  level: (dicOne, dicOther) => dicOther.level - dicOne.level,
  name: (dicOne, dicOther) => called(dicOne).localeCompare(called(dicOther)),
  talents: (dicOne, dicOther) => total(dicOther) - total(dicOne),
  odd: (dicOne, dicOther) => Number(Boolean(dicOther.odd)) - Number(Boolean(dicOne.odd)),
};
const total = (dicPal) => TALENTS.reduce((intSum, [strOne]) => intSum + dicPal.talents[strOne], 0);

export async function show(elmPage, objSite) {
  let dicWorld = null; // The world and everybody in it.
  let dicWho = null; // Whoever is open, with all Pals and bags.
  let dicLists = null; // What the game has. It never changes, so it is asked for once.
  let strWho = "";
  let strPart = "pals";
  let strOrder = "game";
  let dicState = {};
  let blnSaving = false;
  let blnBreeding = false; // The breeding pairs stand where the editor is.
  let intReading = 0; // The newest reading counts. An older answer that comes late does not.
  const setChosen = new Set(); // IDs of Pals, or the bag and the place of items.
  let elmLast = null; // Where a choice with Shift begins.

  const elmFacts = make("span", { class: "soft" });
  const elmPeople = make("div", { class: "people" });
  const elmHead = make("div", { class: "somebody" });
  const elmShelves = make("div", { class: "shelves" });
  const elmFind = make("input", { class: "field", type: "search", placeholder: "Search by name, element or skill", "aria-label": "Search by name, element or skill", autocomplete: "off", spellcheck: "false" });
  const elmTools = make("div", { class: "finding" }, elmFind, choice(ORDERS, strOrder, "Order", (strNew) => ((strOrder = strNew), fill())));
  const elmBar = make("div", { class: "saving editing", hidden: true });
  const elmBody = make("div", { class: "editor" });
  const elmTitle = make("h1", {}, "Save editor");
  const btnBreeding = button("Breeding", () => ((blnBreeding = !blnBreeding), dicWorld && draw()));
  elmPage.append(make("div", { class: "top" }, elmTitle, elmFacts, btnBreeding), elmBody, elmBar);
  elmFind.addEventListener("input", () => fill());

  /** Something instead of the world: that it is being read, or why there is none. */
  function instead(strIcon, strText, ...lstMore) {
    elmBody.replaceChildren(make("section", { class: "card" }, empty(strIcon, strText, "", ...lstMore)));
    elmBar.hidden = btnBreeding.hidden = true;
    elmFacts.textContent = "";
  }

  /* Reading */

  /** Reads the world as it is with all changes, and shows it. */
  async function read() {
    const intMine = ++intReading;
    try {
      dicLists ??= await get("/api/worldtools/lists");
      const dicNew = await get("/api/worldtools");
      if (!dicNew.people.some((dicOne) => dicOne.id === strWho)) strWho = dicNew.people[0]?.id ?? "";
      const dicOpen = strWho ? await get(`/api/worldtools/somebody?id=${encodeURIComponent(strWho)}`) : null;
      if (intMine !== intReading) return;
      [dicWorld, dicWho] = [dicNew, dicOpen];
    } catch (objError) {
      if (objError.quiet || intMine !== intReading) return;
      dicWorld = null;
      instead("paw-print", objError.message, button("Try again", read));
      return;
    }
    if (dicWho) draw();
    else instead("paw-print", "Nobody has played in this world yet.");
  }

  /** Makes changes that belong together, and shows what became of them. */
  async function change(lstChanges, strSaid = "") {
    try {
      await post("/api/worldtools/change", { changes: lstChanges });
      if (strSaid) say(strSaid);
    } finally {
      await read();
    }
  }

  /* Showing */

  /** Draws the people at the left and whoever is open at the right, or the breeding pairs instead. */
  function draw() {
    elmTitle.textContent = shown(blnBreeding ? "Breeding" : "Save editor");
    btnBreeding.textContent = shown(blnBreeding ? "Save editor" : "Breeding");
    btnBreeding.hidden = false;
    if (blnBreeding) {
      if (!elmBody.querySelector(".breeding")) elmBody.replaceChildren(make("div", { class: "open-one breeding" }, breeding(dicLists, dicWorld.people)));
      elmBar.hidden = true;
      return;
    }
    elmFacts.textContent = shown([dicWorld.world, dicWorld.day ? `day ${dicWorld.day}` : ""].filter(Boolean).join(", "));
    if (!elmPeople.isConnected) elmBody.replaceChildren(elmPeople, make("div", { class: "open-one" }, elmHead, elmTools, elmShelves));
    drawPeople();
    const dicOne = dicWorld.people.find((dicAny) => dicAny.id === strWho);
    const blnBase = dicOne.kind === "base";
    elmHead.replaceChildren(sign(dicOne, "large"), words(dicOne), tabs([["pals", "Pals"], ["items", "Items"], ["player", blnBase ? "Guild" : "Player"]], strPart, (strNew) => ((strPart = strNew), letGo(), fill())));
    fill();
  }

  /** The face of a player, or the house of a base. */
  function sign(dicOne, strLook = "") {
    if (dicOne.kind !== "base") return face(dicOne.name);
    return make("span", { class: `tile ${strLook || "large"} brown` }, icon("house"));
  }

  /** The name of somebody, with the level and the number of Pals under it. */
  function words(dicOne) {
    const strPals = count(dicOne.places.reduce((intSum, dicPlace) => intSum + dicPlace.pals, 0), "Pal");
    const dicName = dicOne.kind === "base" ? {} : { translate: "no" };
    return make("span", { class: "words" }, make("strong", dicName, dicOne.name), make("small", { class: "soft" }, dicOne.kind === "base" ? strPals : `Level ${dicOne.level}, ${strPals}`));
  }

  let strSearched = "";
  /** The list of players and bases. In a narrow window it is one line that opens. */
  function drawPeople() {
    const open = async (strId) => {
      strWho = strId;
      letGo();
      await read();
    };
    const elmSmall = choice(dicWorld.people.map((dicOne) => [dicOne.id, dicOne.name, dicOne.kind === "base" ? undefined : "no"]), strWho, "Players and bases", open);
    const elmList = make("div", { class: "everybody", role: "listbox", "aria-label": "Players and bases" });
    const fillList = () =>
      elmList.replaceChildren(
        ...dicWorld.people
          .filter((dicOne) => (dicOne.kind === "base" ? shown(dicOne.name) : dicOne.name).toLocaleLowerCase().includes(strSearched))
          .map((dicOne) => make("button", { type: "button", class: "one", role: "option", "aria-selected": String(dicOne.id === strWho), onclick: () => open(dicOne.id).catch((objError) => say(objError.message, true)) }, sign(dicOne), words(dicOne))),
      );
    const elmSearch = make("input", { class: "field", type: "search", placeholder: "Search", "aria-label": "Search", value: strSearched, autocomplete: "off", spellcheck: "false" });
    elmSearch.addEventListener("input", () => ((strSearched = elmSearch.value.toLocaleLowerCase()), fillList()));
    const blnTyping = elmPeople.contains(document.activeElement) && document.activeElement.type === "search";
    fillList();
    elmPeople.replaceChildren(elmSmall, ...(dicWorld.people.length > MANY_PEOPLE ? [elmSearch] : []), elmList);
    if (blnTyping) elmSearch.focus();
  }

  /** Fills the open part, and lets go of what is not there any more. */
  function fill() {
    elmTools.hidden = strPart !== "pals";
    const lstShelves = { pals: () => dicWho.places.map(palShelf), items: bagShelves, player: () => [...(dicWho.player ? playerCards() : []), ...guildCard()] }[strPart]();
    elmShelves.replaceChildren(...lstShelves);
    const setThere = new Set([...elmShelves.querySelectorAll(".thing")].map((elmOne) => elmOne.dataset.id));
    for (const strOne of setChosen) if (!setThere.has(strOne)) setChosen.delete(strOne);
    elmLast = null;
    mark();
  }

  /** A name, how full it is, buttons for all of it, and tiles under that. */
  function shelf(strTitle, strFull, strNone, lstTiles, ...lstButtons) {
    const elmTiles = strNone ? make("p", { class: "soft" }, strNone) : make("div", { class: "things", role: "group", "aria-label": strTitle }, ...lstTiles);
    return make("section", { class: "shelf" }, make("header", {}, make("h2", {}, strTitle), make("small", { class: "soft" }, strFull), make("span", { class: "controls" }, ...lstButtons)), elmTiles);
  }

  /** Something that can be chosen. Ctrl adds to the choice, Shift takes everything between, and a finger always adds. */
  function thing(strId, strKind, strSaid, fncOpen, ...lstInside) {
    const elmThing = make("button", { type: "button", class: `thing ${strKind}`, "data-id": strId, "aria-pressed": "false", title: strSaid, "aria-label": strSaid, translate: "no" }, ...lstInside);
    elmThing.addEventListener("click", (objEvent) => {
      const blnAdd = objEvent.ctrlKey || objEvent.metaKey || objEvent.pointerType === "touch";
      const lstAll = [...elmShelves.querySelectorAll(".thing")];
      if (objEvent.shiftKey && elmLast) {
        const [intFrom, intTo] = [lstAll.indexOf(elmLast), lstAll.indexOf(elmThing)].sort((intOne, intOther) => intOne - intOther);
        if (!blnAdd) setChosen.clear();
        for (const elmOne of lstAll.slice(intFrom, intTo + 1)) setChosen.add(elmOne.dataset.id);
      } else {
        const blnHad = setChosen.has(strId) && (blnAdd || setChosen.size === 1);
        if (!blnAdd) setChosen.clear();
        if (blnHad) setChosen.delete(strId);
        else setChosen.add(strId);
        elmLast = elmThing;
      }
      mark();
    });
    elmThing.addEventListener("dblclick", () => {
      setChosen.clear();
      setChosen.add(strId);
      mark();
      attempt(fncOpen);
    });
    return elmThing;
  }

  /** The Pals in one box that fit the search, in the chosen order. */
  function palShelf(dicPlace) {
    const lstWords = elmFind.value.toLocaleLowerCase().split(/\s+/).filter(Boolean);
    const lstFound = dicPlace.list.filter((dicPal) => !lstWords.length || fits(dicPal, lstWords));
    if (SORTS[strOrder]) lstFound.sort(SORTS[strOrder]);
    const btnAll = button("Choose all", () => (lstFound.forEach((dicPal) => setChosen.add(dicPal.id)), mark()), "plain");
    const btnAdd = button("Add a Pal", () => addPal(dicPlace.id));
    const btnFile = button("From a file", () => bringPals(dicPlace.id));
    btnAdd.disabled = btnFile.disabled = dicPlace.list.length >= dicPlace.size;
    const strNone = lstFound.length ? "" : dicPlace.list.length ? "No Pal fits." : "No Pals here.";
    return shelf(KINDS[dicPlace.kind], `${number(dicPlace.list.length)} of ${number(dicPlace.size)}`, strNone, lstFound.map(palTile), ...(lstFound.length > 1 ? [btnAll] : []), btnFile, btnAdd);
  }

  /** A Pal in one sentence, for a screen reader and under the mouse. */
  function told(dicPal) {
    const lstSaid = [...(dicPal.name ? [dicPal.name] : []), dicPal.species, shown(`Level ${dicPal.level}`), ...elements(dicLists, dicPal.elements).map((lstMark) => shown(lstMark[2]))];
    if (dicPal.stars) lstSaid.push(shown(dicPal.stars === 1 ? "1 star" : `${dicPal.stars} stars`));
    for (const strOne of ["lucky", "alpha", "awake", "ill"]) if (dicPal[strOne]) lstSaid.push(shown(MARKS[strOne][2]));
    return lstSaid.join(", ") + (dicPal.odd ? `\n${shown(dicPal.odd)}` : "");
  }

  /** Says if every word is somewhere in what the Pal is called and can do. */
  function fits(dicPal, lstWords) {
    const lstSkills = [...dicPal.passives.map((strOne) => dicLists.passives.find((dicOne) => dicOne.id === strOne)?.name), ...dicPal.moves.map((strOne) => dicLists.moves.find((dicOne) => dicOne.id === strOne)?.name)];
    const strAll = [told(dicPal), ...lstSkills].join(" ").toLocaleLowerCase();
    return lstWords.every((strWord) => strAll.includes(strWord));
  }

  /** One Pal: its elements, name, level, stars, and what is special about it. */
  function palTile(dicPal) {
    const small = (lstMark) => {
      const elmIcon = icon(lstMark[0]);
      elmIcon.style.color = shade(lstMark[1]);
      return elmIcon;
    };
    const lstSpecial = [dicPal.ill && "ill", dicPal.awake && "awake", dicPal.alpha && !dicPal.lucky && "alpha", dicPal.lucky && "lucky", dicPal.odd && "odd"].filter(Boolean);
    const intMost = dicLists.most.stars;
    const lstStars = dicPal.stars > intMost ? ["★", ` ${dicPal.stars}`] : ["★".repeat(dicPal.stars)];
    const elmTalents = make("span", { class: "talents" }, ...TALENTS.map(([strOne, strColor]) => {
      const elmPart = make("i", {});
      elmPart.style.setProperty("--part", `${Math.min(100, dicPal.talents[strOne])}%`);
      elmPart.style.setProperty("--shade", shade(strColor));
      return elmPart;
    }));
    return thing(
      dicPal.id,
      "pal",
      told(dicPal),
      editPals,
      badge(elements(dicLists, dicPal.elements)),
      make("span", { class: "words" },
        make("span", { class: "first" }, make("strong", { translate: "no" }, called(dicPal)), ...lstSpecial.map((strOne) => small(MARKS[strOne]))),
        make("small", {}, make("span", {}, `Level ${dicPal.level}`), MARKS[dicPal.gender] ? small(MARKS[dicPal.gender]) : null, make("span", { class: "stars", translate: "no" }, ...lstStars)),
        dicPal.name ? make("small", { translate: "no" }, dicPal.species) : elmTalents,
      ),
    );
  }

  /** The bags of a player in the order people need them, or the chests of a base. */
  function bagShelves() {
    if (!dicWho.player) return dicWho.bags.length ? dicWho.bags.map(bagShelf) : [make("section", { class: "card" }, empty("archive", "No chests at this base."))];
    return Object.keys(BAGS).flatMap((strBag) => dicWho.bags.filter((dicBag) => dicBag.name === strBag).map(bagShelf));
  }

  /** One bag or chest. */
  function bagShelf(dicBag) {
    const btnRepair = button("Repair all", () => change([{ do: "repair", in: dicBag.id }]));
    const btnAdd = button("Add an item", () => addItem(dicBag.id));
    btnAdd.disabled = dicBag.stacks.length >= dicBag.size;
    const blnWorn = dicBag.stacks.some((dicOne) => dicOne.wear !== null && dicOne.wear < 1);
    return shelf(BAGS[dicBag.name] ?? dicBag.name, `${number(dicBag.stacks.length)} of ${number(dicBag.size)}`, dicBag.stacks.length ? "" : "Nothing in it.", dicBag.stacks.map((dicOne) => itemTile(dicBag, dicOne)), ...(blnWorn ? [btnRepair] : []), btnAdd);
  }

  /** A stack of items: what it is, how many, and how worn. */
  function itemTile(dicBag, dicOne) {
    const lstMark = itemMark(dicLists, dicOne);
    const elmTile = make("span", { class: "tile large" }, icon(lstMark[0]));
    elmTile.style.background = shade(lstMark[1]);
    let elmUnder = make("small", { translate: "no" }, number(dicOne.count));
    if (dicOne.wear !== null) {
      elmUnder = make("i", { class: "wear" });
      elmUnder.style.setProperty("--part", `${dicOne.wear * 100}%`);
      elmUnder.style.setProperty("--shade", shade(dicOne.wear > 0.5 ? "green" : dicOne.wear > 0.2 ? "orange" : "red"));
    }
    return thing(`${dicBag.id}/${dicOne.place}`, "item", `${dicOne.name}, ${number(dicOne.count)}`, countItem, elmTile, make("span", { class: "words" }, make("strong", { translate: "no" }, dicOne.name), elmUnder));
  }

  /** A line with a whole number that is one change when it is left. */
  function whole(strTitle, intValue, intLeast, intMost, fncSet) {
    const elmNumber = make("input", { class: "field number", type: "number", min: intLeast, max: intMost, value: intValue, inputmode: "numeric", "aria-label": strTitle });
    elmNumber.addEventListener("change", () => {
      const intNew = Math.max(intLeast, Math.min(intMost, Math.round(elmNumber.valueAsNumber)));
      if (Number.isNaN(intNew) || intNew === intValue) elmNumber.value = intValue;
      else attempt(() => fncSet(intNew));
    });
    return line(strTitle, "", elmNumber);
  }

  /** A line with a name that is one change when it is left. */
  function naming(strValue, intMost, fncSet) {
    const elmName = make("input", { class: "field", maxlength: intMost, value: strValue, "aria-label": "Name", autocomplete: "off", spellcheck: "false" });
    elmName.addEventListener("change", () => elmName.value.trim() !== strValue && attempt(() => fncSet(elmName.value.trim())));
    return line("Name", "", elmName);
  }

  /** Lines that belong together. */
  const group = (strTitle, ...lstLines) => make("section", { class: "card" }, make("header", {}, make("h2", {}, strTitle)), ...lstLines);

  /** The player: name, level and points. */
  function playerCards() {
    const dicOne = dicWho.player;
    const set = (dicSet, strSaid) => change([{ do: "player", id: strWho, set: dicSet }], strSaid);
    return [
      group("Character", naming(dicOne.name, 24, (strNew) => set({ name: strNew })), whole("Level", dicOne.level, 1, dicLists.most.level, (intNew) => set({ level: intNew })), line("Health and food", "", button("Heal", () => set({ heal: true }, "Healed"))), line("Bring back from an older copy", "This player as they were then. Everybody else goes on as they are.", button("Choose a copy", recall))),
      group(
        "Points",
        whole("Not used yet", dicOne.points, 0, 65535, (intNew) => set({ points: intNew })),
        ...Object.keys(STATS).filter((strOne) => strOne in dicOne.stats).map((strOne) => whole(STATS[strOne], dicOne.stats[strOne], 0, 999, (intNew) => set({ stats: { [strOne]: intNew } }))),
      ),
      group("Technology", whole("Technology points", dicOne.technology ?? 0, 0, 99999, (intNew) => set({ technology: intNew })), whole("Ancient technology points", dicOne.ancient ?? 0, 0, 99999, (intNew) => set({ ancient: intNew }))),
    ];
  }

  /** Asks for an older copy and what of this player comes back out of it. */
  async function recall() {
    const lstCopies = await get(`/api/worldtools/copies?id=${encodeURIComponent(strWho)}`);
    if (!lstCopies.length) throw new Error("This player is in no older copy of the world.");
    const setParts = new Set(Object.keys(RECALLED));
    const elmCopy = choice(lstCopies.map((dicOne) => [dicOne.id, when(dicOne.at), "no"]), lstCopies[0].id, "The copy from");
    const blnDo = await open(`Bring back ${dicWho.player.name}`, (close) => {
      const elmGo = button("Bring back", () => close(true), "primary");
      const lstParts = Object.entries(RECALLED).map(([strPart, [strTitle, strHelp]]) =>
        line(strTitle, strHelp, toggle(true, strTitle, (blnOn) => (setParts[blnOn ? "add" : "delete"](strPart), (elmGo.disabled = !setParts.size)))),
      );
      return [line("The copy from", "", elmCopy), ...lstParts, make("div", { class: "foot" }, button("Cancel", () => close(false)), elmGo)];
    });
    if (!blnDo) return;
    try {
      say((await post("/api/worldtools/recall", { id: strWho, copy: elmCopy.value, parts: [...setParts] })).said);
    } finally {
      await read();
    }
  }

  /** The guild: its name, who leads it, and how far its bases are. Nothing for somebody who is alone. */
  function guildCard() {
    const dicGuild = dicWho.guild;
    if (!dicGuild) return dicWho.player ? [] : [make("section", { class: "card" }, empty("users", "This base has no guild."))];
    const set = (dicSet) => change([{ do: "guild", id: dicGuild.id, set: dicSet }]);
    return [
      group(
        "Guild",
        naming(dicGuild.name, 32, (strNew) => set({ name: strNew })),
        line("Leader", "", choice(dicGuild.members.map((dicOne) => [dicOne.id, dicOne.name, "no"]), dicGuild.leader, "Leader", (strNew) => attempt(() => set({ leader: strNew })))),
        whole("Base level", dicGuild.level, 1, dicGuild.most, (intNew) => set({ level: intNew })),
      ),
    ];
  }

  /* Choosing */

  /** The chosen Pals. */
  const pals = () => (strPart === "pals" ? dicWho.places.flatMap((dicPlace) => dicPlace.list).filter((dicPal) => setChosen.has(dicPal.id)) : []);

  /** The chosen items, each with the bag it is in. */
  const items = () => (strPart === "items" ? dicWho.bags.flatMap((dicBag) => dicBag.stacks.map((dicOne) => ({ ...dicOne, bag: dicBag.id }))).filter((dicOne) => setChosen.has(`${dicOne.bag}/${dicOne.place}`)) : []);

  /** Chooses nothing. */
  function letGo() {
    setChosen.clear();
    elmLast = null;
    if (dicWho) mark();
  }

  /** Frames what is chosen, and shows the buttons that make sense now. */
  function mark() {
    if (blnBreeding) return;
    for (const elmOne of elmShelves.querySelectorAll(".thing")) elmOne.setAttribute("aria-pressed", String(setChosen.has(elmOne.dataset.id)));
    const [lstPals, lstItems, intChanges] = [pals(), items(), dicWorld.changes];
    const blnChosen = lstPals.length + lstItems.length > 0;
    elmBar.hidden = !blnChosen && !intChanges;
    const strNote = dicState.job ? `${dicState.job.name}.` : dicState.running ? "The server restarts when you save." : "";
    const lstWords = blnChosen ? [lstPals.length ? count(lstPals.length, "Pal") : count(lstItems.length, "item")] : [count(intChanges, "change"), strNote];
    const btnSave = button(blnChosen ? `Save ${count(intChanges, "change")}` : "Save", save, "primary");
    btnSave.disabled = Boolean(dicState.job);
    elmBar.replaceChildren(
      make("span", { class: "words", role: "status" }, make("strong", {}, lstWords[0]), lstWords[1] ? make("small", { class: "soft" }, lstWords[1]) : null),
      ...(lstPals.length ? [button("Edit", editPals), button("Heal", () => change([{ do: "pal", ids: lstPals.map((dicPal) => dicPal.id), set: { heal: true } }], "Healed"))] : []),
      ...(lstPals.length === 1 ? [button("Copy", copyPal)] : []),
      ...(lstPals.length ? [button("Move", movePals), button("Save as a file", keepPals)] : []),
      ...(lstItems.length === 1 && !lstItems[0].single ? [button("Number", countItem)] : []),
      ...(blnChosen ? [button("Remove", remove, "danger"), picture("x", "Choose nothing", letGo)] : []),
      ...(intChanges ? [picture("undo-2", "Take the last change back", takeBack), btnSave] : []),
    );
    elmBar.classList.toggle("choosing", blnChosen);
    for (const elmOne of elmBar.querySelectorAll("button")) if (blnSaving) elmOne.disabled = true;
  }

  /** Does something that no button waits for, and says what went wrong. */
  async function attempt(fncWork) {
    try {
      await fncWork();
    } catch (objError) {
      if (!objError.quiet) say(objError.message, true);
    }
  }

  /* Changing */

  /** Opens the sheet for the chosen Pals. */
  async function editPals() {
    const lstPals = pals();
    const dicSet = lstPals.length ? await palSheet(dicLists, lstPals) : null;
    if (dicSet && Object.keys(dicSet).length) await change([{ do: "pal", ids: lstPals.map((dicPal) => dicPal.id), set: dicSet }]);
  }

  /** Asks which Pal, then how it should be. */
  async function addPal(strBox) {
    const dicChosen = await pickPal(dicLists, "Add a Pal", "Next");
    const dicSet = dicChosen ? await palSheet(dicLists, [newborn(dicLists, dicChosen.id)], true) : null;
    if (dicSet) await change([{ do: "add", to: strBox, set: dicSet }]);
  }

  /** Every box in the world that has room, with its name in words. */
  function rooms() {
    return dicWorld.people.flatMap((dicOne) =>
      dicOne.places
        .filter((dicPlace) => dicPlace.pals < dicPlace.size)
        .map((dicPlace) => ({ ...dicPlace, words: dicOne.kind === "base" ? shown(dicOne.name) : `${dicOne.name}, ${shown(dicPlace.kind === "team" ? "Team" : "Palbox")}`, side: `${number(dicPlace.pals)} of ${number(dicPlace.size)}` })),
    );
  }

  /** Asks how many copies and where they go. */
  async function copyPal() {
    const [dicPal] = pals();
    const lstRooms = rooms();
    if (!lstRooms.length) throw new Error("There is no room left.");
    const strUsual = lstRooms.some((dicRoom) => dicRoom.id === dicPal.box) ? dicPal.box : lstRooms[0].id;
    const dicSaid = await form("Copy a Pal", "", [{ name: "times", label: "Copies", type: "number", min: 1, max: MOST_COPIES, value: 1, inputmode: "numeric" }, { name: "to", label: "Where", choices: lstRooms.map((dicRoom) => [dicRoom.id, `${dicRoom.words}, ${shown(dicRoom.side)}`, "no"]), value: strUsual }], "Copy");
    if (dicSaid) await change([{ do: "clone", id: dicPal.id, times: Math.max(1, Math.min(MOST_COPIES, Math.round(Number(dicSaid.times)) || 1)), to: dicSaid.to }]);
  }

  /** Asks where the chosen Pals go. */
  async function movePals() {
    const lstPals = pals();
    const setFrom = new Set(lstPals.map((dicPal) => dicPal.box));
    const lstRooms = rooms().filter((dicRoom) => setFrom.size > 1 || !setFrom.has(dicRoom.id));
    if (!lstRooms.length) throw new Error("There is no room left.");
    const lstMarks = { team: ["users", "blue"], palbox: ["archive", "indigo"], base: ["house", "brown"] };
    const dicChosen = await pick("Where to?", "Move", lstRooms.map((dicRoom) => ({ id: dicRoom.id, name: dicRoom.words, side: dicRoom.side, marks: [lstMarks[dicRoom.kind]], square: true })), "Search");
    if (dicChosen) await change([{ do: "move", ids: lstPals.map((dicPal) => dicPal.id), to: dicChosen.id }]);
  }

  /** Saves the chosen Pals as a file on this device. */
  async function keepPals() {
    const lstPals = pals();
    const dicFile = await post("/api/worldtools/file", { ids: lstPals.map((dicPal) => dicPal.id) });
    const strUrl = URL.createObjectURL(new Blob([JSON.stringify(dicFile, null, 2)], { type: "application/json" }));
    make("a", { href: strUrl, download: `${lstPals.length === 1 ? lstPals[0].species : "Pals"}.json` }).click();
    URL.revokeObjectURL(strUrl);
  }

  /** Adds the Pals of a file from this device. */
  async function bringPals(strBox) {
    const elmFile = make("input", { type: "file", accept: ".json,application/json" });
    const objFile = await new Promise((fncDone) => {
      elmFile.addEventListener("change", () => fncDone(elmFile.files[0]));
      elmFile.addEventListener("cancel", () => fncDone(null));
      elmFile.click();
    });
    if (!objFile) return;
    let dicFile = null;
    try {
      dicFile = JSON.parse(await objFile.text());
    } catch {
      // Said below, together with every other file that is none of ours.
    }
    if (dicFile?.sort !== "Palworld Pals" || !Array.isArray(dicFile.pals)) throw new Error("There are no Pals in this file.");
    await change([{ do: "bring", to: strBox, pals: dicFile.pals }]);
  }

  /** Asks which item and how many. */
  async function addItem(strBag) {
    const dicChosen = await pickItem(dicLists);
    if (dicChosen) await change([{ do: "item", in: strBag, item: dicChosen.id, count: dicChosen.count }]);
  }

  /** Asks for another number of the chosen item. */
  async function countItem() {
    const [dicOne] = items();
    if (!dicOne || dicOne.single) return;
    const dicSaid = await form(dicOne.name, "", [{ name: "count", label: "Number", type: "number", min: 1, max: 999999, value: dicOne.count, inputmode: "numeric" }], "Done");
    const intNew = dicSaid ? Math.max(1, Math.min(999999, Math.round(Number(dicSaid.count)) || dicOne.count)) : dicOne.count;
    if (intNew !== dicOne.count) await change([{ do: "item", in: dicOne.bag, place: dicOne.place, count: intNew }]);
  }

  /** Removes what is chosen. It can be taken back, so nobody is asked. */
  async function remove() {
    const lstPals = pals();
    await change(lstPals.length ? [{ do: "remove", ids: lstPals.map((dicPal) => dicPal.id) }] : items().map((dicOne) => ({ do: "item", in: dicOne.bag, place: dicOne.place, count: 0 })));
  }

  /** Takes the last change back. */
  async function takeBack() {
    try {
      await post("/api/worldtools/back");
    } finally {
      await read();
    }
  }

  /** Writes the changes into the world, after a question when players would be thrown out. */
  async function save() {
    const intHere = dicState.players ?? 0;
    const strPlayers = count(intHere, "player");
    const strTitle = intHere === 1 ? `${strPlayers} is online` : `${strPlayers} are online`;
    if (intHere && !(await sure(strTitle, "They are warned, and can come back when it has started again.", "Restart and save"))) return;
    say((await post("/api/worldtools/save")).said);
    blnSaving = true;
    mark();
  }

  /* Keys that work while no field has them */
  const press = (objEvent) => {
    if (!dicWho || document.querySelector("dialog[open]") || objEvent.target.matches("input,select,textarea")) return;
    if (objEvent.key === "Escape" && setChosen.size) letGo();
    else if (objEvent.key === "Delete" && setChosen.size && !blnSaving) attempt(remove);
    else if ((objEvent.ctrlKey || objEvent.metaKey) && objEvent.key.toLowerCase() === "a" && strPart !== "player") {
      objEvent.preventDefault();
      for (const elmOne of elmShelves.querySelectorAll(".thing")) setChosen.add(elmOne.dataset.id);
      mark();
    }
  };
  document.addEventListener("keydown", press);

  instead("paw-print", "Reading the world.");
  await read();
  let intEnded = null;
  const fncDeaf = objSite.news.on("state", (dicNew) => {
    const blnEnded = intEnded !== null && dicNew.ended.number !== intEnded && !dicNew.job;
    const blnOther = `${dicNew.job?.name}${dicNew.running}` !== `${dicState.job?.name}${dicState.running}`;
    if (!dicNew.job) intEnded = dicNew.ended.number;
    dicState = dicNew;
    if (blnEnded && blnSaving) {
      blnSaving = false;
      if (dicNew.ended.problem) say(dicNew.ended.problem, true);
      attempt(async () => {
        await read();
        if (!dicNew.ended.problem) say(dicWorld?.told || "Saved.");
      });
    } else if (dicWorld && dicNew.edit && dicNew.edit !== dicWorld.mark && !dicNew.job) attempt(read);
    else if (blnOther && dicWorld && dicWho) mark();
  });
  return () => {
    fncDeaf();
    document.removeEventListener("keydown", press);
  };
}
