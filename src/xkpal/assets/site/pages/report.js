/* The report of a month: how long the server was there, what broke, who came and what was done. */

import { bars } from "/site/bars.js";
import { button, card, choice, empty, icon, make, table } from "/site/dom.js";
import { get } from "/site/link.js";
import { lasting, month, number, when } from "/site/words.js";

export async function show(elmPage) {
  const elmBody = make("div", { class: "report" });
  const elmMonth = make("span", {});

  /** A number with its name. */
  const stat = (strIcon, strName, strValue) => make("div", { class: "card stat bare" }, make("header", {}, icon(strIcon), make("span", {}, strName)), make("strong", {}, strValue));

  /** Shows a month. */
  async function read(strMonth) {
    const dicAll = await get(`/api/report?month=${strMonth}`);
    const lstStats = [
      stat("activity", "Online", dicAll.share === null ? "–" : `${number(dicAll.share)}%`),
      stat("circle-alert", "Broken", lasting(dicAll.broken)),
      stat("hammer", "Maintenance", lasting(dicAll.planned)),
      ...(dicAll.promise ? [stat("scroll-text", "Time owed", lasting(dicAll.owed))] : []),
      stat("refresh-cw", "Restarts", number(dicAll.restarts)),
      stat("archive", "Backups", number(dicAll.backups)),
      ...(dicAll.players ? [stat("users", "Most players in a day", number(dicAll.players.most)), stat("user", "New players", number(dicAll.players.new))] : []),
    ];
    const lstNotes = [];
    if (dicAll.promise) lstNotes.push(`Promised: ${number(dicAll.promise)}%. Maintenance does not count against it.`);
    if (dicAll.unknown >= 60) lstNotes.push(`For ${lasting(dicAll.unknown)} nobody looked, because the app was closed.`);
    const lstBreaks = dicAll.breaks.map((dicOne) => [when(dicOne.from), lasting((dicOne.to || Date.now() / 1000) - dicOne.from), dicOne.why || "–"]);
    const lstDone = dicAll.done.map((dicOne) => [dicOne.title, dicOne.detail || "–", when(dicOne.at)]);
    elmMonth.replaceChildren(choice(dicAll.months.map((strOne) => [strOne, month(strOne), "no"]), dicAll.month, "Month", read));
    elmBody.replaceChildren(
      make("p", { class: "paper" }, `${dicAll.server}, ${month(dicAll.month)}`),
      card("Time online", "", bars(dicAll.days), ...lstNotes.map((strNote) => make("p", { class: "soft" }, strNote))),
      make("section", { class: "numbers" }, ...lstStats),
      card("What broke", "", lstBreaks.length ? table(["Broke", "For", "Why"], lstBreaks) : empty("circle-check", "Nothing broke in this month.")),
      ...(lstDone.length ? [card("What was done", "", table(["Event", "Details", "When"], lstDone))] : []),
    );
  }

  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Report"), elmMonth, button("Print", () => window.print())), elmBody);
  await read("");
}
