/* Somebody's own account: the password, two-step sign-in, and where they are signed in. */

import { HOME, button, card, copy, field, form, icon, line, make, open, say, sure } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { ago } from "/site/words.js";
import { shown } from "/site/speech.js";

/** Shows the spare codes. They can only be seen now. */
function spares(lstCodes) {
  return open("Backup codes", (close) => [
    make("p", { class: "soft" }, "Each one works once. Keep them somewhere safe."),
    make("div", { class: "spares key" }, ...lstCodes.map((strOne) => make("span", {}, strOne))),
    make("div", { class: "foot" }, button("Copy", () => copy(lstCodes.join("\n"))), button("Done", () => close(), "primary")),
  ]);
}

/** Turns two-step sign-in on: the square for the phone, then the first code from it. */
async function begin(objSite) {
  const dicKey = await post("/api/me/two-step/begin", {});
  const lstCodes = await open("Two-step sign-in", (close) => {
    const { elmInput, elmAll } = field("Six-digit code", { inputmode: "numeric", autocomplete: "one-time-code", maxlength: 7 });
    const elmWrong = make("p", { class: "wrong", role: "alert" });
    const elmForm = make("form", { method: "dialog" }, elmAll, elmWrong, make("div", { class: "foot" }, button("Cancel", () => close()), make("button", { type: "submit", class: "button primary" }, "Turn on")));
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
      make("p", { class: "soft" }, "Scan this with your authenticator app."),
      dicKey.picture ? make("img", { class: "square", src: dicKey.picture, alt: "QR code", width: 190, height: 190 }) : null,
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
  if (dicMe.linked || dicMe.here) {
    // The app here or another manager opened the site. It has a key instead of a password, so there is nothing to change.
    elmPage.append(make("h1", dicMe.linked ? { translate: "no" } : {}, dicMe.name), card(dicMe.here ? "Opened from the app" : "Opened from another manager", "", line(dicMe.role, dicMe.here ? "No password is needed here." : "Its rights are set in the app.")));
    return;
  }
  const elmVisits = make("div", {});

  async function changePassword() {
    const lstAsked = [
      { name: "old", label: "Current password", type: "password", autocomplete: "current-password" },
      { name: "new", label: "New password", type: "password", autocomplete: "new-password", help: "At least 10 characters." },
      { name: "again", label: "Repeat new password", type: "password", autocomplete: "new-password" },
    ];
    const dicSaid = await form("Change password", "You are signed out everywhere else.", lstAsked, "Change");
    if (!dicSaid) return;
    if (dicSaid.new !== dicSaid.again) throw new Error("The two new passwords are not the same.");
    await post("/api/me/password", { old: dicSaid.old, new: dicSaid.new });
    say("Your password was changed.");
    await readVisits();
  }

  async function endTwoStep() {
    if (!(await sure("Turn two-step sign-in off?", "Then the password alone is enough to get in.", "Turn off", true))) return;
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
      lstVisits.length > 1 ? make("div", { class: "foot" }, button("Sign out other devices", () => end(""))) : "",
    );
  }

  const leave = async () => {
    await post("/api/sign-out", {});
    location.replace(HOME);
  };
  const dicCompany = dicMe.company;
  const connect = async () => location.assign((await post("/api/me/company", {})).address);
  const disconnect = async () => {
    await post("/api/me/company/end", {});
    await objSite.renew();
  };
  const elmCompany = dicCompany ? line(dicCompany.name || "Company sign-in", dicCompany.on ? "Connected." : "Sign in without a password here.", dicCompany.on ? (dicCompany.only ? null : button("Disconnect", disconnect)) : button("Connect", connect)) : "";
  const strHelp = dicMe.two_step ? `On. ${dicMe.spares} spare codes are left.` : "A code from the phone after the password.";
  elmPage.append(
    make("div", { class: "top" }, make("h1", { translate: "no" }, dicMe.name), make("span", { class: "soft" }, dicMe.role), button("Sign out", leave, "", "log-out")),
    dicMe.needs_two_step ? make("div", { class: "card who" }, icon("lock"), make("p", {}, "This site needs two-step sign-in.")) : "",
    card(
      "Signing in",
      "",
      dicCompany?.only ? "" : line("Password", "", button("Change", changePassword)),
      dicCompany?.only ? "" : line("Two-step sign-in", strHelp, dicMe.two_step ? button("Turn off", endTwoStep) : button("Turn on", () => begin(objSite), "primary")),
      elmCompany,
    ),
    card("Language", "Only for you, on this device.", objSite.languages()),
    card("Devices", "", elmVisits),
  );
  await readVisits();
}
