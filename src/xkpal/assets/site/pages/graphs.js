/* The server's numbers as curves: the small one below a number, and the large one with the last seven days. */

import { button, draw, make, open, tabs } from "/site/dom.js";
import { get } from "/site/link.js";
import { shown } from "/site/speech.js";
import { count, hour, number, size, weekday, when } from "/site/words.js";

const [WIDE, HIGH] = [200, 62]; // The size of the small drawing, which is stretched to its card.
const HOURS = 6 * 3600;
const WEEK = 7 * 86400;

/** What each number is: its place in a row, its color, its top, and how a value is said. */
export const READINGS = [
  { name: "Players", icon: "users", color: "blue", column: 3, top: (_dblHighest, dicNow) => dicNow.most || 32, say: (dblOne) => count(Math.round(dblOne), "player") },
  { name: "Server speed", icon: "zap", color: "green", column: 4, top: () => 60, say: (dblOne) => `${number(Math.round(dblOne))} fps` },
  { name: "Memory", icon: "memory-stick", color: "purple", column: 2, top: (dblHighest) => dblHighest * 1.2 || 1024 ** 3, say: size },
  { name: "Processor", icon: "cpu", color: "orange", column: 1, top: (dblHighest) => Math.max(100, dblHighest), say: (dblOne) => `${Math.round(dblOne)}%` },
];

/** The rows in pieces. The server says where there was a pause. */
function pieces(lstRows) {
  const lstPieces = [];
  for (const lstRow of lstRows) {
    if (!lstPieces.length || lstRow[5]) lstPieces.push([]);
    lstPieces.at(-1).push(lstRow);
  }
  return lstPieces;
}

/** Makes a long list short by taking the middle of neighbors, so a curve is calm. */
function calm(lstPoints, intEach) {
  if (intEach < 2) return lstPoints;
  const middle = (lstPart, intAt) => lstPart.reduce((dblSum, lstOne) => dblSum + lstOne[intAt], 0) / lstPart.length;
  return Array.from({ length: Math.ceil(lstPoints.length / intEach) }, (_, intAt) => {
    const lstPart = lstPoints.slice(intAt * intEach, (intAt + 1) * intEach);
    // The first and the last moment stay, so a curve begins and ends where it did.
    const dblAt = intAt === 0 ? lstPart[0][0] : (intAt + 1) * intEach >= lstPoints.length ? lstPart.at(-1)[0] : middle(lstPart, 0);
    return [dblAt, middle(lstPart, 1)];
  });
}

/** Draws the curve and the color below it. `place` turns a time and a value into a spot. */
function paint(lstRows, dicReading, intMost, dblBottom, place) {
  const strColor = `var(--${dicReading.color})`;
  const strFade = `fade-${dicReading.color}-${dblBottom}`; // The same drawing twice on a page may share it.
  const intEach = Math.ceil(lstRows.length / intMost);
  const elmFade = draw(
    "linearGradient",
    { id: strFade, gradientUnits: "userSpaceOnUse", x1: 0, x2: 0, y1: 0, y2: dblBottom },
    draw("stop", { offset: 0, "stop-color": strColor, "stop-opacity": 0.5 }),
    draw("stop", { offset: 1, "stop-color": strColor, "stop-opacity": 0.04 }),
  );
  const lstDrawn = pieces(lstRows).flatMap((lstPiece) => {
    const lstSpots = calm(lstPiece.map((lstRow) => [lstRow[0], lstRow[dicReading.column]]), intEach).map(([dblAt, dblValue]) => place(dblAt, dblValue));
    // A single reading between two pauses is still worth a dot.
    if (lstSpots.length === 1) lstSpots.push([lstSpots[0][0] + 1, lstSpots[0][1]]);
    const strPath = lstSpots.map(([dblLeft, dblHigh]) => `${dblLeft.toFixed(1)} ${dblHigh.toFixed(1)}`).join("L");
    return [
      draw("path", { d: `M${lstSpots[0][0].toFixed(1)} ${dblBottom}L${strPath}L${lstSpots.at(-1)[0].toFixed(1)} ${dblBottom}Z`, fill: `url(#${strFade})` }),
      draw("path", { d: `M${strPath}`, fill: "none", stroke: strColor, "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round", "vector-effect": "non-scaling-stroke" }),
    ];
  });
  return [draw("defs", {}, elmFade), ...lstDrawn];
}

