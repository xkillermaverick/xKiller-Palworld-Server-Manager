/* What happens at set times: the week, every entry, and the window to change one. */

import { button, card, choice, empty, field, icon, line, make, open, say, sure, tabs, toggle } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { current } from "/site/speech.js";
import { hour, soon } from "/site/words.js";

const WEEKDAYS = [["Mon", "Monday"], ["Tue", "Tuesday"], ["Wed", "Wednesday"], ["Thu", "Thursday"], ["Fri", "Friday"], ["Sat", "Saturday"], ["Sun", "Sunday"]];
const WHO = [["always", "Do it anyway"], ["wait", "Wait until they are gone"], ["empty", "Skip it"], ["players", "Only do it then"]];
// The picture and the color of each kind.
const LOOKS = {
  restart: ["refresh-cw", "blue"],
  start: ["play", "green"],
  stop: ["power", "red"],
  update: ["download", "indigo"],
  files: ["shield-check", "gray"],
  save: ["save", "teal"],
  backup: ["archive", "orange"],
  say: ["megaphone", "yellow"],
  preset: ["sliders-horizontal", "purple"],
  command: ["square-terminal", "gray"],
  program: ["app-window", "gray"],
  season: ["trophy", "yellow"],
  reset: ["history", "purple"],
};

/** The colored picture of a kind. */
function tile(strDo, strMore = "") {
  const [strIcon, strShade] = LOOKS[strDo] || LOOKS.save;
  return make("span", { class: `tile ${strShade} ${strMore}` }, icon(strIcon));
}

/** A time such as 04:00 the way the reader writes it. It stays the time of the server's computer. */
const clock = (strTime) => hour(new Date(`2000-01-01T${strTime}`).getTime() / 1000);

/** A day so many days after another one. At noon, so no clock change can move it. */
function after(strDay, intDays) {
  const dtmDay = new Date(`${strDay}T12:00:00`);
  dtmDay.setDate(dtmDay.getDate() + intDays);
  return dtmDay;
}

/** A row of the window. */
const row = (strTitle, ...lstControls) => line(strTitle, "", ...lstControls);

/** Asks for a number, with its unit behind it. */
function amount(strLabel, intNow, intLeast, intMost, strUnit) {
  const elmBox = make("input", { type: "number", class: "field number", min: intLeast, max: intMost, value: intNow, inputmode: "numeric", "aria-label": strLabel });
  return { elmBox, elmRow: row(strLabel, elmBox, make("span", { class: "soft" }, strUnit)) };
}

