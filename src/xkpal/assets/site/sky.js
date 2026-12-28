/* The view behind the server's name. It shows how the server is doing, as a weather app shows the weather.
 *
 * It is the same view as in the app: running follows the time of day and lights a lantern for each player, stopped is a
 * quiet night, starting is dawn, stopping is dusk, and a server that does not answer is under gray cloud.
 */

import { draw } from "/site/dom.js";

const WIDE = 1000;
const HIGH = 240;
const GROUND = 214;
const RISE = 46;
// The sky from top to bottom, the far and the near hills, the glow, and what is in the sky.
const MOODS = {
  day: { sky: ["#0A4FA8", "#2378CF", "#7DBBEC"], far: "#2F6FA6", near: "#17496B", glow: "#FFF3C4", sun: 0.74, clouds: "#FFFFFF", lit: true },
  morning: { sky: ["#1D4C94", "#5F7FBE", "#F6C08E"], far: "#6C6A97", near: "#2C3A63", glow: "#FFD9A0", sun: 0.2, clouds: "#FFE7D2", lit: true },
  evening: { sky: ["#2A2A6E", "#9A4778", "#F79A5B"], far: "#6B3B6C", near: "#2B2147", glow: "#FFC27A", sun: 0.14, clouds: "#FFC9A3", lit: true },
  night: { sky: ["#0B1744", "#1E3677", "#4F6BB0"], far: "#24407E", near: "#101E49", glow: "#9DB7FF", stars: 0.8, lit: true },
  asleep: { sky: ["#0D0F1C", "#1B1F36", "#33395A"], far: "#222742", near: "#10121F", stars: 1 },
  dawn: { sky: ["#1F2458", "#6C4482", "#F29A76"], far: "#4E3A6E", near: "#211F42", glow: "#FFB98A", stars: 0.35, sun: 0.02 },
  dusk: { sky: ["#17153C", "#4B2A5E", "#B9566A"], far: "#38264F", near: "#17132C", glow: "#E58A7A", stars: 0.5, sun: -0.12 },
  storm: { sky: ["#22272E", "#3A424C", "#5C6672"], far: "#39424C", near: "#1C2127", clouds: "#8A949F" },
};
const SOIL = { hills: ["#2F8F5B", 0.24], snow: ["#C9DCF2", 0.3], desert: ["#E0A35A", 0.3], volcano: ["#7A2B22", 0.3] };

/** The sky that fits what the server is doing and the time of day. */
export function mood(dicState) {
  if (dicState.asleep || ["stopped", "no_server"].includes(dicState.state)) return "asleep";
  if (["starting", "installing"].includes(dicState.state)) return "dawn";
  if (dicState.state === "stopping") return "dusk";
  if (dicState.state === "away") return "storm";
  const dblHour = new Date().getHours() + new Date().getMinutes() / 60;
  if (dblHour >= 5 && dblHour < 9) return "morning";
  if (dblHour >= 9 && dblHour < 17) return "day";
  return dblHour >= 17 && dblHour < 20.5 ? "evening" : "night";
}

/** Mixes two colors such as #0A4FA8. */
function blend(strFirst, strSecond, dblShare) {
  const part = (strColor, intAt) => parseInt(strColor.slice(intAt, intAt + 2), 16);
  return `#${[1, 3, 5].map((intAt) => Math.round(part(strFirst, intAt) * (1 - dblShare) + part(strSecond, intAt) * dblShare).toString(16).padStart(2, "0")).join("")}`;
}

/** The height of a hill at one point. */
function height(dblX, dblBase, dblRise, dblSeed) {
  const dblBack = (WIDE - dblX) / 100;
  const dblWave = Math.sin(dblBack * 0.62 + dblSeed) * 0.55 + Math.sin(dblBack * 1.31 + dblSeed * 2.3) * 0.3 + Math.sin(dblBack * 2.9 + dblSeed) * 0.1;
  return dblBase - dblRise * (0.5 + 0.5 * dblWave);
}

/** One row of hills. */
function ridge(dblBase, dblRise, dblSeed, strColor) {
  let strPath = `M0 ${HIGH + 10}`;
  for (let dblX = 0; dblX <= WIDE; dblX += 10) strPath += `L${dblX} ${height(dblX, dblBase, dblRise, dblSeed).toFixed(1)}`;
  return draw("path", { d: `${strPath}L${WIDE} ${HIGH + 10}Z`, fill: strColor });
}

const dot = (dblX, dblY, dblWide, dblHigh, strColor, dblStrong = 1) => draw("ellipse", { cx: dblX.toFixed(1), cy: dblY.toFixed(1), rx: dblWide.toFixed(1), ry: dblHigh.toFixed(1), fill: strColor, "fill-opacity": dblStrong });