/** The highest value of a list of rows. */
const highest = (lstRows, dicReading) => lstRows.reduce((dblMost, lstRow) => Math.max(dblMost, lstRow[dicReading.column]), 0);

/** The curve below a number. It is drawn from the last hours. */
export function curve(lstRows, dicReading, dicNow) {
  const elmCurve = draw("svg", { viewBox: `0 0 ${WIDE} ${HIGH}`, preserveAspectRatio: "none", "aria-hidden": "true" });
  if (lstRows.length < 2) return elmCurve;
  const [dblFirst, dblLast] = [lstRows[0][0], lstRows.at(-1)[0]];
  const dblTop = Math.max(dicReading.top(highest(lstRows, dicReading), dicNow), 1);
  elmCurve.append(...paint(lstRows, dicReading, 80, HIGH, (dblAt, dblValue) => [((dblAt - dblFirst) / Math.max(dblLast - dblFirst, 1)) * WIDE, HIGH - 4 - Math.min(dblValue / dblTop, 1) * (HIGH - 12)]));
  return elmCurve;
}

/** The full hours or the starts of the days between two moments. */
function ticks(dblFirst, dblLast, blnDays) {
  const dtmTick = new Date(dblFirst * 1000);
  if (blnDays) dtmTick.setHours(24, 0, 0, 0);
  else dtmTick.setHours(dtmTick.getHours() + 1, 0, 0, 0);
  const lstTicks = [];
  while (dtmTick / 1000 < dblLast) {
    lstTicks.push(dtmTick / 1000);
    if (blnDays) dtmTick.setDate(dtmTick.getDate() + 1);
    else dtmTick.setHours(dtmTick.getHours() + 1);
  }
  return lstTicks;
}

/** The large drawing, as wide as its place on the screen, so the letters are never stretched. */
function plot(elmPlace, elmSpot, lstRows, dicReading, dicNow, dblSpan) {
  const [intWide, intHigh] = [Math.max(280, elmPlace.clientWidth), room()];
  const dblLast = Math.max(Date.now() / 1000, lstRows.at(-1)?.[0] || 0);
  const [dblFirst, blnDays] = [dblLast - dblSpan, dblSpan > HOURS];
  const dblTop = Math.max(dicReading.top(highest(lstRows, dicReading), dicNow), 1);
  // The scale beside the drawing gets as much room as its longest number needs.
  const lstScale = [0, 0.5, 1].map((dblPart) => (dblPart ? shown(dicReading.say(dblTop * dblPart)) : "0"));
  const [dblRight, dblBottom] = [intWide - 14 - 8 * Math.max(...lstScale.map((strMark) => strMark.length)), intHigh - 26];
  const place = (dblAt, dblValue) => [((Math.max(dblAt, dblFirst) - dblFirst) / dblSpan) * dblRight, dblBottom - Math.min(dblValue / dblTop, 1) * (dblBottom - 10)];
  const elmDrawing = draw("svg", { viewBox: `0 0 ${intWide} ${intHigh}`, width: intWide, height: intHigh, "aria-hidden": "true" });
  for (const [intStep, strMark] of lstScale.entries()) {
    const dblAt = place(dblFirst, (dblTop * intStep) / 2)[1];
    elmDrawing.append(draw("path", { class: "rule", d: `M0 ${dblAt}H${dblRight}` }), draw("text", { x: dblRight + 8, y: dblAt + 4 }, strMark));
  }
  // On a phone only every other time has room.
  const lstTicks = ticks(dblFirst, dblLast, blnDays);
  const intEach = Math.ceil((lstTicks.length * 62) / dblRight);
  lstTicks.forEach((dblAt, intAt) => {
    const [dblLeft] = place(dblAt, 0);
    elmDrawing.append(draw("path", { class: "rule", d: `M${dblLeft} 10V${intHigh - 6}` }));
    if (intAt % intEach === 0 && dblLeft < dblRight - 20) elmDrawing.append(draw("text", { x: dblLeft + 6, y: intHigh - 8 }, blnDays ? weekday(dblAt) : hour(dblAt)));
  });
  if (lstRows.length > 1) elmDrawing.append(...paint(lstRows, dicReading, 170, dblBottom, place));
  const elmMark = draw("g", { class: "mark", visibility: "hidden" }, draw("path"), draw("circle", { r: 5, fill: `var(--${dicReading.color})` }));
  elmDrawing.append(elmMark);
  elmPlace.replaceChildren(elmDrawing);
  // The value under the mouse or the finger is said above the curve.
  elmPlace.onpointermove = (objEvent) => {
    if (!lstRows.length) return;
    const dblAt = dblFirst + ((objEvent.clientX - elmDrawing.getBoundingClientRect().left) / dblRight) * dblSpan;
    const lstNear = lstRows.reduce((lstBest, lstRow) => (Math.abs(lstRow[0] - dblAt) < Math.abs(lstBest[0] - dblAt) ? lstRow : lstBest));
    const [dblLeft, dblHigh] = place(lstNear[0], lstNear[dicReading.column]);
    elmMark.setAttribute("visibility", "visible");
    elmMark.firstChild.setAttribute("d", `M${dblLeft} 10V${dblBottom}`);
    elmMark.lastChild.setAttribute("cx", dblLeft);
    elmMark.lastChild.setAttribute("cy", dblHigh);
    elmSpot.replaceChildren(make("strong", {}, dicReading.say(lstNear[dicReading.column])), make("span", { class: "soft" }, when(lstNear[0])));
  };
  elmPlace.onpointerleave = () => {
    elmMark.setAttribute("visibility", "hidden");
    elmSpot.replaceChildren(...facts(lstRows, dicReading));
  };
  elmSpot.replaceChildren(...facts(lstRows, dicReading));
}