/** The window for one entry. Gives what was chosen, "delete", or nothing. */
function edit(dicOne, dicAll) {
  const blnNew = !dicOne.id;
  return open(blnNew ? "New entry" : "Edit entry", (close) => {
    let [strWhen, setDays] = [dicOne.when, new Set(dicOne.days)];
    // Each server can do its own things. What was chosen stays where it can.
    const kinds = (strServer) => (strServer ? dicAll.gameKinds : dicAll.kinds);
    const lstServers = [...(dicAll.kinds.length ? [["", "Palworld"]] : []), ...dicAll.games.map(([strId, strName]) => [strId, strName, "no"])];
    const elmServer = choice(lstServers, dicOne.server, "Server", () => {
      const strWas = elmDo.value;
      elmDo.replaceChildren(...kinds(elmServer.value).map(([strDo, strTitle]) => make("option", { value: strDo }, strTitle)));
      elmDo.value = strWas;
      if (elmDo.selectedIndex < 0) elmDo.selectedIndex = 0;
      fit();
    });
    const elmDo = choice(kinds(dicOne.server), dicOne.do, "What", () => fit());
    const { elmInput: elmText, elmAll: elmWords } = field("Message", { maxlength: 300, value: ["say", "command"].includes(dicOne.do) ? dicOne.text : "" });
    // A preset that was deleted stays in the list, so nothing else is chosen by accident.
    const lstSets = dicOne.do === "preset" && dicOne.text && !dicAll.presets.includes(dicOne.text) ? [[dicOne.text, `${dicOne.text} (deleted)`]] : [];
    const elmPreset = choice([...lstSets, ...dicAll.presets.map((strName) => [strName, strName])], dicOne.do === "preset" ? dicOne.text : dicAll.presets[0], "Preset");
    const elmSet = row("Preset", elmPreset);
    const { elmBox: elmHours, elmRow: elmBack } = amount("Back to normal after", dicOne.hours, 0, 8760, "hours");
    const elmWhen = tabs([["days", "On set days"], ["every", "Again and again"], ["once", "Once"]], strWhen, (strChosen) => {
      strWhen = strChosen;
      fit();
    });
    const elmTime = make("input", { type: "time", class: "field number", value: dicOne.time, "aria-label": "Time", required: true });
    const elmDate = make("input", { type: "date", class: "field", value: dicOne.date || after(dicAll.today, 1).toLocaleDateString("sv"), min: dicAll.today, "aria-label": "Date", required: true });
    const { elmBox: elmEvery, elmRow: elmAgain } = amount("Every", dicOne.every, 5, 43200, "minutes");
    const [elmTimeRow, elmDateRow] = [row("Time", elmTime), row("Date", elmDate)];
    const elmDays = make(
      "div",
      { class: "weekdays", role: "group", "aria-label": "Days" },
      ...WEEKDAYS.map(([strDay, strName]) => {
        const elmDay = make("button", { type: "button", "aria-label": strName, "aria-pressed": String(setDays.has(strDay)) }, strDay);
        elmDay.addEventListener("click", () => {
          setDays.has(strDay) ? setDays.delete(strDay) : setDays.add(strDay);
          elmDay.setAttribute("aria-pressed", String(setDays.has(strDay)));
        });
        return elmDay;
      }),
    );
    const elmWho = choice(WHO, dicOne.who, "If somebody is playing", () => fit());
    const elmWhoRow = row("If somebody is playing", elmWho);
    const { elmBox: elmWarn, elmRow: elmWarnRow } = amount("Warn players", dicOne.warn, 0, 60, "minutes before");
    const elmLate = toggle(dicOne.late, "Catch up", async () => {});
    const elmLateRow = line("Catch up", "Do it later if the app was closed at that time.", elmLate);

    /** Shows only what belongs to the choices. */
    function fit() {
      const [strDo, blnTimed] = [elmDo.value, strWhen !== "every"];
      elmWords.hidden = !["say", "command"].includes(strDo);
      elmWords.firstChild.replaceWith(make("span", {}, strDo === "command" ? "Command" : "Message"));
      elmSet.hidden = elmBack.hidden = strDo !== "preset";
      elmDays.hidden = strWhen !== "days";
      elmDateRow.hidden = strWhen !== "once";
      elmTimeRow.hidden = elmLateRow.hidden = !blnTimed;
      elmAgain.hidden = blnTimed;
      elmWhoRow.hidden = strDo === "start";
      elmWarnRow.hidden = !dicAll.closing.includes(strDo) || !["always", "players"].includes(elmWho.value);
    }
    fit();

    /** Everything as the server wants it. */
    const chosen = () => ({
      server: elmServer.value,
      do: elmDo.value,
      text: elmDo.value === "preset" ? elmPreset.value : elmText.value,
      hours: Number(elmHours.value) || 0,
      when: strWhen,
      time: elmTime.value,
      date: elmDate.value,
      days: [...setDays],
      every_minutes: Number(elmEvery.value) || 60,
      who: elmWho.value,
      warn_minutes: Number(elmWarn.value) || 0,
      late: elmLate.checked,
    });
    /** Saves it. The window only closes when the server took it, so nothing has to be typed twice. */
    const keep = async () => close((await post("/api/timetable/save", { id: dicOne.id || "", plan: chosen() })).said);
    const drop = async () => {
      if (await sure("Delete this entry?", "", "Delete", true)) close((await post("/api/timetable/remove", { id: dicOne.id })).said);
    };
    return [
      ...(dicAll.games.length || dicOne.server ? [row("Server", elmServer)] : []),
      row("What", elmDo),
      elmWords,
      elmSet,
      elmBack,
      elmWhen,
      elmDays,
      elmDateRow,
      elmTimeRow,
      elmAgain,
      elmWhoRow,
      elmWarnRow,
      elmLateRow,
      make("div", { class: "foot" }, blnNew ? null : make("div", { class: "apart" }, button("Delete", drop, "danger")), button("Cancel", () => close()), button(blnNew ? "Add" : "Save", keep, "primary")),
    ];
  });
}

