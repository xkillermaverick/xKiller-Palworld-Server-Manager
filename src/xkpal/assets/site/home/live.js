/* The elements of the group Palworld. Their values come from the server and are asked for again every few seconds.
 * The values are worked out in core/site/design/values.py. */

import { bars } from "/site/bars.js";
import { draw, icon, make } from "/site/dom.js";
import { unit } from "/site/speech.js";
import { ago, count, date, lasting, number, when } from "/site/words.js";
import { hint } from "/site/home/content.js";
import { put } from "/site/home/format.js";

const SIDE = 2000; // The map goes from -1000 to 1000 each way.
const FACTS = {
  players: ["Players", "users", (varValue) => `${number(varValue[0])} / ${number(varValue[1])}`],
  day: ["World day", "sun", number],
  uptime: ["Uptime", "clock", (varValue) => lasting(Date.now() / 1000 - varValue)],
  restart: ["Next restart", "refresh-cw", ago],
  backup: ["Last backup", "archive", ago],
  speed: ["Server speed", "gauge", (varValue) => `${number(varValue)} FPS`],
  bases: ["Bases", "house", number],
  version: ["Version", "info", String],
};

/** Copies the address and says so on the button. Without https the browser only allows the old way. */
async function take(elmBox, strAddress) {
  try {
    await navigator.clipboard.writeText(strAddress);
  } catch {
    getSelection().selectAllChildren(elmBox.querySelector("code"));
    document.execCommand("copy");
  }
  const elmSign = elmBox.querySelector(".icon");
  const elmDone = icon("check");
  elmSign.replaceWith(elmDone);
  setTimeout(() => elmDone.replaceWith(elmSign), 1600);
}

/** Says that a value is not there right now. */
const missing = (strText) => make("p", { class: "soft" }, strText);

/** A list of names with something behind each one. */
function names(lstRows, blnPlaces = false) {
  return put("ol", { class: `names ${blnPlaces ? "places" : ""}` }, ...lstRows.map(([strName, ...lstMore]) => put("li", {}, put("span", { translate: "no" }, strName), ...lstMore.map((strMore) => make("small", {}, strMore)))));
}

/** The players with their levels. */
const people = (lstPlayers, blnLevels = true) => names(lstPlayers.map((dicOne) => [dicOne.name, ...(blnLevels ? [`Level ${dicOne.level}`] : [])]));

