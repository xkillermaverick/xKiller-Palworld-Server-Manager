/* The page where the owner manages customers: who rents which server, with how many players, and until when. */

import { button, card, choice, empty, field, icon, line, make, open, say, sure, table, toggle } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { ago, count, day } from "/site/words.js";
import { invitation } from "/site/pages/invitation.js";
import { enter } from "/site/pages/license.js";
import { face } from "/site/pages/players.js";
import { letters } from "/site/pages/letters.js";
import { shopCard } from "/site/pages/shop.js";

const MONTH = 30 * 86400;

/** A moment as the day a date field wants, and back. A paid day counts to its end. */
const asDay = (dblAt) => {
  const dtmAt = new Date(dblAt * 1000);
  return `${dtmAt.getFullYear()}-${String(dtmAt.getMonth() + 1).padStart(2, "0")}-${String(dtmAt.getDate()).padStart(2, "0")}`;
};
const asMoment = (strDay) => (strDay ? new Date(`${strDay}T23:59:59`).getTime() / 1000 : 0);

/** The plan of a customer, or an empty one for a new customer. Gives what was typed, or nothing. */
function plan(dicOne, lstServers) {
  return open(dicOne ? dicOne.name : "New customer", (close) => {
    const setChosen = new Set(dicOne?.servers.map((dicServer) => dicServer.id));
    const objName = field("Name", { maxlength: 40, value: dicOne?.name ?? "" });
    const objEmail = field("Email address", { type: "email", maxlength: 254, value: dicOne?.email ?? "" });
    const objPlayers = field("Players per server", { type: "number", min: 0, max: 1000, value: dicOne?.players ?? 32 }, "0 means no limit.");
    const objPeople = field("People they can invite", { type: "number", min: 0, max: 100, value: dicOne?.people ?? 5 });
    const limit = (strName, strLabel, strHelp) => field(strLabel, { type: "number", min: 0, value: dicOne?.limits[strName] ?? 0 }, strHelp);
    const dicLimits = {
      memory: limit("memory", "Memory, GB", "Above it for ten minutes, the server restarts after a warning."),
      cores: limit("cores", "Processor cores"),
      disk: limit("disk", "Disk space, GB", "For the world and its backups."),
      backups: limit("backups", "Backups"),
    };
    const elmLimits = make("details", { class: "limits", open: Object.values(dicOne?.limits ?? {}).some(Boolean) }, make("summary", {}, icon("chevron-right"), "More limits"), make("p", { class: "soft" }, "For each server. 0 means no limit."), make("div", { class: "pair" }, ...Object.values(dicLimits).map((objOne) => objOne.elmAll)));
    const objUntil = field("Paid until", { type: "date", value: dicOne ? (dicOne.until ? asDay(dicOne.until) : "") : asDay(Date.now() / 1000 + MONTH) }, "Leave empty for no end.");
    const lstFree = lstServers.filter((dicServer) => !dicServer.customer || dicServer.customer === dicOne?.id);
    const elmServers = make(
      "fieldset",
      { class: "servers" },
      make("legend", {}, "Servers"),
      ...lstFree.map((dicServer) => {
        const elmSwitch = toggle(setChosen.has(dicServer.id), dicServer.name, (blnOn) => (blnOn ? setChosen.add(dicServer.id) : setChosen.delete(dicServer.id)));
        return make("label", { class: "line" }, make("span", { translate: "no" }, dicServer.name), elmSwitch);
      }),
      lstFree.length ? null : make("p", { class: "soft" }, "Every server is taken."),
    );
    const elmForm = make("form", { method: "dialog", novalidate: true }, dicOne ? null : objName.elmAll, objEmail.elmAll, elmServers, objUntil.elmAll, objPlayers.elmAll, objPeople.elmAll, elmLimits);
    elmForm.append(make("div", { class: "foot" }, button("Cancel", () => close()), make("button", { type: "submit", class: "button primary" }, dicOne ? "Save" : "Create link")));
    elmForm.addEventListener("submit", (objEvent) => {
      objEvent.preventDefault();
      close({ id: dicOne?.id, name: objName.elmInput.value.trim(), email: objEmail.elmInput.value.trim(), servers: [...setChosen], players: Number(objPlayers.elmInput.value), people: Number(objPeople.elmInput.value), until: asMoment(objUntil.elmInput.value), ...Object.fromEntries(Object.entries(dicLimits).map(([strName, objOne]) => [strName, Number(objOne.elmInput.value)])) });
    });
    return [elmForm];
  });
}

