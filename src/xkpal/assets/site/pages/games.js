/* The servers of other games: start and stop them, type to them, change their settings, and go back to a backup. */

import { button, card, choice, empty, field, form, line, make, open, picture, say, sure, table, toggle } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { unit } from "/site/speech.js";
import { ago, count, lasting, number, size, when } from "/site/words.js";

const PILLS = { Running: "good", Starting: "info", Stopping: "info", Asleep: "info" };

/** A question about one server. */
const about = (strWhat, dicOne) => `/api/games/${strWhat}?id=${encodeURIComponent(dicOne.id)}`;

/** What is known about somebody, in one quiet line. Each part is a text of its own, so that it finds its translation. */
function quiet(...lstSaid) {
  const lstParts = lstSaid.filter(Boolean);
  return lstParts.length ? make("small", { class: "soft" }, ...lstParts.flatMap((strPart, intAt) => (intAt ? [" · ", make("span", {}, strPart)] : [make("span", {}, strPart)]))) : null;
}

/** The team, the points and the ping of somebody, as far as the game tells them. */
const doing = ([strTeam, intPoints, intPing, lstKnown = []] = []) => quiet(strTeam, intPoints == null ? "" : count(intPoints, "point"), intPing == null ? "" : `${intPing} ms`, ...lstKnown);

/** The control for one setting. What is changed goes into `dicNew`. */
function control(dicField, dicNew) {
  const keep = (varValue) => void (dicNew[dicField.id] = varValue);
  if (dicField.kind === "yes") return toggle(dicField.is, dicField.name, keep);
  if (dicField.kind === "choice") {
    // A value of its own stays as it is.
    const lstAll = dicField.choices.some(([strOne]) => strOne === dicField.is) ? dicField.choices : [...dicField.choices, [dicField.is, dicField.is || "None"]];
    return choice(lstAll, dicField.is, dicField.name, keep);
  }
  const dicLook = { class: "field", "aria-label": dicField.name, value: dicField.is, autocomplete: "off", maxlength: 4000, oninput: (objEvent) => keep(objEvent.target.value) };
  if (dicField.kind === "number") return make("input", { ...dicLook, class: "field number", inputmode: "decimal", min: dicField.low, max: dicField.high });
  if (dicField.kind === "secret") return make("input", { ...dicLook, type: "password", placeholder: dicField.set ? "Saved. Type a new one to replace it." : "" });
  if (dicField.kind === "list" || dicField.kind === "long") return make("textarea", { ...dicLook, rows: 3 });
  return make("input", dicLook);
}

