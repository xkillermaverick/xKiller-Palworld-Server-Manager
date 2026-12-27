/* Somebody's own account: the password, two-step sign-in, and where they are signed in. */

import { button, card, copy, field, form, icon, line, make, open, say, sure } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { ago } from "/site/words.js";
import { shown } from "/site/speech.js";

/** Shows the spare codes. They can only be seen now. */
function spares(lstCodes) {
  return open("Keep these codes", (close) => [
    make("p", { class: "soft" }, "Each one lets you in once if your phone is lost. They are shown only now."),
    make("div", { class: "spares key" }, ...lstCodes.map((strOne) => make("span", {}, strOne))),
    make("div", { class: "foot" }, button("Copy them", () => copy(lstCodes.join("\n"))), button("I kept them", () => close(), "primary")),
  ]);
}

/** Turns two-step sign-in on: the square for the phone, then the first code from it. */
async function begin(objSite) {
  const dicKey = await post("/api/me/two-step/begin", {});
  const lstCodes = await open("Two-step sign-in", (close) => {
    const { elmInput, elmAll } = field("The six digits it shows", { inputmode: "numeric", autocomplete: "one-time-code", maxlength: 7 });
    const elmWrong = make("p", { class: "wrong", role: "alert" });
    const elmForm = make("form", { method: "dialog" }, elmAll, elmWrong, make("div", { class: "foot" }, button("Cancel", () => close()), make("button", { type: "submit", class: "button primary" }, "Turn it on")));
    elmForm.addEventListener("submit", async (objEvent) => {
      objEvent.preventDefault();
      try {
        close((await post("/api/me/two-step/confirm", { code: elmInput.value })).spares);
      } catch (objError) {
        elmWrong.textContent = shown(objError.message);
        elmInput.select();
      }
    });
    return [
      make("p", { class: "soft" }, "Scan this with an app for codes, such as Apple Passwords, Google Authenticator or Aegis. On this phone, open it directly."),
      dicKey.picture ? make("img", { class: "square", src: dicKey.picture, alt: "The square to scan", width: 190, height: 190 }) : null,
      make("p", {}, make("a", { href: dicKey.address }, "Open it on this device")),
      make("p", { class: "soft" }, "Or type this key:"),
      make("p", { class: "key" }, dicKey.key.match(/.{1,4}/g).join(" ")),
      elmForm,
    ].filter(Boolean);
  });
  if (!lstCodes) return;
  await spares(lstCodes);
  say("Two-step sign-in is on.");
  await objSite.renew();
}

export async function show(elmPage, objSite) {
  const dicMe = objSite.me;
  if (dicMe.linked) {
    // Another manager opened the site for its user. It has a key instead of a password, so there is nothing to change.
    elmPage.append(make("h1", { translate: "no" }, dicMe.name), card("Opened from another manager", "", line(dicMe.role, "What this manager may do here is decided in the app on the server's own computer.")));
    return;
  }
  const elmVisits = make("div", {});

  async function changePassword() {
    const lstAsked = [
      { name: "old", label: "Current password", type: "password", autocomplete: "current-password" },
      { name: "new", label: "New password", type: "password", autocomplete: "new-password", help: "At least 10 characters. A few words in a row work well." },
      { name: "again", label: "The new password again", type: "password", autocomplete: "new-password" },
    ];
    const dicSaid = await form("Change your password", "You are signed out everywhere else.", lstAsked, "Change it");
    if (!dicSaid) return;
    if (dicSaid.new !== dicSaid.again) throw new Error("The two new passwords are not the same.");
    await post("/api/me/password", { old: dicSaid.old, new: dicSaid.new });
    say("Your password was changed.");
    await readVisits();
  }

  async function endTwoStep() {
    if (!(await sure("Turn two-step sign-in off?", "Then the password alone is enough to get in.", "Turn it off", true))) return;
    await post("/api/me/two-step/end", {});
    await objSite.renew();
  }

  async function readVisits() {
    const lstVisits = await get("/api/me/visits");
    const end = async (strId) => {
      await post("/api/me/visits/end", { id: strId });
      await readVisits();
    };
    elmVisits.replaceChildren(
      ...lstVisits.map((dicOne) => line(dicOne.browser, `${dicOne.address}, ${dicOne.here ? "this browser" : ago(dicOne.seen).toLowerCase()}`, dicOne.here ? null : button("Sign out", () => end(dicOne.id)))),
      lstVisits.length > 1 ? make("div", { class: "foot" }, button("Sign out everywhere else", () => end(""))) : "",
    );
  }

  const leave = async () => {
    await post("/api/sign-out", {});
    location.replace("/");
  };
  const strHelp = dicMe.two_step ? `On. ${dicMe.spares} spare codes are left.` : "After the password, the site asks for a code from your phone. A stolen password alone is not enough then.";
  elmPage.append(
    make("div", { class: "top" }, make("h1", { translate: "no" }, dicMe.name), make("span", { class: "soft" }, dicMe.role), button("Sign out", leave, "", "log-out")),
    dicMe.needs_two_step ? make("div", { class: "card who" }, icon("lock"), make("p", {}, "This site needs two-step sign-in. Turn it on to see the rest.")) : "",
    card(
      "Signing in",
      "",
      line("Password", "Yours alone. Nobody at the server can read it.", button("Change it", changePassword)),
      line("Two-step sign-in", strHelp, dicMe.two_step ? button("Turn it off", endTwoStep) : button("Turn it on", () => begin(objSite), "primary")),
    ),
    card("Language", "", line("Language of this site", "Only for you, on this device.", objSite.languages())),
    card("Where you are signed in", "", elmVisits),
  );
  await readVisits();
}
