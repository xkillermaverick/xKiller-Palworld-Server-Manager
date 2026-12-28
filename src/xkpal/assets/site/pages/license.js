/* The commercial license: the field for a product key, the reminder, and the report of a false alarm. */

import { button, field, make, open, say } from "/site/dom.js";
import { post } from "/site/link.js";

/** Asks for a product key. Says if one was entered. */
export async function enter() {
  const strKey = await open("Commercial license", (close) => {
    const { elmInput, elmAll } = field("Product key", { name: "key", maxlength: 600, spellcheck: "false", required: true });
    const elmForm = make("form", { method: "dialog", novalidate: true }, elmAll);
    elmForm.append(make("div", { class: "foot" }, button("Cancel", () => close()), make("button", { type: "submit", class: "button primary" }, "Activate")));
    elmForm.addEventListener("submit", (objEvent) => {
      objEvent.preventDefault();
      if (elmInput.value.trim()) close(elmInput.value.trim());
    });
    return [elmForm];
  });
  if (!strKey) return false;
  try {
    await post("/api/license/use", { key: strKey });
  } catch (objError) {
    say(objError.message, true);
    return enter();
  }
  say("Your commercial license is active.");
  return true;
}

/** Shows what came with the sign-in. Whoever is no business can report a false alarm from here. */
export async function remind({ words: strWords, report: blnReport, sent: blnSent }) {
  const strChosen = await open("Commercial use", (close) => [
    make("p", { class: "soft" }, strWords),
    make(
      "div",
      { class: "foot" },
      blnReport ? button("Not a business", () => close("false"), "apart") : null,
      button("Close", () => close()),
      button("Enter product key", () => close("key"), "primary"),
    ),
  ]);
  if (strChosen === "false" && (await report(blnSent))) return;
  await post("/api/license/read");
  if (strChosen === "key") await enter();
}

/** Says that this is no business. Shows first what is sent, if anything is. Says if somebody did. */
async function report(blnSent) {
  if (!blnSent) {
    await post("/api/license/report", { note: "" });
    say("You will not be reminded again.");
    return true;
  }
  const strNote = await open("Report a false alarm", (close) => {
    const { elmInput, elmAll } = field("What is the server for? (optional)", { name: "note", maxlength: 300 });
    const elmForm = make(
      "form",
      { method: "dialog", novalidate: true },
      make("p", { class: "soft" }, "xKillerMaverick looks at it himself. He gets this install's ID and what the app found. Until then you are not reminded."),
      elmAll,
      make("div", { class: "foot" }, button("Close", () => close()), make("button", { type: "submit", class: "button primary" }, "Send")),
    );
    elmForm.addEventListener("submit", (objEvent) => {
      objEvent.preventDefault();
      close(elmInput.value.trim());
    });
    return [elmForm];
  });
  if (typeof strNote !== "string") return false;
  await post("/api/license/report", { note: strNote });
  say("Your report is on its way.");
  return true;
}
