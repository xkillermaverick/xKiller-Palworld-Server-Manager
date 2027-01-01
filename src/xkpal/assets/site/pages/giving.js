/* Giving one player, or everybody who plays, items, Pals, experience and points. PalDefender does it in the server. */

import { button, card, empty, icon, line, make, picture, say, sure } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { pickItem, pickPal } from "/site/pages/palsheet.js";
import { face } from "/site/pages/players.js";
import { count, number } from "/site/words.js";

/** A box for a number. */
export const numbers = (strLabel, intMost, intValue = "") => make("input", { class: "field number", type: "number", min: 0, max: intMost, value: intValue || "", inputmode: "numeric", placeholder: "0", "aria-label": strLabel });

/** The cards where somebody puts items, Pals, experience and points together. `dicStart` is what is in there already. */
export async function goods(dicMost, dicStart = {}) {
  const [lstItems, lstPals] = [[], []]; // {id, name, elmMany}
  const [elmItems, elmPals] = [make("div", {}), make("div", {})];
  let dicLists = null;
  const lists = async () => (dicLists ??= await get("/api/give/lists"));
  const named = async (strKind, strId) => (await lists())[strKind].find((dicThing) => dicThing.id === strId)?.name ?? strId;

  /** Shows what was chosen, each with its number and a way to take it out again. */
  function draw() {
    for (const [elmInto, lstWhat] of [[elmItems, lstItems], [elmPals, lstPals]]) {
      elmInto.replaceChildren(
        ...lstWhat.map((dicThing) => line(make("span", { translate: "no" }, dicThing.name), "", dicThing.elmMany, picture("x", `Remove ${dicThing.name}`, () => (lstWhat.splice(lstWhat.indexOf(dicThing), 1), draw()), "bad"))),
      );
    }
  }
  const putItem = async (strId, intCount) => lstItems.push({ id: strId, name: await named("items", strId), elmMany: numbers("How many", dicMost.count, Math.min(dicMost.count, intCount)) });
  const putPal = async (strId, intLevel) => lstPals.push({ id: strId, name: await named("pals", strId), elmMany: numbers("Level", dicMost.level, intLevel) });

  const addItem = async () => {
    const dicChosen = await pickItem(await lists());
    if (!dicChosen) return;
    const dicHave = lstItems.find((dicThing) => dicThing.id === dicChosen.id);
    if (dicHave) dicHave.elmMany.value = Math.min(dicMost.count, Number(dicHave.elmMany.value) + dicChosen.count);
    else await putItem(dicChosen.id, dicChosen.count);
    draw();
  };
  const addPal = async () => {
    const dicChosen = await pickPal(await lists(), "Add a Pal", "Add");
    if (!dicChosen) return;
    await putPal(dicChosen.id, 1);
    draw();
  };
  const elmExp = numbers("Experience", dicMost.exp, dicStart.exp);
  const elmPoints = numbers("Technology points", dicMost.points, dicStart.points);
  const elmAncient = numbers("Ancient technology points", dicMost.points, dicStart.ancient);
  for (const [strId, intCount] of Object.entries(dicStart.items ?? {})) await putItem(strId, intCount);
  for (const dicPal of dicStart.pals ?? []) await putPal(dicPal.id, dicPal.level);
  draw();
  return {
    cards: [
      card("Items", "", elmItems, button("Add an item", addItem, "", "plus")),
      card("Pals", `Level 1 to ${number(dicMost.level)}.`, elmPals, button("Add a Pal", addPal, "", "plus")),
      card("Experience and points", "", line("Experience", "", elmExp), line("Technology points", "", elmPoints), line("Ancient technology points", "", elmAncient)),
    ],
    read: () => ({
      items: Object.fromEntries(lstItems.map((dicThing) => [dicThing.id, Number(dicThing.elmMany.value)])),
      pals: lstPals.map((dicThing) => ({ id: dicThing.id, level: Number(dicThing.elmMany.value) })),
      exp: Number(elmExp.value),
      points: Number(elmPoints.value),
      ancient: Number(elmAncient.value),
    }),
    clear: () => {
      lstItems.length = lstPals.length = 0;
      for (const elmOne of [elmExp, elmPoints, elmAncient]) elmOne.value = "";
      draw();
    },
  };
}

/** The page for one player. `strWho` is the ID, or "all". */
export async function show(elmPage, strWho) {
  const [dicAbout, dicKnown] = await Promise.all([get("/api/give"), get("/api/players")]);
  const dicOne = dicKnown.now.find((dicPlayer) => dicPlayer.id === strWho);
  const blnAll = strWho === "all";
  const elmBack = make("a", { class: "back", href: "#players" }, icon("chevron-left"), "Players");
  if (!blnAll && !dicOne) return elmPage.append(elmBack, card("", "", empty("users", "This player is not online any more.")));
  elmPage.append(elmBack, make("div", { class: "top" }, blnAll ? null : face(dicOne.name), make("h1", {}, blnAll ? "Give everybody something" : `Give ${dicOne.name} something`)));
  if (!dicAbout.ready) return elmPage.append(card("", "", empty("gift", "Not ready yet", dicAbout.why)));
  const objGoods = await goods(dicAbout.most);
  const give = async () => {
    if (blnAll && !(await sure("Give it to everybody?", `${count(dicKnown.now.length, "player")} online.`, "Give"))) return;
    say((await post("/api/give", { who: strWho, ...objGoods.read() })).said);
    objGoods.clear();
  };
  elmPage.append(...objGoods.cards, make("div", { class: "foot" }, button("Give", give, "primary", "gift")));
  return null;
}