export async function show(elmPage) {
  let dicAll = {};
  const elmZone = make("p", { class: "soft zone" });
  const elmWeek = make("div", { class: "week" });
  const elmList = make("div", {});
  const elmTop = make("div", { class: "controls" });

  /** Opens an entry, or a new one, and shows the page again when it was changed. */
  async function change(dicOne) {
    const strSaid = await edit(dicOne, dicAll);
    if (!strSaid) return;
    say(strSaid);
    await read();
  }
  const fresh = () => ({ server: dicAll.kinds.length ? "" : dicAll.games[0][0], do: (dicAll.kinds[0] || dicAll.gameKinds[0])[0], text: "", when: "days", time: "04:00", days: WEEKDAYS.map(([strDay]) => strDay), every: 360, date: "", warn: 10, who: "always", late: false, hours: 0 });

  /** One of the next seven days, with what happens on it. */
  function column(lstDay, intDay) {
    const dtmDay = after(dicAll.today, intDay);
    const strName = new Intl.DateTimeFormat(current(), { weekday: "short" }).format(dtmDay);
    return make(
      "div",
      { class: `weekday${intDay ? "" : " now"}` },
      make("header", { translate: "no" }, make("span", {}, strName), make("strong", {}, String(dtmDay.getDate()))),
      ...lstDay.map(([strTime, strId]) => {
        const dicOne = dicAll.plans.find((dicPlan) => dicPlan.id === strId);
        const lstWords = [tile(dicOne.do), make("span", { class: "words" }, make("strong", {}, clock(strTime)), make("small", {}, dicOne.text || dicOne.title))];
        return dicOne.mine ? make("button", { type: "button", class: "moment", onclick: () => change(dicOne).catch((objError) => say(objError.message, true)) }, ...lstWords) : make("div", { class: "moment" }, ...lstWords);
      }),
    );
  }

  /** One entry with its words, its next time and what came of the last one. */
  function entry(dicOne) {
    const strState = dicOne.until ? `On until ${soon(dicOne.until)}` : dicOne.next && dicOne.when !== "once" ? `Next: ${soon(dicOne.next)}` : !dicOne.next && dicOne.done && !dicOne.note ? "Done" : "";
    const elmWords = make("div", { class: "words" }, make("span", {}, dicOne.title), ...[dicOne.words, strState, dicOne.note ? `Left out the last time: ${dicOne.note}` : ""].filter(Boolean).map((strPart) => make("small", { class: "soft" }, strPart)));
    const turn = async (blnOn) => {
      await post("/api/timetable/turn", { id: dicOne.id, on: blnOn });
      await read();
    };
    return make("div", { class: "line plan" }, tile(dicOne.do, "large"), elmWords, make("div", { class: "controls" }, ...(dicOne.mine ? [button("Edit", () => change(dicOne)), toggle(dicOne.on, dicOne.title, turn)] : [make("small", { class: "soft" }, dicOne.on ? "On" : "Off")])));
  }

  /** Draws the whole page. */
  function draw() {
    const blnAny = dicAll.plans.length > 0;
    elmTop.replaceChildren(...[blnAny || !dicAll.on ? toggle(dicAll.on, "Timetable", (blnOn) => post("/api/timetable/switch", { on: blnOn }).then(read)) : null, dicAll.on && dicAll.kinds.length + dicAll.games.length ? button("Add", () => change(fresh()), "primary", "plus") : null].filter(Boolean));
    // Everybody plans in the time of the server's computer. Somebody far away has to know that.
    const blnFar = dicAll.ahead !== -new Date().getTimezoneOffset();
    elmZone.hidden = !blnFar || !blnAny;
    const strThere = hour(Date.now() / 1000 + (dicAll.ahead + new Date().getTimezoneOffset()) * 60);
    elmZone.textContent = `The times are those of the server. It is ${strThere} there.`;
    elmWeek.hidden = !dicAll.on || !dicAll.week.some((lstDay) => lstDay.length);
    elmWeek.replaceChildren(...dicAll.week.map(column));
    elmList.replaceChildren(
      ...(!dicAll.on
        ? [empty("calendar-clock", "The timetable is off")]
        : blnAny
          ? dicAll.plans.map(entry)
          : [empty("calendar-clock", "Nothing is planned yet.")]),
    );
  }
  const read = async () => {
    dicAll = await get("/api/timetable");
    draw();
  };
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Timetable"), elmTop), elmZone, elmWeek, card("", "", elmList));
  await read();
  // The next times move on by themselves.
  const intAgain = setInterval(() => document.hidden || document.querySelector("dialog") || read().catch(() => {}), 30000);
  return () => clearInterval(intAgain);
}
