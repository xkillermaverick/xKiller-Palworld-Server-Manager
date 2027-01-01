/* The card about the emails to customers: on or off, and the words of each one. */

import { button, card, field, line, make, open, say, toggle } from "/site/dom.js";
import { post } from "/site/link.js";

/** The words of one email. Gives them, nothing at all, or empty ones to go back to the usual words. */
const edit = (dicOne) =>
  open(dicOne.title, (close) => {
    const objSubject = field("Subject", { maxlength: 150, value: dicOne.subject });
    const objText = field("Text", { rows: 12, maxlength: 4000 });
    objText.elmInput.value = dicOne.text;
    const elmForm = make("form", { method: "dialog", novalidate: true }, objSubject.elmAll, objText.elmAll, make("p", { class: "soft" }, "Filled in for you:", " ", make("span", { translate: "no" }, dicOne.gaps.join(" "))));
    elmForm.append(make("div", { class: "foot" }, dicOne.own ? button("Usual words", () => close({ subject: "", text: "" })) : null, button("Cancel", () => close()), make("button", { type: "submit", class: "button primary" }, "Save")));
    elmForm.addEventListener("submit", (objEvent) => {
      objEvent.preventDefault();
      close({ subject: objSubject.elmInput.value, text: objText.elmInput.value });
    });
    return [elmForm];
  });

/** The whole card. `fncRead` reads the page again. */
export function letters(dicMail, fncRead) {
  const turn = async (blnOn) => {
    await post("/api/customers/mail", { on: blnOn });
    await fncRead();
  };
  const change = async (dicOne) => {
    const dicNew = await edit(dicOne);
    if (!dicNew) return;
    await post("/api/customers/letter", { id: dicOne.id, ...dicNew });
    say("Saved.");
    await fncRead();
  };
  const lstLetters = dicMail.letters.map((dicOne) => line(dicOne.title, make("span", { translate: "no" }, dicOne.subject), button("Edit", () => change(dicOne))));
  return card("", "", line("Emails to customers", "To everybody whose email address you fill in.", toggle(dicMail.on, "Emails to customers", turn)), dicMail.on && !dicMail.ready ? make("p", { class: "wrong" }, "Fill in the mail server in the app first: Alerts, Email.") : null, ...(dicMail.on ? lstLetters : []));
}
