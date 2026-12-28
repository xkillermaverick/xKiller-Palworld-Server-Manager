/* The card about the owner's shop: which shops may send orders, and which servers they hand out. */

import { button, card, copy, field, line, make, open, say, toggle } from "/site/dom.js";
import { post } from "/site/link.js";
import { ago, count } from "/site/words.js";

const GUIDE = "https://github.com/xkillermaverick/xKiller-Palworld-Server-Manager/blob/main/docs/shop.md";

/** A text for another program, with a button that copies it. */
const toCopy = (strLabel, strText) =>
  make("div", { class: "named" }, make("span", {}, strLabel), make("div", { class: "copied" }, make("code", { class: "key", translate: "no" }, strText), button("Copy", () => copy(strText))));

/** Opened on the owner's own computer, the address in the bar is not the one a shop can use. */
const reachable = () => (location.protocol === "https:" ? null : make("p", { class: "wrong" }, "A shop cannot reach this address. Open this page with your https address."));

const guide = () => make("a", { class: "button", href: GUIDE, target: "_blank", rel: "noopener noreferrer" }, "Guide");

/** Chooses the servers for new orders. A server is handed out once, so nobody ever finds the world of somebody else. */
async function choose(lstServers, lstReady) {
  const setChosen = new Set(lstReady);
  const lstFree = lstServers.filter((dicServer) => !dicServer.customer);
  if (!lstFree.length) return open("Servers for new orders", (close) => [make("p", { class: "soft" }, "Every server is taken."), make("div", { class: "foot" }, button("Done", () => close(), "primary"))]);
  return open("Servers for new orders", (close) => [
    make("p", { class: "soft" }, "Choose servers that nobody has used yet."),
    make(
      "fieldset",
      { class: "servers", "aria-label": "Servers" },
      ...lstFree.map((dicServer) => make("label", { class: "line" }, make("span", { translate: "no" }, dicServer.name), toggle(setChosen.has(dicServer.id), dicServer.name, (blnOn) => (blnOn ? setChosen.add(dicServer.id) : setChosen.delete(dicServer.id))))),
    ),
    make("div", { class: "foot" }, button("Cancel", () => close()), button("Save", () => close([...setChosen]), "primary")),
  ]);
}

/** Stripe makes the secret, and the owner pastes it here. */
const stripe = (dicShop) =>
  open(dicShop.name, (close) => {
    const objKey = field("Signing secret", { type: "password", placeholder: "whsec_…", maxlength: 200, required: true });
    const elmForm = make("form", { method: "dialog" }, reachable(), toCopy("Webhook address", `${location.origin}/shop/stripe`), objKey.elmAll, toCopy("Page after the payment", `${location.origin}/control?order={CHECKOUT_SESSION_ID}`));
    elmForm.append(make("div", { class: "foot" }, guide(), button("Cancel", () => close()), make("button", { type: "submit", class: "button primary" }, "Save")));
    elmForm.addEventListener("submit", (objEvent) => {
      objEvent.preventDefault();
      close({ key: objKey.elmInput.value.trim() });
    });
    return elmForm;
  });

/** Every other shop gets a key from here. */
const other = (dicShop) =>
  open(dicShop.name, (close) => [
    reachable(),
    toCopy("Address", `${location.origin}/shop/${dicShop.id}`),
    dicShop.key ? make("p", { class: "soft" }, "A new key replaces the old one.") : null,
    make("div", { class: "foot" }, guide(), button("Cancel", () => close()), button(dicShop.key ? "New key" : "Create key", () => close({}), "primary")),
  ]);

const once = (strKey) => open("Your key", (close) => [make("p", { class: "soft" }, "It is only shown once."), toCopy("Key", strKey), make("div", { class: "foot" }, button("Done", () => close(), "primary"))]);

/** How a shop is doing. */
function state(dicShop) {
  if (!dicShop.on) return "";
  if (dicShop.problem) return dicShop.problem;
  return dicShop.heard ? `Last message: ${ago(dicShop.heard)}` : "Nothing arrived yet";
}

/** The whole card. `read` shows the page anew. */
export function shopCard(lstShops, lstServers, lstReady, read) {
  const elmReady = line(
    "Servers for new orders",
    lstReady.length ? count(lstReady.length, "server") : "None",
    button("Choose", async () => {
      const lstChosen = await choose(lstServers, lstReady);
      if (!lstChosen) return;
      await post("/api/shop/ready", { servers: lstChosen });
      say("Saved.");
      await read();
    }),
  );
  const lstLines = lstShops.map((dicShop) => {
    const setUp = async () => {
      const dicWith = await (dicShop.ours ? other(dicShop) : stripe(dicShop));
      if (!dicWith) return;
      const dicSaid = await post("/api/shop/key", { id: dicShop.id, ...dicWith });
      // Whoever sets it up wants it on.
      await post("/api/shop/switch", { id: dicShop.id, on: true });
      if (dicSaid.key) await once(dicSaid.key);
      else say("Saved.");
      await read();
    };
    const turn = async (blnOn) => {
      await post("/api/shop/switch", { id: dicShop.id, on: blnOn });
      await read();
    };
    const elmLine = line(dicShop.name, state(dicShop), button("Set up", setUp), dicShop.key ? toggle(dicShop.on, dicShop.name, turn) : null);
    if (dicShop.on && dicShop.problem) elmLine.querySelector("small").classList.add("wrong");
    return elmLine;
  });
  return card("Shop", "Paid orders become customers by themselves.", elmReady, ...lstLines);
}
