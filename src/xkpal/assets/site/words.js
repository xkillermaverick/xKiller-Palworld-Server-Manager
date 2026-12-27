/* Numbers, times and sizes in words. */

const objWhen = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const objHour = new Intl.DateTimeFormat(undefined, { timeStyle: "short" });
const objNumber = new Intl.NumberFormat();
const objAgo = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

/** A number with its separators. */
export const number = (dblValue) => objNumber.format(dblValue);

/** A day and a time. `dblAt` counts seconds. */
export const when = (dblAt) => (dblAt ? objWhen.format(dblAt * 1000) : "Never");

/** Only the time. */
export const hour = (dblAt) => objHour.format(dblAt * 1000);

/** How long ago something was, or when it will be. */
export function ago(dblAt) {
  if (!dblAt) return "Never";
  const dblFar = dblAt - Date.now() / 1000;
  const dblSize = Math.abs(dblFar);
  if (dblSize < 45) return dblFar > 0 ? "In a moment" : "Just now";
  const [intEach, strUnit] = [[2592000, "month"], [86400, "day"], [3600, "hour"], [60, "minute"]].find(([intOne]) => dblSize >= intOne * 0.95) || [60, "minute"];
  const strSaid = objAgo.format(Math.round(dblFar / intEach), strUnit);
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
  return `${dblValue >= 100 || !intStep ? Math.round(dblValue) : dblValue.toFixed(1)} ${["B", "KB", "MB", "GB", "TB"][intStep]}`;
}

/** "1 player", "2 players". */
export const count = (intMany, strOne, strMore = `${strOne}s`) => `${number(intMany)} ${intMany === 1 ? strOne : strMore}`;
