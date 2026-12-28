/* The page where a customer invites friends to the servers they rent. */

import { button, card, choice, empty, form, line, make, say, sure, table } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { ago } from "/site/words.js";
import { invitation } from "/site/pages/invitation.js";
import { face } from "/site/pages/players.js";

export async function show(elmPage) {
  const elmBody = make("div", { class: "page" });

  const change = async (strPath, dicWhat, strWords) => {
    await post(strPath, dicWhat);
    say(strWords);
    await read();
  };

  /** One friend. */
  function row(dicOne, lstRoles) {
    const strNote = dicOne.stopped ? "Suspended" : dicOne.invited ? "Invited" : dicOne.two_step ? "Two-step sign-in is on" : "Password only";
    const again = async () => {
      if (!(await sure(`Invite ${dicOne.name} again?`, "The old password and two-step sign-in stop working.", "Create new link"))) return;
      const dicSaid = await post("/api/friends/invite", { id: dicOne.id });
      await invitation(dicSaid.name, dicSaid.invite);
      await read();
    };
    const remove = async () => (await sure(`Remove ${dicOne.name}?`, "They are signed out everywhere and cannot come back.", "Remove", true)) && change("/api/friends/remove", { id: dicOne.id }, "Removed.");
    return [
      make("div", { class: "who" }, face(dicOne.name), make("div", { class: "words" }, make("span", { translate: "no" }, dicOne.name), make("small", { class: "soft" }, strNote))),
      choice(lstRoles, dicOne.role, `Role of ${dicOne.name}`, (strRole) => change("/api/friends/role", { id: dicOne.id, role: strRole }, "Saved.")),
      ago(dicOne.seen),
      make("div", { class: "controls" }, button("Reset password", again), button(dicOne.stopped ? "Allow" : "Suspend", () => change("/api/friends/stop", { id: dicOne.id, stopped: !dicOne.stopped }, "Saved.")), button("Remove", remove)),
    ];
  }

  async function invite(lstRoles) {
    const dicSaid = await form("Invite", "You get a link to send them.", [{ name: "name", label: "Name", maxlength: 40 }, { name: "role", label: "Role", choices: lstRoles }], "Create link");
    if (!dicSaid?.name.trim()) return;
    const dicNew = await post("/api/friends/add", { name: dicSaid.name.trim(), role: dicSaid.role });
    await invitation(dicNew.name, dicNew.invite);
    await read();
  }

  async function read() {
    const dicAll = await get("/api/friends");
    const lstRoles = dicAll.roles.map((dicRole) => [dicRole.id, dicRole.name]);
    const lstRows = dicAll.people.map((dicOne) => row(dicOne, lstRoles));
    const elmInvite = button("Invite", () => invite(lstRoles), "primary");
    elmInvite.disabled = lstRows.length >= dicAll.most;
    elmBody.replaceChildren(
      card("", "", lstRows.length ? table(["Name", "Role", "Last seen", ""], lstRows) : empty("users-round", "Nobody invited yet"), make("div", { class: "foot" }, make("span", { class: "soft" }, `${lstRows.length} of ${dicAll.most}`), elmInvite)),
      card("Roles", "", ...dicAll.roles.map((dicRole) => line(dicRole.name, dicRole.rights.join(" · ")))),
    );
  }

  elmPage.append(make("h1", {}, "People"), elmBody);
  await read();
}
