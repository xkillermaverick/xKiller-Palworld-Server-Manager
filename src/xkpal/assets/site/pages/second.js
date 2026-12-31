/* What waits for a second person, on top of the overview. */

import { button, card, line, say } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { ago } from "/site/words.js";

/** Draws the list into `elmPlace`. Nothing stands there while nothing waits. */
export async function waiting(elmPlace) {
  const lstAll = await get("/api/second");

  /** Agrees, refuses or takes back, and shows what is left. */
  async function answer(dicOne, blnYes) {
    try {
      say((await post("/api/second", { id: dicOne.id, yes: blnYes })).said);
    } finally {
      await waiting(elmPlace);
    }
  }

  /** Does what the second person agreed to. */
  async function finish(dicOne) {
    try {
      const dicSaid = await post(dicOne.ask.path, dicOne.ask.with, dicOne.server);
      say(dicSaid.said || "Done.");
    } finally {
      await waiting(elmPlace);
    }
  }

  /** What can be done with one of them. */
  function controls(dicOne) {
    if (!dicOne.mine) return [button("Refuse", () => answer(dicOne, false)), button("Agree", () => answer(dicOne, true), "primary")];
    return [button("Take back", () => answer(dicOne, false)), dicOne.agreed ? button("Do it", () => finish(dicOne), "primary") : null];
  }

  const strLook = JSON.stringify(lstAll.map((dicOne) => [dicOne.id, dicOne.agreed]));
  if (elmPlace.dataset.look === strLook) return; // Otherwise a button would be replaced while somebody presses it.
  elmPlace.dataset.look = strLook;
  const lstLines = lstAll.map((dicOne) => {
    const strState = dicOne.mine ? (dicOne.agreed ? `${dicOne.agreed} agreed` : "Nobody has agreed yet") : `${dicOne.who} asked ${ago(dicOne.at)}`;
    return line(dicOne.what, strState, ...controls(dicOne));
  });
  elmPlace.hidden = !lstLines.length;
  elmPlace.replaceChildren(card("Waiting for a second person", "", ...lstLines));
}
