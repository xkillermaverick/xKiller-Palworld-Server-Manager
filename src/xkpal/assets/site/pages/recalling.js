/* Asks which older copy a player comes back out of, and what of them. The save editor and the backups both need it. */

import { button, choice, line, make, open, toggle } from "/site/dom.js";
import { when } from "/site/words.js";

// What can come back out of an older copy, and what that means.
const RECALLED = {
  character: ["Character", "Level, points, technology, everything done so far, and the place."],
  pals: ["Pals", "Those that are gone come back. Pals in a base belong to the guild and stay as they are."],
  items: ["Items", "The bags become what they were. What is in them now is gone."],
};

/** The chosen copy and parts, or nothing when somebody changed their mind. */
export async function askWhatReturns(strName, lstCopies) {
  if (!lstCopies.length) throw new Error("This player is in no older copy of the world.");
  const setParts = new Set(Object.keys(RECALLED));
  const elmCopy = choice(lstCopies.map((dicOne) => [dicOne.id, when(dicOne.at), "no"]), lstCopies[0].id, "The copy from");
  const blnDo = await open(`Bring back ${strName}`, (close) => {
    const elmGo = button("Bring back", () => close(true), "primary");
    const lstParts = Object.entries(RECALLED).map(([strPart, [strTitle, strHelp]]) =>
      line(strTitle, strHelp, toggle(true, strTitle, (blnOn) => (setParts[blnOn ? "add" : "delete"](strPart), (elmGo.disabled = !setParts.size)))),
    );
    return [line("The copy from", "", elmCopy), ...lstParts, make("div", { class: "foot" }, button("Cancel", () => close(false)), elmGo)];
  });
  return blnDo ? { copy: elmCopy.value, parts: [...setParts] } : null;
}