/** The thing on the horizon: a great tree, peaks, flat rocks or a volcano. */
function landmark(strWhich, dblX, dblFoot, strColor, blnLit) {
  if (strWhich === "snow") {
    return [[-150, 96, 148], [136, 110, 158], [0, 163, 172]].flatMap(([dblAt, dblTall, dblBroad]) => [
      draw("path", { d: `M${dblX + dblAt} ${dblFoot - dblTall}l${dblBroad} ${dblTall}h${-2 * dblBroad}Z`, fill: strColor }),
      draw("path", { d: `M${dblX + dblAt} ${dblFoot - dblTall}l${dblBroad * 0.3} ${dblTall * 0.3}l${-dblBroad * 0.14} ${-dblTall * 0.06}l${-dblBroad * 0.1} ${dblTall * 0.1}l${-dblBroad * 0.11} ${-dblTall * 0.11}l${-dblBroad * 0.11} ${dblTall * 0.1}l${-dblBroad * 0.14} ${-dblTall * 0.03}Z`, fill: "#FFFFFF", "fill-opacity": blnLit ? 0.62 : 0.25 }),
    ]);
  }
  if (strWhich === "desert") {
    return [[-200, 82, 72], [190, 100, 82], [0, 134, 100]].map(([dblAt, dblTall, dblBroad]) =>
      draw("path", { d: `M${dblX + dblAt - dblBroad * 0.62} ${dblFoot - dblTall}h${dblBroad * 1.24}l${dblBroad * 0.16} ${dblTall * 0.24}l${dblBroad * 0.06} ${dblTall * 0.34}l${dblBroad * 0.6} ${dblTall * 0.42}h${-dblBroad * 2.9}l${dblBroad * 0.63} ${-dblTall * 0.44}l${dblBroad * 0.06} ${-dblTall * 0.34}Z`, fill: strColor }),
    );
  }
  if (strWhich === "volcano") {
    const dblTop = dblFoot - 144;
    return [
      blnLit ? draw("circle", { cx: dblX, cy: dblTop, r: 100, fill: "url(#lava)" }) : null,
      draw("path", { d: `M${dblX - 31} ${dblTop}l19 8h26l17 -8C${dblX + 72} ${dblTop + 77} ${dblX + 120} ${dblFoot - 29} ${dblX + 228} ${dblFoot}H${dblX - 228}C${dblX - 120} ${dblFoot - 29} ${dblX - 72} ${dblTop + 77} ${dblX - 31} ${dblTop}Z`, fill: strColor }),
    ].filter(Boolean);
  }
  const dblTall = 158;
  const lstCrown = [[-0.36, -0.57, 0.2, 0.1], [0.37, -0.6, 0.21, 0.107], [-0.2, -0.7, 0.235, 0.133], [0.2, -0.74, 0.235, 0.133], [0, -0.82, 0.224, 0.133], [0, -0.64, 0.33, 0.12]];
  return [
    draw("path", { d: `M${dblX - 21} ${dblFoot + 16}C${dblX - 5} ${dblFoot - 8} ${dblX - 5} ${dblFoot - 66} ${dblX - 19} ${dblFoot - 98}H${dblX + 19}C${dblX + 5} ${dblFoot - 63} ${dblX + 5} ${dblFoot - 16} ${dblX + 24} ${dblFoot + 16}Z`, fill: strColor }),
    ...lstCrown.map(([dblAt, dblUp, dblWide, dblHigh]) => dot(dblX + dblAt * dblTall, dblFoot + dblUp * dblTall, dblWide * dblTall, dblHigh * dblTall, strColor)),
  ];
}

/** Colors that run into one another. Each stop is [place, color, strength]. */
function fade(strId, strTag, dicLook, lstStops) {
  return draw(strTag, { id: strId, ...dicLook }, ...lstStops.map(([dblPlace, strColor, dblStrong]) => draw("stop", { offset: dblPlace, "stop-color": strColor, "stop-opacity": dblStrong })));
}