export const LIVE = {
  status(dicWith, objView, varValue) {
    if (!varValue) return [objView.title(dicWith), missing("Not available right now.")];
    const elmBar = make("div", { class: "meter", role: "meter", "aria-label": "Players", "aria-valuemin": 0, "aria-valuemax": varValue.most, "aria-valuenow": varValue.players }, make("div"));
    elmBar.firstChild.style.transform = `scaleX(${varValue.most ? Math.min(1, varValue.players / varValue.most) : 0})`;
    return [
      objView.title(dicWith),
      make("p", { class: "state", "data-state": varValue.up ? "good" : varValue.asleep ? "calm" : "off" }, varValue.words),
      varValue.up ? put("p", { class: "big" }, number(varValue.players), make("small", {}, `of ${number(varValue.most)} playing`)) : null,
      varValue.up ? elmBar : null,
      varValue.names?.length ? people(varValue.names) : null,
    ];
  },

  join(dicWith, objView) {
    const strAddress = dicWith.address.trim();
    const elmBox = strAddress ? make("button", { type: "button", class: "address", title: "Copy" }, put("code", {}, strAddress), icon("copy")) : hint(objView, "No address yet.");
    if (strAddress && !objView.edit) elmBox.addEventListener("click", () => take(elmBox, strAddress));
    const lstSteps = ["Open Palworld and choose “Join Multiplayer Game”.", strAddress ? "Paste the address at the bottom." : "Search for the name of the server.", "Choose “Connect”."];
    return [objView.title(dicWith), elmBox, dicWith.steps ? make("ol", { class: "steps" }, ...lstSteps.map((strStep) => make("li", {}, strStep))) : null, objView.text(dicWith.text, "text")];
  },

  facts(dicWith, objView, varValue) {
    const there = (strKey) => ![undefined, null, ""].includes(varValue?.[strKey]);
    const lstFacts = (dicWith.keys || []).filter((strKey) => FACTS[strKey] && (objView.edit || there(strKey))).map((strKey) => {
      const [strTitle, strIcon, words] = FACTS[strKey];
      return make("div", { class: "fact" }, icon(strIcon), make("small", {}, strTitle), make("strong", {}, there(strKey) ? words(varValue[strKey]) : "–"));
    });
    return lstFacts.length ? [objView.title(dicWith), put("div", { class: "facts" }, ...lstFacts)] : null;
  },

  players: (dicWith, objView, varValue) => [objView.title(dicWith), varValue?.length ? people(varValue, dicWith.levels) : missing(varValue ? "Nobody is playing right now." : "Loading…")],

  best(dicWith, objView, varValue) {
    if (!varValue) return objView.edit ? [objView.title(dicWith), hint(objView, "Turn on “Player history” in the app.")] : null;
    const lstRows = varValue.map((dicOne) => [dicOne.name, dicWith.order === "time" ? lasting(dicOne.seconds) : `Level ${dicOne.level}`]);
    return [objView.title(dicWith), lstRows.length ? names(lstRows, true) : missing("Nobody has played yet.")];
  },

  seasons(dicWith, objView, varValue) {
    const lstSeasons = (varValue || []).map((dicOne) => put("div", { class: "season" }, put("h3", { translate: "no" }, dicOne.name), make("small", { class: "soft" }, date(dicOne.ended)), dicOne.players.length ? people(dicOne.players) : null, dicOne.guild ? make("small", {}, `Best guild: ${dicOne.guild}`) : null));
    return [objView.title(dicWith), ...(lstSeasons.length ? lstSeasons : [missing(varValue ? "The first season is still on." : "Loading…")])];
  },

  uptime(dicWith, objView, varValue) {
    if (!varValue) return [objView.title(dicWith), missing("Not available right now.")];
    const strNow = varValue.now ? "Everything works." : varValue.broken ? "The server is not working right now." : "The server is off.";
    return [
      objView.title(dicWith),
      make("p", { class: "state", "data-state": varValue.now ? "good" : "off" }, strNow),
      bars(varValue.days),
      varValue.share === null ? null : make("p", { class: "soft" }, `Online ${number(varValue.share)}% of the time in ${count(varValue.days.length, "day")}. Maintenance does not count.`),
      varValue.plans.length ? make("div", { class: "plans" }, make("h3", {}, "Planned maintenance"), make("ul", { class: "names" }, ...varValue.plans.map((dicOne) => make("li", {}, make("span", {}, dicOne.what), make("small", {}, when(dicOne.at)))))) : null,
    ];
  },

  games(dicWith, objView, varValue) {
    const strAddress = dicWith.address.trim();
    const lstRows = (varValue || []).map((dicOne) =>
      put(
        "div",
        { class: "season" },
        put("h3", { translate: "no" }, dicOne.name),
        dicOne.game === dicOne.name && !dicOne.map ? null : make("small", { class: "soft", translate: "no" }, [dicOne.game === dicOne.name ? "" : dicOne.game, dicOne.map].filter(Boolean).join(" · ")),
        make("p", { class: "state", "data-state": dicOne.up ? "good" : "calm" }, dicOne.up ? `${number(dicOne.players)} of ${number(dicOne.most)} playing` : "Asleep"),
        strAddress && dicOne.port ? put("code", {}, `${strAddress}:${dicOne.port}`) : null,
        dicOne.names.length ? names(dicOne.names.map(([strName, intRank]) => [strName, ...(intRank ? [`Rank ${intRank}`] : [])])) : null,
      ),
    );
    return [objView.title(dicWith), ...(lstRows.length ? lstRows : [missing(varValue ? "No server is open right now." : "Loading…")])];
  },

  guilds(dicWith, objView, varValue) {
    const lstRows = (varValue || []).map((dicOne) => [dicOne.name, count(dicOne.bases, "base"), ...(dicOne.online ? [`${dicOne.online} online`] : [])]);
    return [objView.title(dicWith), lstRows.length ? names(lstRows, true) : missing(varValue ? "No guilds yet." : "Not available right now.")];
  },

  map(dicWith, objView, varValue) {
    const elmMap = draw("svg", { viewBox: `${-SIDE / 2} ${-SIDE / 2} ${SIDE} ${SIDE}`, class: "map", role: "img" });
    for (let intAt = -750; intAt < SIDE / 2; intAt += 250) elmMap.append(draw("path", { d: `M${intAt} ${-SIDE / 2}V${SIDE / 2}M${-SIDE / 2} ${intAt}H${SIDE / 2}`, class: intAt ? "thin" : "axis" }));
    for (const dicSpot of varValue?.spots || []) {
      const elmSpot = draw("g", { class: dicSpot.player ? "here" : "base", transform: `translate(${dicSpot.x} ${-dicSpot.y})` }, dicSpot.player ? draw("circle", { r: 15 }) : draw("path", { d: "M0 -24L22 -5V20H-22V-5Z" }));
      if (dicSpot.name) elmSpot.append(draw("title", {}, dicSpot.name));
      if (dicSpot.name && dicSpot.player) elmSpot.append(draw("text", { x: 24, y: 10 }, dicSpot.name));
      elmMap.append(elmSpot);
    }
    const intBases = (varValue?.spots || []).filter((dicSpot) => !dicSpot.player).length;
    elmMap.setAttribute("aria-label", objView.say("Map"));
    return [objView.title(dicWith), varValue ? put("div", { class: "map-frame" }, elmMap) : missing("Not available right now."), varValue && dicWith.bases ? make("p", { class: "soft" }, count(intBases, "base")) : null];
  },

  settings(dicWith, objView, varValue) {
    const say = (dicOne) => {
      if (typeof dicOne.value === "boolean") return dicOne.value ? "On" : "Off";
      if (typeof dicOne.value === "number") return `${number(dicOne.value)}${{ x: "×", "%": "%", "": "" }[dicOne.unit] ?? unit(dicOne.unit)}`;
      return String(dicOne.value) || "–";
    };
    const lstRows = (varValue || []).map((dicOne) => make("div", {}, make("dt", {}, dicOne.label), make("dd", {}, say(dicOne))));
    return [objView.title(dicWith), lstRows.length ? put("dl", { class: "pairs" }, ...lstRows) : missing("Not available right now.")];
  },

  mods(dicWith, objView, varValue) {
    const elmList = names((varValue || []).map((dicOne) => [dicOne.name, ...(dicOne.version ? [dicOne.version] : [])]));
    [...elmList.children].forEach((elmRow, intAt) => {
      if (varValue[intAt].page) elmRow.firstChild.replaceWith(objView.follow(make("a", { translate: "no" }, varValue[intAt].name), varValue[intAt].page));
    });
    const blnPages = (varValue || []).some((dicOne) => dicOne.page);
    return [
      objView.title(dicWith),
      objView.text(dicWith.text, "text"),
      varValue?.length ? elmList : missing("No mods. The normal game is enough."),
      blnPages ? make("p", { class: "soft" }, "To play with these, get them on their pages, in the same version.") : null,
    ];
  },

  discord(dicWith, objView, varValue) {
    const lstPeople = varValue?.people || [];
    return [
      objView.title(dicWith),
      varValue ? make("p", { class: "state", "data-state": "good" }, `${number(varValue.online)} online`) : null,
      objView.text(dicWith.text, "text"),
      lstPeople.length ? put("p", { class: "soft", translate: "no" }, lstPeople.join(", ")) : null,
      dicWith.link ? objView.follow(make("a", { class: "go main" }, icon("messages-square"), "Join Discord"), dicWith.link) : hint(objView, "No invite link yet."),
    ];
  },
};

