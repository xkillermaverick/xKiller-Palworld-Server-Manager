/* The accounts of the site, and the addresses that are kept out. */

import { button, card, choice, empty, form, line, make, say, sure, table, tabs } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { ago, date, when } from "/site/words.js";
import { invitation } from "/site/pages/invitation.js";
import { face } from "/site/pages/players.js";

/** Which role somebody has on each of the other servers. Gives what was chosen, or nothing. */
function elsewhere(dicOne, lstServers, lstRoles) {
  const lstAsked = lstServers.map((dicServer) => ({ name: dicServer.id, label: dicServer.name, choices: [["", "No access"], ...lstRoles], value: dicOne.servers[dicServer.id] ?? "" }));
  return form(`Servers of ${dicOne.name}`, "", lstAsked, "Save");
}

export async function show(elmPage) {
  const elmBody = make("div", { class: "page" });
  let strTab = "people";

  const change = async (strPath, dicWhat, strWords = "") => {
    say((await post(strPath, dicWhat)).said || strWords);
    await read();
  };

  /** One account. */
  function row(dicOne, lstRoles, lstServers) {
    const elmRole = dicOne.you || !dicOne.mine ? dicOne.role_name : choice(lstRoles, dicOne.role, `Role of ${dicOne.name}`, async (strRole) => {
      await change("/api/people/role", { id: dicOne.id, role: strRole }, "Saved.").catch(async (objError) => (await read(), Promise.reject(objError)));
    });
    const strNote = dicOne.stopped ? "Suspended" : dicOne.ended ? "Access has ended" : dicOne.ends ? `Access until ${date(dicOne.ends)}` : dicOne.invited ? "Invited" : dicOne.two_step ? "Two-step sign-in is on" : "Password only";
    const again = async () => {
      if (!(await sure(`Invite ${dicOne.name} again?`, "The old password and two-step sign-in stop working.", "Create new link"))) return;
      const dicSaid = await post("/api/people/invite", { id: dicOne.id });
      await invitation(dicSaid.name, dicSaid.invite);
      await read();
    };
    const until = async () => {
      const strDay = (dtmDay) => `${dtmDay.getFullYear()}-${String(dtmDay.getMonth() + 1).padStart(2, "0")}-${String(dtmDay.getDate()).padStart(2, "0")}`;
      const dicChosen = await form(`Access of ${dicOne.name}`, "Leave it empty for no end.", [{ name: "day", label: "Last day", type: "date", min: strDay(new Date()), value: dicOne.ends ? strDay(new Date(dicOne.ends * 1000)) : "" }], "Save");
      if (dicChosen) await change("/api/people/ends", { id: dicOne.id, ends: dicChosen.day ? new Date(`${dicChosen.day}T23:59:59`).getTime() / 1000 : 0 }, "Saved.");
    };
    const remove = async () => (await sure(`Remove ${dicOne.name}?`, "They are signed out everywhere and cannot come back.", "Remove", true)) && change("/api/people/remove", { id: dicOne.id }, "Removed.");
    const servers = async () => {
      const dicChosen = await elsewhere(dicOne, lstServers, lstRoles);
      if (dicChosen) await change("/api/people/servers", { id: dicOne.id, servers: dicChosen }, "Saved.");
    };
    return [
      make("div", { class: "who" }, face(dicOne.name), make("div", { class: "words" }, make("span", { translate: dicOne.you ? null : "no" }, dicOne.you ? `${dicOne.name} (you)` : dicOne.name), make("small", { class: "soft" }, strNote))),
      elmRole,
      ago(dicOne.seen),
      make("div", { class: "controls" }, ...(dicOne.you || !dicOne.mine ? [] : [lstServers.length ? button("Servers", servers) : null, button("Reset password", again), button("Last day", until), button(dicOne.stopped ? "Allow" : "Suspend", () => change("/api/people/stop", { id: dicOne.id, stopped: !dicOne.stopped }, "Saved.")), button("Remove", remove)])),
    ];
  }

  /** The managers on other computers that are linked to this one. There is nothing to show while that is off. */
  function managers(lstAll) {
    const end = async (dicOne) => (await sure(`Unlink ${dicOne.name}?`, "It cannot see or do anything here any more.", "Unlink", true)) && change("/api/managers/remove", { id: dicOne.id }, "Unlinked.");
    const lstRows = lstAll.map((dicOne) => [
      make("div", { class: "words" }, make("span", { translate: dicOne.you ? null : "no" }, dicOne.you ? `${dicOne.name} (you)` : dicOne.name), make("small", { class: "soft" }, dicOne.stopped ? "Suspended" : dicOne.address)),
      dicOne.role_name,
      ago(dicOne.seen),
      make("div", { class: "controls" }, ...(dicOne.you || !dicOne.mine ? [] : [button(dicOne.stopped ? "Allow" : "Suspend", () => change("/api/managers/stop", { id: dicOne.id, stopped: !dicOne.stopped }, "Saved.")), button("Unlink", () => end(dicOne))])),
    ]);
    return lstRows.length ? card("Other managers", "The same app on other computers.", table(["Name", "Role", "Last seen", ""], lstRows)) : "";
  }

  async function read() {
    if (strTab === "blocks") {
      const lstBlocks = await get("/api/blocks");
      const lstRows = lstBlocks.map((dicOne) => [dicOne.network.replace(/\/32$/, ""), dicOne.by ? `${dicOne.why}, by ${dicOne.by}` : dicOne.why, when(dicOne.until), make("div", { class: "controls" }, button("Unblock", () => change("/api/blocks/lift", { network: dicOne.network }, "Unblocked.")))]);
      elmBody.replaceChildren(card("Blocked addresses", "", lstRows.length ? table(["Address", "Why", "Until", ""], lstRows) : empty("shield-check", "Nobody is blocked"), make("div", { class: "foot" }, button("Block address", block))));
      return;
    }
    const [dicAll, lstManagers] = await Promise.all([get("/api/people"), get("/api/managers")]);
    const lstRoles = dicAll.roles.filter((dicRole) => dicRole.mine).map((dicRole) => [dicRole.id, dicRole.name]);
    elmBody.replaceChildren(
      card("", "", table(["Name", "Role", "Last seen", ""], dicAll.people.map((dicOne) => row(dicOne, lstRoles, dicAll.servers))), make("div", { class: "foot" }, button("Invite", () => invite(lstRoles), "primary"))),
      managers(lstManagers),
      card("Roles", "Make your own in the app.", ...dicAll.roles.map((dicRole) => line(dicRole.name, dicRole.rights.join(" · ")))),
    );
  }

  async function invite(lstRoles) {
    const dicSaid = await form("Invite", "You get a link to send them.", [{ name: "name", label: "Name", maxlength: 40 }, { name: "role", label: "Role", choices: lstRoles }], "Create link");
    if (!dicSaid?.name.trim()) return;
    const dicNew = await post("/api/people/add", { name: dicSaid.name.trim(), role: dicSaid.role });
    await invitation(dicNew.name, dicNew.invite);
    await read();
  }

  async function block() {
    const lstTimes = [["1", "1 hour"], ["24", "1 day"], ["168", "1 week"], ["720", "30 days"], ["8760", "1 year"]];
    const dicSaid = await form("Block address", "It cannot open this site until the time is over.", [{ name: "address", label: "Address", placeholder: "203.0.113.9", maxlength: 60 }, { name: "hours", label: "Duration", choices: lstTimes, value: "24" }], "Block", true);
    if (dicSaid) await change("/api/blocks/add", { address: dicSaid.address, hours: Number(dicSaid.hours) });
  }

  const elmTabs = tabs([["people", "Accounts"], ["blocks", "Blocked"]], strTab, (strChosen) => {
    strTab = strChosen;
    read().catch((objError) => say(objError.message, true));
  });
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "People"), elmTabs), elmBody);
  await read();
}