/** The whole view, for one mood, a number of players and a landscape. */
export function sky(strMood, intPlayers, strLandscape) {
  const dicLook = MOODS[strMood];
  const strWhich = SOIL[strLandscape] ? strLandscape : "hills";
  const [strSoil, dblShare] = SOIL[strWhich];
  const tint = (dblNear) => blend(blend(dicLook.far, dicLook.near, dblNear), strSoil, dblShare * (dicLook.lit ? 1 : 0.35));
  const [dblLightX, dblLightY] = dicLook.sun === undefined ? [900, 72] : [620, GROUND - dicLook.sun * HIGH * 0.85];
  // The right side with the landmark always stays in sight. On a phone the left side is cut off.
  const elmSky = draw("svg", { viewBox: `0 0 ${WIDE} ${HIGH}`, preserveAspectRatio: "xMaxYMax slice", "aria-hidden": "true" });
  elmSky.dataset.top = dicLook.sky[0]; // For a page that goes on above the view.
  elmSky.append(
    draw(
      "defs",
      {},
      fade("air", "linearGradient", { x2: 0, y2: 1 }, dicLook.sky.map((strColor, intAt) => [intAt / 2, strColor, 1])),
      fade("halo", "radialGradient", {}, [[0, dicLook.glow || "#fff", 0.6], [0.25, dicLook.glow || "#fff", 0.27], [1, dicLook.glow || "#fff", 0]]),
      fade("lava", "radialGradient", {}, [[0, "#FF7832", 0.8], [1, "#FF5A28", 0]]),
      fade("lamp", "radialGradient", {}, [[0, "#FFCD6E", 0.75], [1, "#FFCD6E", 0]]),
      fade("words", "linearGradient", {}, [[0, "#000", 0.42], [0.45, "#000", 0.34], [0.75, "#000", 0]]),
    ),
    draw("rect", { width: WIDE, height: HIGH, fill: "url(#air)" }),
  );
  for (let intStar = 0; dicLook.stars && intStar < 110; intStar += 1) {
    const dblBright = 0.35 + 0.65 * ((intStar * 0.5698402909) % 1);
    const dblSize = 0.5 + 0.7 * dblBright;
    elmSky.append(dot(((intStar * 0.6180339887) % 1) * WIDE, ((intStar * 0.7548776662) % 1) ** 1.3 * HIGH * 0.75, dblSize, dblSize, "#FFFFFF", (0.82 * dicLook.stars * dblBright).toFixed(2)));
  }
  if (dicLook.glow) elmSky.append(draw("circle", { cx: dblLightX, cy: dblLightY, r: dicLook.sun === undefined ? 216 : 360, fill: "url(#halo)" }));
  if (dicLook.sun !== undefined) elmSky.append(dot(dblLightX, dblLightY, 21, 21, dicLook.glow));
  else if (dicLook.stars) elmSky.append(draw("path", { d: `M${dblLightX - 4} ${dblLightY - 18}a18 18 0 1 1 -14 26a16 16 0 0 0 14 -26Z`, fill: "#EEF2FF" }));
  if (dicLook.clouds) {
    const lstClouds = strMood === "storm" ? [[520, 58, 46], [700, 31, 62], [920, 65, 74], [360, 24, 40]] : [[550, 48, 34], [945, 48, 44]];
    for (const [dblX, dblY, dblSize] of lstClouds) {
      const strCloud = `M${dblX - dblSize} ${dblY + dblSize * 0.42}a${dblSize * 0.2} ${dblSize * 0.2} 0 0 1 ${dblSize * 0.22} ${-dblSize * 0.38}a${dblSize * 0.34} ${dblSize * 0.34} 0 0 1 ${dblSize * 0.42} ${-dblSize * 0.22}a${dblSize * 0.46} ${dblSize * 0.46} 0 0 1 ${dblSize * 0.86} ${dblSize * 0.04}a${dblSize * 0.28} ${dblSize * 0.28} 0 0 1 ${dblSize * 0.5} ${dblSize * 0.56}Z`;
      elmSky.append(draw("path", { d: strCloud, fill: dicLook.clouds, "fill-opacity": 0.4 }));
    }
  }
  elmSky.append(
    ridge(GROUND - RISE * 0.9, RISE * 1.1, 1, tint(0)),
    ...landmark(strWhich, 800, GROUND - (strWhich === "hills" ? RISE * 0.95 : RISE * 0.6), tint(0.3), dicLook.lit),
    ridge(GROUND - RISE * 0.25, RISE * 0.95, 3.4, tint(0.5)),
    ridge(GROUND + RISE * 0.35, RISE * 0.8, 5.1, tint(1)),
  );
  // The base on the near hill: its windows are lit while the server runs, with a lantern for each player.
  const strWall = blend(tint(1), "#000000", 0.22);
  const elmBase = draw("g", { class: "base" });
  const top = (dblX) => height(dblX, GROUND + RISE * 0.35, RISE * 0.8, 5.1);
  for (const [intOffset, intSize] of [[0, 26], [38, 19], [68, 23]]) {
    const [dblX, dblWall] = [830 + intOffset, intSize * 0.72];
    const dblY = top(dblX + intSize / 2) + 3;
    elmBase.append(draw("path", { d: `M${dblX} ${dblY}v${-dblWall}l${intSize / 2} ${-dblWall * 0.75}l${intSize / 2} ${dblWall * 0.75}v${dblWall}Z`, fill: strWall }));
    for (const dblPane of [0.24, 0.58]) elmBase.append(draw("rect", { x: dblX + intSize * dblPane, y: dblY - dblWall * 0.72, width: 4.6, height: 4.6, rx: 0.8, fill: dicLook.lit ? "#FFD27A" : "#FFFFFF", "fill-opacity": dicLook.lit ? 1 : 0.1 }));
  }
  for (let intLamp = 0; dicLook.lit && intLamp < Math.min(intPlayers, 32); intLamp += 1) {
    const dblX = 814 - intLamp * 15;
    const dblY = top(dblX) - 9;
    elmBase.append(draw("path", { d: `M${dblX} ${dblY}v12`, stroke: strWall, "stroke-width": 1.4 }), draw("circle", { cx: dblX, cy: dblY, r: 11, fill: "url(#lamp)" }), dot(dblX, dblY, 2.3, 2.3, "#FFE9B8"));
  }
  elmSky.append(elmBase, draw("rect", { width: WIDE, height: HIGH, fill: "url(#words)" }));
  return elmSky;
}
