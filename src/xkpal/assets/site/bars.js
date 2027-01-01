/* The time online as bars, one for each day. The control panel and the website draw it the same way. */

import { make } from "/site/dom.js";
import { shown } from "/site/speech.js";
import { date, lasting, number } from "/site/words.js";

/** How much of the time the server was there, in percent and never rounded up. Nothing when it was never meant to be. */
export const share = (dicTimes) => (dicTimes.up + dicTimes.broken ? Math.floor((dicTimes.up / (dicTimes.up + dicTimes.broken)) * 10000) / 100 : null);

/** What a day was like. */
function look(dicDay) {
  const dblShare = share(dicDay);
  if (dblShare === null) return dicDay.planned ? "planned" : "none";
  return !dicDay.broken ? "good" : dblShare >= 99 ? "warning" : "bad";
}

/** The start of a day such as "2026-12-31", in seconds. */
const start = (strDay) => new Date(`${strDay}T12:00:00`).getTime() / 1000;

/** One bar for each day, with the first and the last date under them. Each bar says what happened on its day. */
export function bars(lstDays) {
  const elmBars = make("div", { class: "bars" }, ...lstDays.map((dicDay) => {
    const dblShare = share(dicDay);
    const lstWords = [date(start(dicDay.day)), shown(dblShare === null ? "The server was off." : `Online ${number(dblShare)}% of the time.`)];
    for (const [strName, strTitle] of [["broken", "Broken"], ["planned", "Maintenance"], ["unknown", "Not known"]]) if (dicDay[strName] >= 1) lstWords.push(`${shown(strTitle)}: ${shown(lasting(dicDay[strName]))}`);
    return make("i", { class: look(dicDay), role: "img", title: lstWords.join("\n"), "aria-label": lstWords.join(", "), translate: "no" });
  }));
  return make("div", {}, elmBars, make("div", { class: "ends" }, make("small", {}, date(start(lstDays[0].day))), make("small", {}, date(start(lstDays.at(-1).day)))));
}
