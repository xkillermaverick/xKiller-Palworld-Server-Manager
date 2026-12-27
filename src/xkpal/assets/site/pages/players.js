/* Who plays, who played before, and who may not join. */

import { button, card, empty, form, make, say, sure, table, tabs } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { ago, lasting, when } from "/site/words.js";

const SHADES = ["#0A6FE0", "#8944AB", "#C41E50", "#B96B00", "#1C7F92", "#5856D6", "#217A37", "#C2302A"];

/** The first letters of a name in a circle, always in the same color for the same name. */
export function face(strName) {
  const lstWords = strName.trim().split(/\s+/);
  const lstLetters = lstWords.length > 1 ? [[...lstWords[0]][0], [...lstWords[1]][0]] : [...(lstWords[0] || "?")].slice(0, 2);
  const elmFace = make("span", { class: "face", "aria-hidden": "true" }, lstLetters.join("").toUpperCase());
  // Every letter is mixed in well, so names that look alike still get different colors.
  const intMixed = [...strName].reduce((intSum, strOne) => Math.imul(intSum ^ strOne.codePointAt(0), 16777619), 2166136261);
  elmFace.style.background = SHADES[((intMixed ^ (intMixed >>> 13)) >>> 0) % SHADES.length];
  return elmFace;
}

const TIMES = [["0", "For good"], ["1", "1 hour"], ["24", "1 day"], ["72", "3 days"], ["168", "1 week"], ["720", "30 days"]];

export async function show(elmPage, objSite) {
  const elmBody = make("div", {});
  let strTab = "now";
  let dicKnown = { now: [], past: [] };
  let lstBans = [];

  const read = async () => {
    dicKnown = await get("/api/players");
    if (objSite.may("ban")) lstBans = await get("/api/bans");
    fill();
  };
  const act = async (strAction, dicWith) => {
    say((await post("/api/act", { action: strAction, with: dicWith })).said);
    await read();
  };

  /** Removes somebody from the game for now. */
  async function kick(dicOne) {
    const dicSaid = await form(`Kick ${dicOne.name}?`, "They can join again right away.", [{ name: "reason", label: "Reason", maxlength: 200, placeholder: "Shown to the player" }], "Kick");
    if (dicSaid) await act("kick", { player: dicOne.id, reason: dicSaid.reason });
  }

  /** Bans somebody. Works for players who are gone as well. */
  async function ban(dicOne) {
    const lstAsked = [{ name: "hours", label: "How long", choices: TIMES }, { name: "reason", label: "Reason", maxlength: 200 }];
    if (!dicOne) lstAsked.unshift({ name: "id", label: "The player's ID", placeholder: "steam_76561198000000000", maxlength: 80 });
    const dicSaid = await form(dicOne ? `Ban ${dicOne.name}?` : "Ban somebody who is not here", "They cannot join until the ban ends.", lstAsked, "Ban", true);
    if (!dicSaid) return;
    say((await post("/api/bans/add", { id: dicOne?.id ?? dicSaid.id, name: dicOne?.name ?? "", hours: Number(dicSaid.hours), reason: dicSaid.reason })).said || "Banned.");
    await read();
  }

  const who = (dicOne) => make("div", { class: "who" }, face(dicOne.name), make("div", { class: "words" }, make("span", { translate: "no" }, dicOne.name), make("small", { class: "soft", translate: "no" }, dicOne.id)));
  const controls = (dicOne, blnNow) => make("div", { class: "controls" }, blnNow && objSite.may("kick") ? button("Kick", () => kick(dicOne)) : null, objSite.may("ban") ? button("Ban", () => ban(dicOne)) : null);

  /** Fills the page with the list that is chosen. */
  function fill() {
    if (strTab === "now") {
      elmBody.replaceChildren(
        card("", "", dicKnown.now.length ? table(["Player", "Level", "Ping", "Buildings", ""], dicKnown.now.map((dicOne) => [who(dicOne), dicOne.level, `${dicOne.ping} ms`, dicOne.buildings, controls(dicOne, true)])) : empty("users", "Nobody is playing", "Players show up here the moment they join.")),
      );
    } else if (strTab === "past") {
      elmBody.replaceChildren(
        card("", "", dicKnown.past.length ? table(["Player", "Level", "Played", "Last here", ""], dicKnown.past.map((dicOne) => [who(dicOne), dicOne.level, lasting(dicOne.seconds), ago(dicOne.last), controls(dicOne, false)])) : empty("clock", "Nobody was here yet", "The app remembers who played while the player log is turned on.")),
      );
    } else {
      const lstRows = lstBans.map((dicOne) => {
        const strName = dicKnown.past.find((dicPast) => dicPast.id === dicOne.id)?.name;
        const lift = async () => (await sure("Lift this ban?", `${strName || dicOne.id} can join again.`, "Lift the ban")) && act("unban", { id: dicOne.id });
        return [make("div", { class: "words" }, make("span", { translate: "no" }, strName || dicOne.id), strName ? make("small", { class: "soft" }, dicOne.id) : null), dicOne.until ? when(dicOne.until) : "For good", make("div", { class: "controls" }, button("Lift", lift))];
      });
      elmBody.replaceChildren(card("", "", lstRows.length ? table(["Player", "Until", ""], lstRows) : empty("hand", "Nobody is banned"), make("div", { class: "foot" }, button("Ban by ID", () => ban(null)))));
    }
  }

  const lstTabs = [["now", "Playing now"], ["past", "Seen before"], ...(objSite.may("ban") ? [["bans", "Banned"]] : [])];
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Players"), tabs(lstTabs, strTab, (strChosen) => ((strTab = strChosen), fill()))), elmBody);
  await read();
  return objSite.news.on("players", (lstNow) => {
    // The list is only drawn again when it changed, so a button never moves away below a finger.
    const blnSame = JSON.stringify(lstNow.map((dicOne) => [dicOne.id, dicOne.level])) === JSON.stringify(dicKnown.now.map((dicOne) => [dicOne.id, dicOne.level]));
    dicKnown.now = lstNow;
    if (strTab === "now" && !blnSame) fill();
  });
}
