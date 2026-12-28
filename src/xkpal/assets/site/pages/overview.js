/* How the server is doing, who plays, and the few things that are done most often. */

import { button, card, draw, empty, form, icon, make, say, sure } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { mood, sky } from "/site/sky.js";
import { ago, count, lasting, number, size } from "/site/words.js";
import { face } from "/site/pages/players.js";
import { shown } from "/site/speech.js";

const PATIENCE = 180; // Seconds without an answer after which a server counts as stuck.

/** Asks for one thing and says how it went. */
export async function act(strAction, dicWith = {}) {
  say((await post("/api/act", { action: strAction, with: dicWith })).said);
}

/** Asks how many minutes the players get, then does it. While somebody plays, it suggests five. */
async function warned(intPlayers, strAction, strTitle, strYes, blnDanger = false, strText = "The world is saved and players are warned.") {
  const lstTimes = [["0", "Now"], ["1", "In 1 minute"], ["5", "In 5 minutes"], ["10", "In 10 minutes"], ["30", "In 30 minutes"]];
  const dicSaid = await form(strTitle, strText, [{ name: "minutes", label: "When", choices: lstTimes, value: intPlayers ? "5" : "0" }], strYes, blnDanger);
  if (dicSaid) await act(strAction, { minutes: Number(dicSaid.minutes) });
}

/** Makes a long list short by taking the middle of neighbors, so a curve is calm. */
function calm(lstValues, intMost = 80) {
  const intEach = Math.ceil(lstValues.length / intMost);
  if (intEach < 2) return lstValues;
  return Array.from({ length: Math.ceil(lstValues.length / intEach) }, (_, intAt) => {
    const lstPart = lstValues.slice(intAt * intEach, (intAt + 1) * intEach);
    return lstPart.reduce((dblSum, dblOne) => dblSum + dblOne, 0) / lstPart.length;
  });
}

/** The curve below a number. It is drawn from the last hours. */
function curve(lstAll, dblMost, strColor) {
  const lstValues = calm(lstAll);
  const elmCurve = draw("svg", { viewBox: "0 0 200 62", preserveAspectRatio: "none", "aria-hidden": "true" });
  if (lstValues.length < 2) return elmCurve;
  const dblTop = Math.max(dblMost || 0, ...lstValues, 1);
  const strPath = lstValues.map((dblOne, intAt) => `${((intAt / (lstValues.length - 1)) * 200).toFixed(1)} ${(58 - (dblOne / dblTop) * 50).toFixed(1)}`).join("L");
  elmCurve.append(
    draw("path", { d: `M0 62L${strPath}L200 62Z`, fill: strColor, "fill-opacity": 0.22 }),
    draw("path", { d: `M${strPath}`, fill: "none", stroke: strColor, "stroke-width": 2, "vector-effect": "non-scaling-stroke" }),
  );
  return elmCurve;
}