export async function show(elmPage, objSite) {
  const elmBody = make("div", { class: "page" });

  const change = async (strPath, dicWhat, strWords) => {
    await post(strPath, dicWhat);
    say(strWords);
    await read();
  };

  /** One customer. */
  function row(dicOne, lstServers) {
    const edit = async () => {
      const dicPlan = await plan(dicOne, lstServers);
      if (dicPlan) await change("/api/customers/change", dicPlan, "Saved.");
    };
    const pause = async () => {
      if (dicOne.stopped || (await sure(`Pause ${dicOne.name}?`, "Their servers close after a minute. The worlds stay.", "Pause", true))) {
        await change("/api/customers/pause", { id: dicOne.id, paused: !dicOne.stopped }, "Saved.");
      }
    };
    const again = async () => {
      if (!(await sure(`Invite ${dicOne.name} again?`, "The old password and two-step sign-in stop working.", "Create new link"))) return;
      const dicSaid = await post("/api/customers/invite", { id: dicOne.id });
      await invitation(dicSaid.name, dicSaid.invite, dicSaid.sent);
      await read();
    };
    const look = async () => {
      await post("/api/customers/look", { id: dicOne.id });
      location.hash = "";
      await objSite.renew();
      objSite.news.turn();
    };
    const remove = async () => (await sure(`Remove ${dicOne.name}?`, "Their accounts are deleted. The servers and worlds stay.", "Remove", true)) && change("/api/customers/remove", { id: dicOne.id }, "Removed.");
    const strNote = dicOne.invited ? "Invited" : `Last seen: ${ago(dicOne.seen)}`;
    return [
      make("div", { class: "who" }, face(dicOne.name), make("div", { class: "words" }, make("span", { translate: "no" }, dicOne.name), make("small", { class: "soft" }, strNote))),
      make("span", { translate: "no" }, dicOne.servers.map((dicServer) => dicServer.name).join(", ") || (dicOne.waiting ? "" : "–"), dicOne.waiting ? make("span", { class: "pill warning", translate: "yes" }, "Waiting for a server") : null),
      dicOne.paused ? make("span", { class: "pill error" }, "Paused") : dicOne.until ? day(dicOne.until) : "No end",
      make("div", { class: "controls" }, button("Edit", edit), button("View as", look), button(dicOne.stopped ? "Resume" : "Pause", pause), button("Reset password", again), button("Remove", remove)),
    ];
  }

  async function add(lstServers) {
    const dicPlan = await plan(null, lstServers);
    if (!dicPlan) return;
    const dicNew = await post("/api/customers/add", dicPlan);
    await invitation(dicNew.name, dicNew.invite, dicNew.sent);
    await read();
  }

  async function read() {
    const { customers: lstAll, servers: lstServers, ready: lstReady, shops: lstShops, ends: dblEnds, fetch: intFetch, mail: dicMail } = await get("/api/customers");
    const intFree = lstServers.filter((dicServer) => !dicServer.customer).length;
    const elmFoot = make("div", { class: "foot" }, make("span", { class: "soft" }, intFree ? count(intFree, "free server") : ""), button("New customer", () => add(lstServers), "primary"));
    const enterKey = async () => (await enter()) && read();
    const elmLicense = dblEnds ? card("Commercial license", `Without one, this page stops on ${day(dblEnds)}.`, make("div", { class: "foot" }, button("Enter product key", enterKey, "primary"))) : null;
    const elmFetch = choice([0, 7, 14, 30, 90].map((intDays) => [String(intDays), intDays ? count(intDays, "day") : "Off"]), String(intFetch), "Download the world after the end", (strDays) => change("/api/customers/fetch", { days: Number(strDays) }, "Saved."));
    elmBody.replaceChildren(...(elmLicense ? [elmLicense] : []), card("", "", lstAll.length ? table(["Name", "Servers", "Paid until", ""], lstAll.map((dicOne) => row(dicOne, lstServers))) : empty("users-round", "No customers yet", "Each customer only sees the servers they rent."), elmFoot), shopCard(lstShops, lstServers, lstReady, read), letters(dicMail, read), card("", "", line("Download the world after the end", "Customers who stop paying can still sign in and take their world along.", elmFetch)));
  }

  elmPage.append(make("h1", {}, "Customers"), elmBody);
  await read();
}