export async function show(elmPage) {
  const elmList = make("div", {});
  let strDrawn = "";

  /** Starts something on a server, and looks again. */
  async function turn(dicOne, strWhat) {
    say((await post("/api/games/turn", { id: dicOne.id, what: strWhat })).said);
    await fresh();
  }

  /** What it says, and a line to type. It is read again every two seconds while the window is open. */
  async function terminal(dicOne) {
    const dicFirst = await get(about("console", dicOne));
    const elmLog = make("div", { class: "log", role: "log", tabindex: "0", "aria-label": "Server log" });
    const elmType = make("input", { class: "field", placeholder: "Command", "aria-label": "Command", maxlength: 1000, autocapitalize: "none", spellcheck: "false" });
    let strSeen = "";
    const draw = (lstLines) => {
      if (strSeen === lstLines.join("\n")) return;
      const blnEnd = !strSeen || elmLog.scrollHeight - elmLog.scrollTop - elmLog.clientHeight < 40;
      strSeen = lstLines.join("\n");
      elmLog.replaceChildren(...lstLines.map((strLine) => make("div", { class: strLine.startsWith("> ") ? "typed" : /error|fatal|exception/i.test(strLine) ? "bad" : "", translate: "no" }, strLine)));
      if (blnEnd) elmLog.scrollTop = elmLog.scrollHeight;
    };
    const again = async () => draw((await get(about("console", dicOne))).lines);
    const send = async (strText) => {
      if (!strText.trim()) return;
      await post("/api/games/tell", { id: dicOne.id, text: strText });
      elmType.value = "";
      await again();
    };
    const elmSend = button("Send", () => send(elmType.value));
    elmType.addEventListener("keydown", (objEvent) => objEvent.key === "Enter" && !objEvent.isComposing && elmSend.click());
    // A command with a place for a name is only typed. Somebody fills in who.
    const lstButtons = dicFirst.buttons.map(([strName, strText]) =>
      button(strName, () => {
        if (!strText.includes("{0}")) return send(strText);
        elmType.value = strText.replace("{0}", "");
        elmType.focus();
        elmType.setSelectionRange(strText.indexOf("{0}"), strText.indexOf("{0}"));
      }),
    );
    const objShown = open(dicOne.name, (close) => [elmLog, make("div", { class: "said-by" }, elmType, elmSend), lstButtons.length ? make("div", { class: "controls" }, ...lstButtons) : null, make("div", { class: "foot" }, button("Done", () => close(), "primary"))].filter(Boolean), "wide");
    draw(dicFirst.lines);
    const intAgain = setInterval(() => document.hidden || again().catch(() => {}), 2000);
    await objShown;
    clearInterval(intAgain);
  }

  /** Who plays, and what can be done about somebody. */
  async function players(dicOne) {
    const act = async (strWhat, strName, close) => {
      close();
      const dicSaid = strWhat === "ban" ? await form(`Ban ${strName}?`, "", [{ name: "why", label: "Why, for your own list", maxlength: 200 }], "Ban", true) : strWhat === "unban" || (await sure(`Kick ${strName}?`, "", "Kick", true));
      if (!dicSaid) return;
      say((await post("/api/games/act", { id: dicOne.id, what: strWhat, text: strName, why: dicSaid.why ?? "" })).said);
      await fresh();
    };
    await open("Players", (close) => [
      dicOne.names.length
        ? make("div", {}, ...dicOne.names.map((strName) => make("div", { class: "line" }, make("div", { class: "words" }, make("span", { translate: "no" }, strName), doing(dicOne.about[strName])), make("div", { class: "controls" }, ...["kick", "ban"].filter((strWhat) => dicOne.can.includes(strWhat)).map((strWhat) => button(strWhat === "kick" ? "Kick" : "Ban", () => act(strWhat, strName, close)))))))
        : empty("users", dicOne.players ? "The game does not say who plays." : "Nobody is playing."),
      dicOne.banned.length ? make("h3", {}, "Banned") : null,
      ...dicOne.banned.map(([strName, dblAt, strWhy]) => make("div", { class: "line" }, make("div", { class: "words" }, make("span", { translate: "no" }, strName), make("small", { class: "soft", translate: "no" }, [when(dblAt), strWhy].filter(Boolean).join(" · "))), dicOne.can.includes("unban") ? make("div", { class: "controls" }, button("Unban", () => act("unban", strName, close))) : null)),
      make("div", { class: "foot" }, button("Done", () => close(), "primary")),
    ].filter(Boolean));
  }

  /** Who plays how much and how well. */
  async function ranking(dicOne) {
    const { ranking: lstAll } = await get(about("ranking", dicOne));
    await open(
      "Ranking",
      (close) => [
        lstAll.length
          ? make("div", {}, ...lstAll.map((dicHis) => make("div", { class: "line" }, make("div", { class: "words" }, make("span", { translate: "no" }, dicHis.name), quiet(dicHis.rank ? `MMR ${dicHis.mmr}` : lasting(dicHis.played), dicHis.rounds ? count(dicHis.rounds, "round") : "", dicHis.wins ? count(dicHis.wins, "win") : "", ...dicHis.known)), dicHis.rank ? make("span", { class: "pill" }, make("span", {}, "Rank"), ` ${dicHis.rank}`) : make("span", { class: "pill" }, `Level ${dicHis.level}`))))
          : empty("trophy", "Nobody has played yet."),
        make("div", { class: "foot" }, button("Done", () => close(), "primary")),
      ],
    );
  }

  /** The settings of the game, group by group, with a search over all of them. */
  async function settings(dicOne, blnRules = false) {
    const dicForm = await get(about(blnRules ? "rules" : "form", dicOne));
    const dicNew = {};
    const elmFields = make("div", {});
    const lstRows = dicForm.fields.map((dicField) => {
      const strUnit = dicField.unit ? unit(dicField.unit).trim() : "";
      const elmRow = line(dicField.name, [dicField.help, strUnit].filter(Boolean).join(" · "), control(dicField, dicNew));
      return { strGroup: dicField.group, strWords: `${dicField.name} ${dicField.help} ${dicField.id}`.toLowerCase(), elmRow };
    });
    const lstGroups = [...new Set(lstRows.map((objRow) => objRow.strGroup))];
    let strGroup = lstGroups[0];
    const draw = (strFind = "") => {
      const lstWords = strFind.toLowerCase().split(/\s+/).filter(Boolean);
      const lstFits = lstRows.filter((objRow) => (lstWords.length ? lstWords.every((strWord) => objRow.strWords.includes(strWord)) : objRow.strGroup === strGroup));
      elmFields.replaceChildren(...(lstFits.length ? lstFits.slice(0, 200).map((objRow) => objRow.elmRow) : [make("p", { class: "soft" }, "No setting matches that.")]));
    };
    const objFind = field("Search settings", { oninput: (objEvent) => draw(objEvent.target.value) });
    const elmGroup = choice(lstGroups.map((strOne) => [strOne, strOne]), strGroup, "Group", (strOne) => {
      strGroup = strOne;
      objFind.elmInput.value = "";
      draw();
    });
    draw();
    const blnSave = await open(
      dicOne.name,
      (close) => [
        dicForm.trouble ? make("p", { class: "pill warning" }, dicForm.trouble) : null,
        lstRows.length ? [objFind.elmAll, elmGroup, elmFields] : empty("sliders-horizontal", "This game has no settings here."),
        blnRules
          ? dicForm.gaps && make("small", { class: "soft" }, "The app fills in what stands in braces.", make("br"), make("span", { translate: "no" }, dicForm.gaps))
          : make("small", { class: "soft" }, "Ports and free words for its start are changed in the app."),
        make("div", { class: "foot" }, button("Cancel", () => close()), button("Save", () => close(true), "primary")),
      ].flat().filter(Boolean),
      "wide",
    );
    if (!blnSave || !Object.keys(dicNew).length) return;
    say((await post(blnRules ? "/api/games/rule" : "/api/games/save", { id: dicOne.id, settings: dicNew })).said);
  }

  /** Its mods, which can be turned on and off here. New ones are programs, so they only come from the app. */
  async function mods(dicOne) {
    const { mods: lstMods, missing: strMissing } = await get(about("mods", dicOne));
    const turnMod = (dicMod) => async (blnOn) => say((await post("/api/games/mod", { id: dicOne.id, mod: dicMod.name, on: blnOn })).said);
    await open(dicOne.name, (close) => [
      lstMods.length
        ? make("div", {}, ...lstMods.map((dicMod) => make("div", { class: "line plan bare" }, make("div", { class: "words" }, make("strong", { translate: "no" }, dicMod.name), make("small", { class: "soft" }, size(dicMod.size))), make("div", { class: "controls" }, toggle(dicMod.on, dicMod.name, turnMod(dicMod))))))
        : empty("puzzle", "No mods yet", strMissing),
      make("div", { class: "foot" }, button("Done", () => close(), "primary")),
    ]);
  }

  /** Its backups, and the way back to one. */
  async function backups(dicOne) {
    const { copies: lstCopies } = await get(about("copies", dicOne));
    const restore = async (dicCopy, close) => {
      close();
      if (!(await sure("Restore this backup?", "The world is backed up first. A running server stops for that and starts again.", "Restore", true))) return;
      say((await post("/api/games/restore", { id: dicOne.id, copy: dicCopy.id })).said);
      await fresh();
    };
    await open(dicOne.name, (close) => [
      lstCopies.length
        ? table(["Made", "Why", "Size", ""], lstCopies.map((dicCopy) => [when(dicCopy.at), dicCopy.why, size(dicCopy.size), make("div", { class: "controls" }, button("Restore", () => restore(dicCopy, close)))]))
        : empty("archive", "No backups yet"),
      make("div", { class: "foot" }, button("Done", () => close()), button("Back up now", async () => { close(); await turn(dicOne, "copy"); }, "primary")),
    ]);
  }

  /** Adds a server of a game that needs neither a folder nor an account. */
  async function add() {
    const dicAll = await get("/api/games/offered");
    let strGame = "";
    let blnAgreed = false;
    const elmGames = make("div", { class: "picks", role: "listbox", "aria-label": "Games" });
    const objName = field("Name", { maxlength: 60 });
    const elmRules = make("div", { hidden: true }, line("I agree to the rules of Minecraft", "Its server does not start without that.", make("a", { href: dicAll.page, target: "_blank", rel: "noopener" }, "Read them"), toggle(false, "I agree to the rules of Minecraft", (blnOn) => void (blnAgreed = blnOn))));
    const draw = (strFind) => {
      const lstFits = dicAll.games.filter(([, strName]) => strName.toLowerCase().includes(strFind.toLowerCase().trim()));
      elmGames.replaceChildren(
        ...lstFits.map(([strId, strName]) =>
          make(
            "button",
            {
              type: "button",
              role: "option",
              translate: "no",
              "aria-selected": String(strId === strGame),
              onclick: () => {
                strGame = strId;
                objName.elmInput.value = strName;
                elmRules.hidden = !dicAll.rules.includes(strId);
                draw(objFind.elmInput.value);
              },
            },
            strName,
          ),
        ),
      );
    };
    const objFind = field("Search games", { oninput: (objEvent) => draw(objEvent.target.value) });
    draw("");
    const blnAdd = await open("Add server", (close) => [
      objFind.elmAll,
      elmGames,
      objName.elmAll,
      elmRules,
      make("small", { class: "soft" }, "Games that need a Steam account or a folder of yours are added in the app."),
      make("div", { class: "foot" }, button("Cancel", () => close()), button("Add", () => (strGame ? close(true) : say("Choose a game first.", true)), "primary")),
    ]);
    if (!blnAdd) return;
    say((await post("/api/games/add", { game: strGame, name: objName.elmInput.value, agreed: blnAgreed })).said);
    await fresh();
  }

  /** One server with its state and everything that can be done with it. */
  function entry(dicOne) {
    const strBusy = dicOne.busy && dicOne.percent !== null ? `${dicOne.busy} ${Math.round(dicOne.percent)} %` : dicOne.busy;
    const blnOn = dicOne.state === "Running";
    return make(
      "div",
      { class: "line plan bare" },
      make(
        "div",
        { class: "words" },
        make("strong", { translate: "no" }, dicOne.name),
        strBusy ? make("span", { class: "pill info" }, strBusy) : make("span", { class: `pill ${PILLS[dicOne.state] || ""}` }, dicOne.there || dicOne.on ? dicOne.state : "Not installed"),
        dicOne.why ? make("small", { class: "soft" }, dicOne.why) : null,
        dicOne.game === dicOne.name ? null : make("small", { class: "soft", translate: "no" }, dicOne.game),
        blnOn ? make("small", { class: "soft" }, `${dicOne.players} of ${dicOne.most} players`) : null,
        dicOne.port ? make("small", { class: "soft" }, `Port ${dicOne.port}`) : null,
        make("small", { class: "soft" }, dicOne.saved ? `Last backup: ${ago(dicOne.saved)}` : "No backups yet"),
      ),
      make(
        "div",
        { class: "controls" },
        picture("square-terminal", "Console", () => terminal(dicOne)),
        picture("users", "Players", () => players(dicOne)),
        picture("trophy", "Ranking", () => ranking(dicOne)),
        picture("sliders-horizontal", "Settings", () => settings(dicOne)),
        picture("scroll-text", "Rules", () => settings(dicOne, true)),
        dicOne.mods ? picture("puzzle", "Mods", () => mods(dicOne)) : null,
        picture("archive", "Backups", () => backups(dicOne)),
        dicOne.installs && !dicOne.busy ? picture("download", "Update now", () => turn(dicOne, "update")) : null,
        dicOne.on && !dicOne.busy ? picture("refresh-cw", "Restart", () => turn(dicOne, "restart")) : null,
        dicOne.there && !dicOne.on && !dicOne.busy ? picture("copy", "Make a copy", async () => { if (await sure(`Copy ${dicOne.name}?`, "With its world, its mods and its settings, on free ports.", "Make a copy")) await turn(dicOne, "another"); }) : null,
        dicOne.busy
          ? button("Cancel", async () => { await post("/api/games/cancel", { id: dicOne.id }); await fresh(); })
          : dicOne.on
            ? button("Stop", async () => { if (await sure(`Stop ${dicOne.name}?`, "Everybody who plays is disconnected.", "Stop", true)) await turn(dicOne, "stop"); })
            : button("Start", () => turn(dicOne, "start"), "primary"),
      ),
    );
  }

  /** Reads everything again and draws it. */
  async function fresh() {
    const dicAll = await get("/api/games");
    // Drawn again only when something is different, so that nobody loses the button under the finger.
    const strNow = JSON.stringify([dicAll, dicAll.servers.map((dicOne) => ago(dicOne.saved))]);
    if (strNow === strDrawn) return;
    strDrawn = strNow;
    elmList.replaceChildren(...(dicAll.servers.length ? dicAll.servers.map(entry) : [empty("gamepad-2", "No servers yet", "Minecraft, Terraria and many more.")]));
  }

  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Other games"), button("Add server", add, "primary")), card("", "", elmList));
  await fresh();
  const intAgain = setInterval(() => document.hidden || document.querySelector("dialog") || fresh().catch(() => {}), 3000);
  return () => clearInterval(intAgain);
}