export async function show(elmPage, objSite) {
  const elmHero = make("section", { class: "hero" });
  const [elmJobName, elmJobDetail, elmJobDone] = [make("h2"), make("p", { class: "soft" }), make("div")];
  const elmJobFoot = make("div", { class: "foot", hidden: true }, button("Cancel", () => act("cancel")));
  const elmJob = make("section", { class: "card", hidden: true }, elmJobName, elmJobDetail, make("div", { class: "bar" }, elmJobDone), elmJobFoot);
  const elmNumbers = make("section", { class: "numbers" });
  const elmPlayers = make("div", {});
  const elmNext = make("div", {});
  let elmTalk = null;
  if (objSite.may("talk")) {
    const elmWords = make("input", { class: "field", maxlength: 200, placeholder: "Message all players", "aria-label": "Message all players" });
    const elmSend = button("Send", async () => {
      if (!elmWords.value.trim()) return;
      await act("say", { message: elmWords.value.trim() });
      elmWords.value = "";
    });
    elmWords.addEventListener("keydown", (objEvent) => objEvent.key === "Enter" && !objEvent.isComposing && elmSend.click());
    elmTalk = make("div", { class: "said-by", hidden: true }, elmWords, elmSend);
  }
  elmPage.append(elmHero, elmJob, elmNumbers, make("div", { class: "pair" }, card("Playing now", "", elmPlayers, elmTalk), card("Upcoming", "", elmNext)));

  let lstPast = [];
  let dicNow = null;
  let strDrawn = "";
  let strView = ""; // The landscape that stands here now.
  let strPlanned = "";

  /** Says if the server runs but has not answered for minutes, so that nothing else can stop it. */
  function stuck() {
    return Boolean(dicNow.running && !dicNow.job && dicNow.silent && Date.now() / 1000 - dicNow.silent > PATIENCE);
  }

  /** Ends the server the hard way. */
  async function end() {
    if (await sure("End the server without saving?", "Everything since its last save is lost.", "Force stop", true)) await act("kill");
  }

  /** Starts the server. One that is paused is asked about first. */
  async function start() {
    if (!dicNow.paused) await act("start");
    else if (await sure("Start anyway?", dicNow.paused, "Start")) say((await post("/api/hold", { why: "" })).said);
  }

  /** The view with the name, and the buttons that fit what the server is doing. */
  function drawHero() {
    const blnUp = dicNow.state === "running";
    const strMood = mood(dicNow);
    const intPlayers = dicNow.players;
    const strLook = [strMood, intPlayers, dicNow.words, dicNow.paused, dicNow.name, dicNow.day, dicNow.link, dicNow.restart, Boolean(dicNow.job), stuck(), Math.floor(Date.now() / 60000)].join();
    if (strLook === strDrawn) return; // Otherwise a button would be replaced while somebody presses it.
    strDrawn = strLook;
    const blnStuck = stuck();
    const strUp = blnStuck ? "The server does not answer" : blnUp && dicNow.since ? `Running for ${lasting(Date.now() / 1000 - dicNow.since)}` : dicNow.paused && !blnUp ? "Paused" : dicNow.words;
    const strGood = blnUp && dicNow.link === "ready" ? "good" : blnUp || dicNow.job ? "warning" : "";
    const lstAbout = blnUp ? [`${intPlayers} of ${dicNow.most || "?"} players`, dicNow.day ? `day ${dicNow.day}` : "", dicNow.version ? `Palworld ${dicNow.version.replace(/^v/, "")}` : ""] : [dicNow.asleep ? "Starts when someone joins" : dicNow.state === "no_server" ? "Set up the server in the app first" : ""];
    const lstButtons = [];
    if (objSite.may("power")) {
      if (dicNow.state === "stopped" || dicNow.asleep) lstButtons.push(button("Start", start, "", "play"));
      if (blnUp) lstButtons.push(button("Restart", () => warned(intPlayers, "restart", "Restart the server?", "Restart")), button("Stop", () => warned(intPlayers, "stop", "Stop the server?", "Stop", true)));
    }
    if (blnStuck && objSite.may("force")) lstButtons.push(button("Force stop", end));
    if (objSite.may("save") && blnUp && !blnStuck) lstButtons.push(button("Save the world", () => act("save")));
    // With the landscape behind the whole page, it is not shown here a second time.
    if (!objSite.me.whole && strView !== `${strMood} ${intPlayers}`) {
      strView = `${strMood} ${intPlayers}`;
      elmHero.querySelector(".sky")?.remove();
      elmHero.prepend(sky(strMood, intPlayers, objSite.me.landscape, objSite.me.moves));
    }
    elmHero.querySelector(".about")?.remove();
    elmHero.append(
      make(
        "div",
        { class: "about" },
        make("p", { class: `pill ${strGood}` }, strUp),
        make("h1", { translate: "no" }, dicNow.name || objSite.title),
        make("p", {}, lstAbout.filter(Boolean).join(", ")),
        lstButtons.length ? make("div", { class: "controls" }, ...lstButtons) : null,
      ),
    );
  }

  /** Numbers with the last hours below them. */
  function drawNumbers() {
    const stat = (strIcon, strColor, strTitle, strValue, strUnit, intColumn, dblMost, strShade) =>
      make("div", { class: "card stat" }, make("header", {}, make("span", { class: `tile ${strColor}` }, icon(strIcon)), strTitle), make("strong", {}, strValue, strUnit ? make("small", {}, strUnit) : null), curve(lstPast.map((lstRow) => lstRow[intColumn]), dblMost, strShade));
    const blnUp = dicNow.running;
    const [strMemory, strUnit] = size(dicNow.memory).split(" ");
    elmNumbers.replaceChildren(
      stat("users", "blue", "Players", number(dicNow.players), dicNow.most ? `of ${dicNow.most}` : "", 3, dicNow.most, "var(--blue)"),
      stat("zap", "green", "Server speed", blnUp ? number(dicNow.frames) : "0", "fps", 4, 60, "var(--green)"),
      stat("memory-stick", "purple", "Memory", blnUp ? strMemory : "0", blnUp ? strUnit : "GB", 2, 0, "var(--purple)"),
      stat("cpu", "orange", "Processor", `${Math.round(dicNow.cpu)}%`, "", 1, 100, "var(--orange)"),
    );
  }

  /** What the app is busy with, and what is planned. */
  function drawRest() {
    const dicJob = dicNow.job;
    elmJob.hidden = !dicJob;
    if (dicJob) {
      const blnKnown = dicJob.percent !== null && dicJob.percent >= 0;
      elmJobName.textContent = shown(dicJob.name);
      elmJobDetail.textContent = shown(dicJob.detail || "Working");
      elmJobDone.style.transform = `scaleX(${blnKnown ? Math.min(1, dicJob.percent / 100) : 1})`;
      elmJobFoot.hidden = !dicJob.cancel || !objSite.may("power");
    }
    drawPlans();
  }

  /** What is planned, and what can be done early. */
  function drawPlans() {
    const lstPlans = [
      dicNow.newer ? ["Palworld update", dicNow.tested ? (dicNow.tested.good ? "Passed the test" : "Failed the test") : "Ready to install"] : null,
      dicNow.restart ? ["Restart", ago(dicNow.restart)] : null,
      dicNow.backup ? ["Backup", ago(dicNow.backup)] : null,
      dicNow.waiting ? ["Waiting for a restart", count(dicNow.waiting, "change")] : null,
    ].filter(Boolean);
    const blnServer = dicNow.state !== "no_server" && !dicNow.job;
    const lstButtons = [
      blnServer && dicNow.restart && objSite.may("power") ? button("Restart later", later) : null,
      blnServer && objSite.may("update") ? button("Update the server", update, dicNow.newer ? "primary" : "") : null,
      blnServer && dicNow.newer && dicNow.testable && !dicNow.tested && objSite.may("update") ? button("Test the update", () => act("test")) : null,
      blnServer && objSite.may("save") ? button("Back up now", () => act("backup")) : null,
    ].filter(Boolean);
    const strLook = JSON.stringify([lstPlans, lstButtons.map((elmOne) => elmOne.textContent)]);
    if (strLook === strPlanned) return; // For the same reason as above.
    strPlanned = strLook;
    elmNext.replaceChildren(
      ...(lstPlans.length ? lstPlans.map(([strWhat, strWhen]) => make("div", { class: "line" }, make("span", {}, strWhat), make("span", { class: "soft" }, strWhen))) : [empty("calendar-clock", "Nothing planned")]),
      lstButtons.length ? make("div", { class: "foot" }, ...lstButtons) : "",
    );
  }

  /** Moves the planned restart. */
  async function later() {
    const lstTimes = [["30", "30 minutes"], ["60", "1 hour"], ["180", "3 hours"], ["720", "12 hours"], ["1440", "1 day"]];
    const dicSaid = await form("Restart later?", "Only the next planned restart moves.", [{ name: "minutes", label: "Delay", choices: lstTimes }], "Move");
    if (dicSaid) await act("later", { minutes: Number(dicSaid.minutes) });
  }

  /** Installs the newest Palworld. The world is backed up first. */
  async function update() {
    if (dicNow.tested && !dicNow.tested.good) {
      const strText = dicNow.running ? "The world is backed up and players get a minute." : "The world is backed up first.";
      if (await sure("Update anyway?", make("span", {}, shown(dicNow.tested.words), " ", shown(strText)), "Update anyway", true)) await act("update", { minutes: dicNow.running ? 1 : 0, untested: 1 });
    } else if (dicNow.running) await warned(dicNow.players, "update", "Update the server?", "Update", false, "The world is backed up and players are warned.");
    else if (await sure("Update the server?", "The world is backed up first.", "Update")) await act("update", { minutes: 0 });
  }

  const lstLeave = [
    objSite.news.on("state", (dicState) => {
      dicNow = dicState;
      drawHero();
      drawNumbers();
      drawRest();
      if (elmTalk) elmTalk.hidden = dicNow.link !== "ready";
      if (!dicNow.running) elmPlayers.replaceChildren(empty("users", "Nobody is playing"));
    }),
    objSite.news.on("players", (lstNow) =>
      elmPlayers.replaceChildren(
        ...(lstNow.length ? lstNow.slice(0, 8).map((dicOne) => make("div", { class: "line" }, make("div", { class: "who", translate: "no" }, face(dicOne.name), dicOne.name), make("span", { class: "soft" }, `Level ${dicOne.level}`))) : [empty("users", "Nobody is playing")]),
        lstNow.length > 8 ? make("a", { href: "#players" }, `${lstNow.length - 8} more`) : "",
      ),
    ),
  ];
  const readPast = async () => {
    lstPast = await get("/api/graph");
    if (dicNow) drawNumbers();
  };
  await readPast();
  const intClock = setInterval(() => document.hidden || readPast().catch(() => {}), 30000);
  return () => {
    clearInterval(intClock);
    for (const fncLeave of lstLeave) fncLeave();
  };
}
