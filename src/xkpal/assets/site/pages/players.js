/* Who plays, who played before, who is invited, and who may not join. */

import { button, card, empty, form, line, make, say, sure, table, tabs, toggle } from "/site/dom.js";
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

const TIMES = [["0", "Permanent"], ["1", "1 hour"], ["24", "1 day"], ["72", "3 days"], ["168", "1 week"], ["720", "30 days"]];

export async function show(elmPage, objSite) {
  const [, strPart, strWho] = location.hash.split("/").map(decodeURIComponent);
  if (strPart === "give" && strWho && objSite.may("give")) return (await import("/site/pages/giving.js")).show(elmPage, strWho);
  if (strPart === "pack" && strWho && objSite.may("give")) return (await import("/site/pages/rewards.js")).pack(elmPage, strWho);
  const elmBody = make("div", { class: "page" });
  let strTab = strPart === "shop" && objSite.may("give") ? "shop" : "now";
  let dicKnown = { now: [], past: [] };
  let lstBans = [];
  let dicGuests = { on: false, players: [] };

  const read = async () => {
    dicKnown = await get("/api/players");
    // A server of an older version does not know the list of invited players.
    if (objSite.may("ban")) [lstBans, dicGuests] = await Promise.all([get("/api/bans"), get("/api/guests").catch(() => null)]);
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

  /** Puts somebody beside another player. */
  async function teleport(dicOne) {
    const lstOthers = dicKnown.now.filter((dicOther) => dicOther.id !== dicOne.id).map((dicOther) => [dicOther.id, dicOther.name]);
    const dicSaid = await form(`Teleport ${dicOne.name}`, "", [{ name: "to", label: "To", choices: lstOthers }], "Teleport");
    if (dicSaid) await act("teleport", { player: dicOne.id, to: dicSaid.to });
  }

  /** Bans somebody. Works for players who are gone as well. */
  async function ban(dicOne) {
    const lstAsked = [{ name: "hours", label: "Duration", choices: TIMES }, { name: "reason", label: "Reason", maxlength: 200 }];
    if (!dicOne) lstAsked.unshift({ name: "id", label: "Player ID", placeholder: "steam_76561198000000000", maxlength: 80 });
    const dicSaid = await form(dicOne ? `Ban ${dicOne.name}?` : "Ban by ID", "They cannot join until the ban ends.", lstAsked, "Ban", true);
    if (!dicSaid) return;
    say((await post("/api/bans/add", { id: dicOne?.id ?? dicSaid.id, name: dicOne?.name ?? "", hours: Number(dicSaid.hours), reason: dicSaid.reason })).said || "Banned.");
    await read();
  }

  /** Removes everything somebody built, after a backup. */
  const clear = async (dicOne) => (await sure(`Remove everything ${dicOne.name} built?`, "The world is backed up first. Only a backup brings it back.", "Remove", true)) && act("clear_buildings", { id: dicOne.id, name: dicOne.name });

  /** Puts somebody on the list of invited players. */
  async function invite(dicOne) {
    const dicSaid = dicOne ?? (await form("Invite a player", "Players can find their ID in the game's menu.", [{ name: "id", label: "Player ID", placeholder: "steam_76561198000000000", maxlength: 80 }, { name: "name", label: "Name", maxlength: 60 }], "Invite"));
    if (!dicSaid) return;
    await post("/api/guests/add", { id: dicSaid.id, name: dicSaid.name });
    say(`${dicSaid.name || dicSaid.id} is invited.`);
    await read();
  }
  const invited = (strId) => dicGuests.players.some((dicOne) => dicOne.id === strId);

  const who = (dicOne) => make("div", { class: "who" }, face(dicOne.name), make("div", { class: "words" }, make("span", { translate: "no" }, dicOne.name), make("small", { class: "soft", translate: "no" }, dicOne.id)));
  const controls = (dicOne, blnNow) => make("div", { class: "controls" }, blnNow && objSite.may("give") ? make("a", { class: "button", href: `#players/give/${encodeURIComponent(dicOne.id)}` }, "Give") : null, blnNow && dicKnown.bring && dicKnown.now.length > 1 && objSite.may("kick") ? button("Teleport", () => teleport(dicOne)) : null, blnNow && objSite.may("kick") ? button("Kick", () => kick(dicOne)) : null, objSite.may("ban") && dicGuests?.on && !invited(dicOne.id) ? button("Invite", () => invite(dicOne)) : null, dicKnown.clear && objSite.may("edit") ? button("Remove buildings", () => clear(dicOne)) : null, objSite.may("ban") ? button("Ban", () => ban(dicOne)) : null);

  /** Fills the page with the list that is chosen. */
  function fill() {
    if (strTab === "now") {
      elmBody.replaceChildren(
        card("", "", dicKnown.now.length ? table(["Player", "Level", "Ping", "Buildings", ""], dicKnown.now.map((dicOne) => [who(dicOne), dicOne.level, `${dicOne.ping} ms`, dicOne.buildings, controls(dicOne, true)])) : empty("users", "Nobody is playing", "Players show up here the moment they join."), dicKnown.now.length > 1 && objSite.may("give") ? make("div", { class: "foot" }, make("a", { class: "button", href: "#players/give/all" }, "Give everybody something")) : null),
      );
    } else if (strTab === "past") {
      elmBody.replaceChildren(
        card("", "", dicKnown.past.length ? table(["Player", "Level", "Played", "Last seen", ""], dicKnown.past.map((dicOne) => [who(dicOne), dicOne.level, lasting(dicOne.seconds), ago(dicOne.last), controls(dicOne, false)])) : empty("clock", "No players yet", "Turn on the player log in the app to see who played.")),
      );
    } else if (strTab === "shop") {
      import("/site/pages/rewards.js").then((objShop) => objShop.tab(elmBody, who)).catch((objError) => say(objError.message, true));
    } else if (strTab === "guests") {
      const turn = async (blnOn) => {
        await post("/api/guests/on", { on: blnOn });
        await read();
      };
      const leave = async (dicOne) => {
        await post("/api/guests/remove", { id: dicOne.id });
        await read();
      };
      const lstRows = dicGuests.players.map((dicOne) => [who({ ...dicOne, name: dicOne.name || dicOne.id }), make("div", { class: "controls" }, button("Remove", () => leave(dicOne)))]);
      elmBody.replaceChildren(card("", "", line("Only invited players", "Everybody else is removed when they join.", toggle(dicGuests.on, "Only invited players", turn)), lstRows.length ? table(["Player", ""], lstRows) : empty("users", "Nobody is invited yet", "Until then everybody can join."), make("div", { class: "foot" }, button("Add by ID", () => invite(null)))));
    } else {
      const lstRows = lstBans.map((dicOne) => {
        const strName = dicKnown.past.find((dicPast) => dicPast.id === dicOne.id)?.name;
        const lift = async () => (await sure("Unban this player?", `${strName || dicOne.id} can join again.`, "Unban")) && act("unban", { id: dicOne.id });
        return [make("div", { class: "words" }, make("span", { translate: "no" }, strName || dicOne.id), strName ? make("small", { class: "soft" }, dicOne.id) : null), dicOne.until ? when(dicOne.until) : "Permanent", make("div", { class: "controls" }, button("Unban", lift))];
      });
      elmBody.replaceChildren(card("", "", lstRows.length ? table(["Player", "Until", ""], lstRows) : empty("hand", "No bans"), make("div", { class: "foot" }, button("Ban by ID", () => ban(null)))));
    }
  }

  elmPage.append(elmBody);
  await read();
  const lstTabs = [["now", "Playing now"], ["past", "History"], ...(objSite.may("ban") && dicGuests ? [["guests", "Invited"]] : []), ...(objSite.may("ban") ? [["bans", "Banned"]] : []), ...(objSite.may("give") ? [["shop", "Points and shop"]] : [])];
  elmPage.prepend(make("div", { class: "top" }, make("h1", {}, "Players"), tabs(lstTabs, strTab, (strChosen) => ((strTab = strChosen), fill()))));
  return objSite.news.on("players", (lstNow) => {
    // The list is only drawn again when it changed, so a button never moves away below a finger.
    const blnSame = JSON.stringify(lstNow.map((dicOne) => [dicOne.id, dicOne.level])) === JSON.stringify(dicKnown.now.map((dicOne) => [dicOne.id, dicOne.level]));
    dicKnown.now = lstNow;
    if (strTab === "now" && !blnSame) fill();
  });
}
