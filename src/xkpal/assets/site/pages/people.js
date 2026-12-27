/* The accounts of the site, and the addresses that are kept out. */

import { button, card, choice, copy, empty, form, line, make, open, say, sure, table, tabs } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { ago, when } from "/site/words.js";
import { face } from "/site/pages/players.js";

/** Shows an invitation. It can only be seen once. */
function invitation(strName, strInvite) {
  const strLink = `${location.origin}/#invite=${strInvite}`;
  return open(`An invitation for ${strName}`, (close) => [
    make("p", { class: "soft" }, "Send this link in a private message. It works once, for the next three days, and lets them choose their own password."),
    make("p", { class: "key" }, strLink),
    make("div", { class: "foot" }, button("Done", () => close()), button("Copy the link", () => copy(strLink), "primary")),
  ]);
}

export async function show(elmPage) {
  const elmBody = make("div", { class: "page" });
  let strTab = "people";

  const change = async (strPath, dicWhat, strWords = "") => {
    say((await post(strPath, dicWhat)).said || strWords);
    await read();
  };

  /** One account. */
  function row(dicOne, lstRoles) {
    const elmRole = dicOne.you || !dicOne.mine ? dicOne.role_name : choice(lstRoles, dicOne.role, `What ${dicOne.name} may do`, async (strRole) => {
      await change("/api/people/role", { id: dicOne.id, role: strRole }, "Saved.").catch(async (objError) => (await read(), Promise.reject(objError)));
    });
    const strNote = dicOne.stopped ? "Kept out for now" : dicOne.invited ? "Invited, not here yet" : dicOne.two_step ? "Two-step sign-in is on" : "Only a password";
    const again = async () => {
      if (!(await sure(`Invite ${dicOne.name} again?`, "The old password stops working, and two-step sign-in is turned off. They choose a new password with the link.", "Make a new link"))) return;
      const dicSaid = await post("/api/people/invite", { id: dicOne.id });
      await invitation(dicSaid.name, dicSaid.invite);
      await read();
    };
    const remove = async () => (await sure(`Remove ${dicOne.name}?`, "They are signed out everywhere and cannot come back.", "Remove", true)) && change("/api/people/remove", { id: dicOne.id }, "Removed.");
    return [
      make("div", { class: "who" }, face(dicOne.name), make("div", { class: "words" }, make("span", { translate: dicOne.you ? null : "no" }, dicOne.you ? `${dicOne.name} (you)` : dicOne.name), make("small", { class: "soft" }, strNote))),
      elmRole,
      ago(dicOne.seen),
      make("div", { class: "controls" }, ...(dicOne.you || !dicOne.mine ? [] : [button("New link", again), button(dicOne.stopped ? "Let in" : "Keep out", () => change("/api/people/stop", { id: dicOne.id, stopped: !dicOne.stopped }, "Saved.")), button("Remove", remove)])),
    ];
  }

  /** The managers on other computers that are linked to this one. There is nothing to show while that is off. */
  function managers(lstAll) {
    const end = async (dicOne) => (await sure(`End the link to ${dicOne.name}?`, "It cannot see or do anything here any more. A new link needs a code from the app.", "End the link", true)) && change("/api/managers/remove", { id: dicOne.id }, "The link was ended.");
    const lstRows = lstAll.map((dicOne) => [
      make("div", { class: "words" }, make("span", { translate: dicOne.you ? null : "no" }, dicOne.you ? `${dicOne.name} (you)` : dicOne.name), make("small", { class: "soft" }, dicOne.stopped ? "Kept out for now" : dicOne.address)),
      dicOne.role_name,
      ago(dicOne.seen),
      make("div", { class: "controls" }, ...(dicOne.you || !dicOne.mine ? [] : [button(dicOne.stopped ? "Let in" : "Keep out", () => change("/api/managers/stop", { id: dicOne.id, stopped: !dicOne.stopped }, "Saved.")), button("End the link", () => end(dicOne))])),
    ]);
    return lstRows.length ? card("Other managers", "The same app on other computers. They see this server on their page Servers.", table(["Name", "May do", "Last here", ""], lstRows)) : "";
  }

  async function read() {
    if (strTab === "blocks") {
      const lstBlocks = await get("/api/blocks");
      const lstRows = lstBlocks.map((dicOne) => [dicOne.network.replace(/\/32$/, ""), dicOne.by ? `${dicOne.why}, by ${dicOne.by}` : dicOne.why, when(dicOne.until), make("div", { class: "controls" }, button("Let in", () => change("/api/blocks/lift", { network: dicOne.network }, "It may use the site again.")))]);
      elmBody.replaceChildren(card("Addresses that are kept out", "Wrong passwords and programs that look for holes land here by themselves.", lstRows.length ? table(["Address", "Why", "Until", ""], lstRows) : empty("shield-check", "Nobody is kept out"), make("div", { class: "foot" }, button("Block an address", block))));
      return;
    }
    const [dicAll, lstManagers] = await Promise.all([get("/api/people"), get("/api/managers")]);
    const lstRoles = dicAll.roles.filter((dicRole) => dicRole.mine).map((dicRole) => [dicRole.id, dicRole.name]);
    elmBody.replaceChildren(
      card("", "", table(["Name", "May do", "Last here", ""], dicAll.people.map((dicOne) => row(dicOne, lstRoles))), make("div", { class: "foot" }, button("Invite somebody", () => invite(lstRoles), "primary"))),
      managers(lstManagers),
      card("What each list allows", "Your own lists are made in the app, under Remote control.", ...dicAll.roles.map((dicRole) => line(dicRole.name, dicRole.rights.join(" · ")))),
    );
  }

  async function invite(lstRoles) {
    const dicSaid = await form("Invite somebody", "You get a link to send them.", [{ name: "name", label: "Name", maxlength: 40 }, { name: "role", label: "May do", choices: lstRoles }], "Make the link");
    if (!dicSaid?.name.trim()) return;
    const dicNew = await post("/api/people/add", { name: dicSaid.name.trim(), role: dicSaid.role });
    await invitation(dicNew.name, dicNew.invite);
    await read();
  }

  async function block() {
    const lstTimes = [["1", "1 hour"], ["24", "1 day"], ["168", "1 week"], ["720", "30 days"], ["8760", "1 year"]];
    const dicSaid = await form("Block an address", "It cannot open this site until the time is over.", [{ name: "address", label: "Address", placeholder: "203.0.113.9", maxlength: 60 }, { name: "hours", label: "How long", choices: lstTimes, value: "24" }], "Block", true);
    if (dicSaid) await change("/api/blocks/add", { address: dicSaid.address, hours: Number(dicSaid.hours) });
  }

  const elmTabs = tabs([["people", "Accounts"], ["blocks", "Kept out"]], strTab, (strChosen) => {
    strTab = strChosen;
    read().catch((objError) => say(objError.message, true));
  });
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "People"), elmTabs), elmBody);
  await read();
}
