/* Numbers, times and sizes in words. */

import { chosen, current } from "/site/speech.js";

const dicTools = {};

/** One of the browser's tools for a language. Until somebody chooses one, numbers and times follow the browser. */
function tool(strName, fncMake) {
  const strCode = chosen() || strName === "ago" ? current() : undefined;
  return (dicTools[`${strName} ${strCode}`] ||= fncMake(strCode));
}
const whenTool = () => tool("when", (strCode) => new Intl.DateTimeFormat(strCode, { dateStyle: "medium", timeStyle: "short" }));
const hourTool = () => tool("hour", (strCode) => new Intl.DateTimeFormat(strCode, { timeStyle: "short" }));
const dayTool = () => tool("day", (strCode) => new Intl.DateTimeFormat(strCode, { weekday: "long", day: "numeric", month: "long" }));
const dateTool = () => tool("date", (strCode) => new Intl.DateTimeFormat(strCode, { day: "numeric", month: "short" }));
const longTool = () => tool("long", (strCode) => new Intl.DateTimeFormat(strCode, { dateStyle: "medium" }));
const yearTool = () => tool("year", (strCode) => new Intl.DateTimeFormat(strCode, { dateStyle: "long" }));
const weekTool = () => tool("week", (strCode) => new Intl.DateTimeFormat(strCode, { weekday: "long" }));
const shortTool = () => tool("short", (strCode) => new Intl.DateTimeFormat(strCode, { weekday: "short" }));
const monthTool = () => tool("month", (strCode) => new Intl.DateTimeFormat(strCode, { month: "long", year: "numeric" }));
const numberTool = () => tool("number", (strCode) => new Intl.NumberFormat(strCode));
const tenthTool = () => tool("tenth", (strCode) => new Intl.NumberFormat(strCode, { minimumFractionDigits: 1, maximumFractionDigits: 1 }));
const agoTool = () => tool("ago", (strCode) => new Intl.RelativeTimeFormat(strCode, { numeric: "auto" }));

/** A number with its separators. */
export const number = (dblValue) => numberTool().format(dblValue);

/** A moment in words. A space that never breaks behind "31 дек." or "2026." says that no new sentence begins there. */
const moment = (objTool, varAt) => objTool.format(varAt).replaceAll(". ", ".\u00a0");

/** A day and a time. `dblAt` counts seconds. */
export const when = (dblAt) => (dblAt ? moment(whenTool(), dblAt * 1000) : "Not yet");

/** The name of a day: today, yesterday, or its date. */
export function day(dblAt) {
  const [dtmThen, dtmNow] = [new Date(dblAt * 1000), new Date()];
  const intFar = Math.round((new Date(dtmThen).setHours(0, 0, 0, 0) - new Date(dtmNow).setHours(0, 0, 0, 0)) / 86400000);
  const strSaid = intFar === 0 || intFar === -1 ? agoTool().format(intFar, "day") : moment(dtmThen.getFullYear() === dtmNow.getFullYear() ? dayTool() : yearTool(), dtmThen);
  return strSaid[0].toUpperCase() + strSaid.slice(1);
}

/** A date that fits beside a name. */
export const date = (dblAt) => moment(new Date(dblAt * 1000).getFullYear() === new Date().getFullYear() ? dateTool() : longTool(), dblAt * 1000);

/** A moment in the coming days: tomorrow, the name of the day, or its date, each with the time. */
export function soon(dblAt) {
  const dtmThen = new Date(dblAt * 1000);
  const intFar = Math.round((new Date(dtmThen).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 86400000);
  if (intFar < 0 || intFar > 6) return when(dblAt);
  const strDay = intFar < 2 ? agoTool().format(intFar, "day") : weekTool().format(dtmThen);
  return `${strDay[0].toUpperCase()}${strDay.slice(1)}, ${hour(dblAt)}`;
}

/** A month such as "2026-12" in words. */
export const month = (strMonth) => monthTool().format(new Date(`${strMonth}-02T12:00:00`));

/** The name of a day, short enough for the edge of a graph. */
export const weekday = (dblAt) => shortTool().format(dblAt * 1000);

/** Only the time. */
export const hour = (dblAt) => hourTool().format(dblAt * 1000);

/** How long ago something was, or when it will be. */
export function ago(dblAt) {
  if (!dblAt) return "Not yet";
  const dblFar = dblAt - Date.now() / 1000;
  const dblSize = Math.abs(dblFar);
  if (dblSize < 45) return dblFar > 0 ? "In a moment" : "Just now";
  const [intEach, strUnit] = [[2592000, "month"], [86400, "day"], [3600, "hour"], [60, "minute"]].find(([intOne]) => dblSize >= intOne * 0.95) || [60, "minute"];
  const strSaid = agoTool().format(Math.round(dblFar / intEach), strUnit);
  return strSaid[0].toUpperCase() + strSaid.slice(1);
}

/** A stretch of time, such as 3 h 20 min. */
export function lasting(dblSeconds) {
  const intMinutes = Math.floor(dblSeconds / 60);
  const [intDays, intHours] = [Math.floor(intMinutes / 1440), Math.floor((intMinutes % 1440) / 60)];
  if (intDays) return `${intDays} d ${intHours} h`;
  if (intHours) return `${intHours} h ${intMinutes % 60} min`;
  return intMinutes ? `${intMinutes} min` : `${Math.max(0, Math.floor(dblSeconds))} s`;
}

/** A size in bytes. */
export function size(intBytes) {
  const intStep = intBytes > 0 ? Math.min(4, Math.floor(Math.log(intBytes) / Math.log(1024))) : 0;
  const dblValue = intBytes / 1024 ** intStep;
  return `${dblValue >= 100 || !intStep ? Math.round(dblValue) : tenthTool().format(dblValue)} ${["B", "KB", "MB", "GB", "TB"][intStep]}`;
}

/** "1 player", "2 players". */
export const count = (intMany, strOne, strMore = `${strOne}s`) => `${number(intMany)} ${intMany === 1 ? strOne : strMore}`;
