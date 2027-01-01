/* The link that lets somebody choose a password. */

import { button, copy, make, open } from "/site/dom.js";

/** Shows an invitation. It can only be seen once. */
export function invitation(strName, strInvite, blnSent = false) {
  const strLink = `${location.origin}/control#invite=${strInvite}`;
  return open(`Invitation for ${strName}`, (close) => [
    make("p", { class: "soft" }, "It works once and for 7 days."),
    blnSent ? make("p", { class: "soft" }, "An email with it is on its way.") : null,
    make("p", { class: "key" }, strLink),
    make("div", { class: "foot" }, button("Done", () => close()), button("Copy link", () => copy(strLink), "primary")),
  ]);
}
