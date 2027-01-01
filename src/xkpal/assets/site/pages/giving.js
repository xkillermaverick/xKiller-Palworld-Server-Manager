/* Giving one player, or everybody who plays, items, Pals, experience and points. PalDefender does it in the server. */

import { button, card, empty, icon, line, make, picture, say, sure } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { pickItem, pickPal } from "/site/pages/palsheet.js";
import { face } from "/site/pages/players.js";
import { count, number } from "/site/words.js";

/** A box for a number. */
const numbers = (strLabel, intMost, intValue = "") => make("input", { class: "field number", type: "number", min: 0, max: intMost, value: intValue, inputmode: "numeric", placeholder: "0", "aria-label": strLabel });

/** The page for one player. `strWho` is the ID, or "all". */
export async function show(elmPage, strWho) {
  const [dicAbout, dicKnown] = await Promise.all([get("/api/give"), get("/api/players")]);
  const dicOne = dicKnown.now.find((dicPlayer) => dicPlayer.id === strWho);
  const blnAll = strWho === "all";
  const elmBack = make("a", { class: "back", href: "#players" }, icon("chevron-left"), "Players");
  if (!blnAll && !dicOne) return elmPage.append(elmBack, card("", "", empty("users", "This player is not online any more.")));
  elmPage.append(elmBack, make("div", { class: "top" }, blnAll ? null : face(dicOne.name), make("h1", {}, blnAll ? "Give everybody something" : make("span", {}, `Give ${dicOne.name} something`))));
  if (!dicAbout.ready) return elmPage.append(card("", "", empty("gift", "Not ready yet", dicAbout.why)));

  const dicMost = dicAbout.most;
  const [lstItems, lstPals] = [[], []]; // {id, name, elmMany}
  const [elmItems, elmPals] = [make("div", {}), make("div", {})];
  let dicLists = null;
  const lists = async () => (dicLists ??= await get("/api/give/lists"));

  /** Shows what was chosen, each with its number and a way to take it out again. */
  function draw(elmInto, lstWhat) {
    elmInto.replaceChildren(
      ...lstWhat.map((dicThing) => line(make("span", { translate: "no" }, dicThing.name), "", dicThing.elmMany, picture("x", `Remove ${dicThing.name}`, () => (lstWhat.splice(lstWhat.indexOf(dicThing), 1), draw(elmInto, lstWhat)), "bad"))),
    );
  }

  const addItem = async () => {
    const dicChosen = await pickItem(await lists());
    if (!dicChosen) return;
    const dicItem = dicLists.items.find((dicThing) => dicThing.id === dicChosen.id);
    const dicHave = lstItems.find((dicThing) => dicThing.id === dicChosen.id);
    if (dicHave) dicHave.elmMany.value = Math.min(dicMost.count, Number(dicHave.elmMany.value) + dicChosen.count);
    else lstItems.push({ id: dicItem.id, name: dicItem.name, elmMany: numbers("How many", dicMost.count, Math.min(dicMost.count, dicChosen.count)) });
    draw(elmItems, lstItems);
  };
  const addPal = async () => {
    const dicChosen = await pickPal(await lists(), "Add a Pal", "Add");
    if (!dicChosen) return;
    const dicPal = dicLists.pals.find((dicThing) => dicThing.id === dicChosen.id);
    lstPals.push({ id: dicPal.id, name: dicPal.name, elmMany: numbers("Level", dicMost.level, 1) });
    draw(elmPals, lstPals);
  };

  const elmExp = numbers("Experience", dicMost.exp);
  const elmPoints = numbers("Technology points", dicMost.points);
  const elmAncient = numbers("Ancient technology points", dicMost.points);
  const give = async () => {
    if (blnAll && !(await sure("Give it to everybody?", `${count(dicKnown.now.length, "player")} online.`, "Give"))) return;
    const dicSaid = await post("/api/give", {
      who: strWho,
      items: Object.fromEntries(lstItems.map((dicThing) => [dicThing.id, Number(dicThing.elmMany.value)])),
      pals: lstPals.map((dicThing) => ({ id: dicThing.id, level: Number(dicThing.elmMany.value) })),
      exp: Number(elmExp.value),
      points: Number(elmPoints.value),
      ancient: Number(elmAncient.value),
    });
    say(dicSaid.said);
    for (const lstWhat of [lstItems, lstPals]) lstWhat.length = 0;
    draw(elmItems, lstItems);
    draw(elmPals, lstPals);
    for (const elmOne of [elmExp, elmPoints, elmAncient]) elmOne.value = "";
  };
  elmPage.append(
    card("Items", "", elmItems, button("Add an item", addItem, "", "plus")),
    card("Pals", `Level 1 to ${number(dicMost.level)}.`, elmPals, button("Add a Pal", addPal, "", "plus")),
    card("Experience and points", "", line("Experience", "", elmExp), line("Technology points", "", elmPoints), line("Ancient technology points", "", elmAncient)),
    make("div", { class: "foot" }, button("Give", give, "primary", "gift")),
  );
  return null;
}
