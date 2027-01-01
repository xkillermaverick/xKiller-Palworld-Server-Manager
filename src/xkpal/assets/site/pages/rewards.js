/* The points players collect, and the shop where they spend them with a command in the chat of the game. */

import { button, card, empty, field, form, icon, line, make, say, sure, table, toggle } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { goods, numbers } from "/site/pages/giving.js";
import { number } from "/site/words.js";

/** What the tab on the Players page shows. */
export async function tab(elmInto, who) {
  const dicAll = await get("/api/rewards");
  const again = () => tab(elmInto, who);
  const change = async (dicWhat) => {
    await post("/api/rewards", dicWhat);
    await again();
  };
  const lstCards = [card("Points and shop", "Players collect points for their time here and get things for them.", line("Points and shop", "", toggle(dicAll.on, "Points and shop", (blnOn) => change({ on: blnOn }))))];
  if (dicAll.on) {
    const box = (strName, strLabel) => {
      const elmBox = numbers(strLabel, 10000, dicAll[strName]);
      elmBox.addEventListener("change", () => post("/api/rewards", { [strName]: Number(elmBox.value) }).then(() => say("Saved."), (objError) => say(objError.message, true)));
      return line(strLabel, "", elmBox);
    };
    lstCards[0].append(box("hour", "Points for an hour"), box("day", "Points for the first visit of a day"));
    if (!dicAll.ready) lstCards[0].append(make("p", { class: "soft" }, dicAll.why));
    const remove = async (dicPack) => {
      if (!(await sure(`Remove ${dicPack.name}?`, "", "Remove", true))) return;
      await post("/api/rewards/remove", { id: dicPack.id });
      await again();
    };
    const lstPacks = dicAll.packs.map((dicPack) => [
      make("div", { class: "words" }, make("span", { translate: "no" }, dicPack.name), make("small", { class: "soft", translate: "no" }, dicPack.words)),
      number(dicPack.price),
      make("div", { class: "controls" }, make("a", { class: "button", href: `#players/pack/${dicPack.id}` }, "Change"), button("Remove", () => remove(dicPack))),
    ]);
    lstCards.push(card("In the shop", "Players type !points, !shop and !buy in the game.", lstPacks.length ? table(["Name", "Price", ""], lstPacks) : empty("gift", "The shop is empty."), make("div", { class: "foot" }, make("a", { class: "button", href: "#players/pack/new" }, "Add a pack"))));
    const points = async (dicOne) => {
      const dicSaid = await form(`Points of ${dicOne.name}`, "", [{ name: "points", label: "Points", type: "number", min: 0, max: dicAll.most.price, value: dicOne.points, inputmode: "numeric" }], "Save");
      if (!dicSaid) return;
      await post("/api/rewards/points", { id: dicOne.id, points: Number(dicSaid.points) });
      await again();
    };
    lstCards.push(card("Points", "", dicAll.players.length ? table(["Player", "Points", ""], dicAll.players.map((dicOne) => [who(dicOne), number(dicOne.points), make("div", { class: "controls" }, button("Change", () => points(dicOne)))])) : empty("users", "Nobody has points yet.")));
  }
  elmInto.replaceChildren(...lstCards);
}

/** The page for one pack. `strId` is "new" for one that is not there yet. */
export async function pack(elmPage, strId) {
  const dicAll = await get("/api/rewards");
  const dicPack = dicAll.packs.find((dicOne) => dicOne.id === strId) ?? { id: "", name: "", price: 100 };
  const { elmInput: elmName, elmAll: elmNamed } = field("Name", { maxlength: 40, value: dicPack.name });
  const elmPrice = numbers("Price", dicAll.most.price, dicPack.price);
  const elmWait = numbers("Again after", dicAll.most.wait, dicPack.wait);
  const elmOnce = toggle(dicPack.once === true, "Once for each player", () => undefined);
  const objGoods = await goods(dicAll.most, dicPack);
  const save = async () => {
    await post("/api/rewards/pack", { id: dicPack.id, name: elmName.value, price: Number(elmPrice.value), wait: Number(elmWait.value), once: elmOnce.checked, ...objGoods.read() });
    say("Saved.");
    location.hash = "#players/shop";
  };
  elmPage.append(
    make("a", { class: "back", href: "#players/shop" }, icon("chevron-left"), "Points and shop"),
    make("div", { class: "top" }, make("h1", {}, dicPack.id ? "Change the pack" : "A new pack")),
    card("", "", elmNamed, line("Price", "0 makes it a present.", elmPrice), line("Once for each player", "", elmOnce), line("Again after", "In hours.", elmWait)),
    ...objGoods.cards,
    make("div", { class: "foot" }, button("Save", save, "primary")),
  );
  return null;
}