/** How high the drawing is. A phone that is held sideways has less room. */
const room = () => Math.min(300, Math.max(180, window.innerHeight - 300));

/** The highest and the usual value. */
function facts(lstRows, dicReading) {
  if (lstRows.length < 2) return [make("span", { class: "soft" }, "The curve starts when the server has run for a few minutes.")];
  const lstMost = lstRows.reduce((lstBest, lstRow) => (lstRow[dicReading.column] > lstBest[dicReading.column] ? lstRow : lstBest));
  const dblUsual = lstRows.reduce((dblSum, lstRow) => dblSum + lstRow[dicReading.column], 0) / lstRows.length;
  const fact = (strWhat, strValue, strMore = "") => make("span", {}, make("span", { class: "soft" }, strWhat), make("b", {}, strValue), strMore ? make("span", { class: "soft" }, strMore) : null);
  return [fact("Highest", dicReading.say(lstMost[dicReading.column]), when(lstMost[0])), fact("Average", dicReading.say(dblUsual))];
}

/** Opens the large view with the number that was clicked. `now` says how the server is doing. */
export function large(dicReading, now) {
  let [dicChosen, dblSpan, lstRows] = [dicReading, HOURS, []];
  const [elmPlace, elmSpot] = [make("div", { class: "graph" }), make("p", { class: "facts", "aria-live": "off" })];
  const show = () => elmPlace.isConnected && plot(elmPlace, elmSpot, lstRows, dicChosen, now(), dblSpan);
  const read = async () => {
    const dblAsked = dblSpan;
    const lstNew = await get(dblAsked > HOURS ? "/api/graph?days=7" : "/api/graph");
    if (dblAsked !== dblSpan) return; // Another length was chosen in the meantime.
    lstRows = lstNew;
    show();
  };
  const fncResize = () => show();
  window.addEventListener("resize", fncResize);
  const intClock = setInterval(() => document.hidden || read().catch(() => {}), 30000);
  const elmWhat = tabs(READINGS.map((dicOne) => [dicOne.name, dicOne.name]), dicReading.name, (strName) => {
    dicChosen = READINGS.find((dicOne) => dicOne.name === strName);
    show();
  });
  const elmLong = tabs([["6", "6 hours"], ["7", "7 days"]], "6", (strLong) => {
    dblSpan = strLong === "7" ? WEEK : HOURS;
    return read();
  });
  const wait = open("Graphs", (close) => [make("div", { class: "choices" }, elmWhat, elmLong), elmSpot, elmPlace, make("div", { class: "foot" }, button("Done", () => close(), "primary"))]);
  read();
  return wait.finally(() => {
    clearInterval(intClock);
    window.removeEventListener("resize", fncResize);
  });
}
