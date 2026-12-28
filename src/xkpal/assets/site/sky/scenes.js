/* Puts each landscape together: its sky, what stands in it, and what moves through it. They are the same as in the app.
 *
 * A new landscape is a function here and a name in `core/skin.py`. `objWith` holds the sheets to draw on, the mood, the
 * number of players and the accent color.
 */

import { WHITE, blend, paint, parts } from "/site/sky/moods.js";
import * as shapes from "/site/sky/shapes.js";
import { SPARE } from "/site/sky/sheets.js";
import { wheel } from "/site/sky/tones.js";

const { max, min, sin } = Math;
// The color of the ground in each landscape, and how much of it the hills take on.
const SOIL = {
  hills: ["#2F9F5B", 0.4],
  snow: ["#DCEBFA", 0.46],
  desert: ["#D8894A", 0.56],
  volcano: ["#7A2B22", 0.36],
  aurora: ["#BCD3EE", 0.2],
  sea: ["#1F7F8C", 0.22],
};

/** The color of a hill, paler when it is further away. */
function tint({ mood: dicMood, land: strLand }, dblNear) {
  const [strSoil, dblShare] = SOIL[strLand];
  const lstSoil = blend(blend(dicMood.far, dicMood.near, dblNear), parts(strSoil), dblShare * (dicMood.lit ? 1 : 0.35));
  return dicMood.mist ? blend(lstSoil, WHITE, dicMood.mist) : lstSoil;
}

/** The sky with its stars and its light, down to `dblFloor`. Gives the place of the light. */
function sky({ sheets: objSheets, mood: dicMood }, dblFloor) {
  const { wide: dblWide, high: dblHigh } = objSheets;
  const [dblX, dblY] = dicMood.sun ? [dblWide - max(min(250, dblWide * 0.6), dblWide * 0.38), dblFloor - dicMood.sun * dblFloor * 0.95] : [dblWide - max(90, dblWide * 0.1), dblHigh * 0.3];
  objSheets.still((objDraw) => {
    const objAir = objDraw.createLinearGradient(0, 0, 0, dblFloor);
    dicMood.sky.forEach((lstOne, intAt) => objAir.addColorStop(intAt / 2, paint(lstOne)));
    objDraw.fillStyle = objAir;
    objDraw.fillRect(0, 0, dblWide, dblHigh);
    if (dicMood.stars) shapes.stars(objDraw, dblWide, dblFloor * 0.8, Math.round(min(320, 110 * max(1, dblHigh / 300))), dicMood.stars);
    if (dicMood.glow) {
      objDraw.fillStyle = shapes.fade(objDraw, dblX, dblY, min(dblHigh, 520) * (dicMood.sun ? 1.5 : 0.9), dicMood.glow, [[0, 0.59], [0.25, 0.27], [1, 0]]);
      objDraw.fillRect(0, 0, dblWide, dblHigh);
    }
    objDraw.fillStyle = paint(dicMood.glow || WHITE);
    if (dicMood.sun) shapes.dot(objDraw, dblX, dblY, 21);
    else if (dicMood.moon) shapes.moon(objDraw, dblX, dblY);
  });
  if (dicMood.stars > 0.3) objSheets.flying("twinkle", [0, 0, dblWide, dblFloor * 0.6]);
  return dblX;
}

/** Clouds, each with a speed of its own. */
function clouds({ sheets: objSheets, mood: dicMood }) {
  if (!dicMood.clouds) return;
  // Across and down as shares of the picture, size, and speed in dots per second.
  const lstAll = dicMood.heavy ? [[0.52, 0.24, 46, 5], [0.7, 0.13, 62, 7], [0.92, 0.27, 74, 9], [0.36, 0.1, 40, 4]] : [[0.55, 0.2, 34, 2.6], [0.95, 0.2, 44, 3.8], [0.2, 0.12, 26, 1.8]];
  // On a low banner the words stand on the left, so no cloud starts there.
  const blnBanner = objSheets.high < 420;
  for (const [dblAcross, dblDown, dblSize, dblDrift] of lstAll) {
    if (blnBanner && dblAcross < 0.5) continue;
    const dblReach = dblSize * min(1.7, max(1, objSheets.high / 320));
    const [dblX, dblY] = [dblAcross * objSheets.wide, dblDown * objSheets.high];
    objSheets.moving([dblX - dblReach * 1.1, dblY - dblReach * 0.5, dblReach * 2.2, dblReach], (objDraw) => shapes.cloud(objDraw, dblX, dblY, dblReach, dicMood.clouds, dicMood.heavy ? 0.35 : 0.41), { drift: dblDrift });
  }
}

/** Three lines of hills, what stands behind them, and the camp in front. */
function land(objWith) {
  const { sheets: objSheets, mood: dicMood, land: strLand, players: intPlayers } = objWith;
  const { wide: dblWide, high: dblHigh } = objSheets;
  const dblRise = dblHigh <= 320 ? min(dblHigh * 0.2, 46) : dblHigh * 0.12;
  const dblGround = dblHigh - 26;
  // In a whole window a mountain and the tree do not grow without end.
  const dblTall = min(dblHigh, 460);
  sky(objWith, dblHigh);
  if (strLand === "aurora") curtains(objSheets);
  clouds(objWith);
  const top = (dblBase, dblMore, dblSeed) => (dblX) => shapes.height(dblX, dblWide, dblBase, dblMore, dblSeed);
  const fncFront = top(dblGround + dblRise * 0.35, dblRise * 0.8, 5.1);
  const hill = (objDraw, fncTop, dblNear) => {
    shapes.ridge(objDraw, 0, dblWide, fncTop);
    objDraw.lineTo(dblWide + 6, dblHigh);
    objDraw.lineTo(0, dblHigh);
    objDraw.fillStyle = paint(tint(objWith, dblNear));
    objDraw.fill();
  };
  objSheets.still((objDraw) => {
    hill(objDraw, top(dblGround - dblRise * 0.9, dblRise * 1.1, 1), 0);
    const dblBase = dblGround - dblRise * 0.6;
    if (strLand === "snow" || strLand === "aurora") shapes.peaks(objDraw, dblWide, dblBase, dblTall, tint(objWith, 0.3), blend(tint(objWith, 0.1), WHITE, dicMood.lit ? 0.62 : 0.25));
    else if (strLand === "desert") shapes.mesas(objDraw, dblWide, dblBase, dblTall, tint(objWith, 0.32));
    else if (strLand === "volcano") shapes.volcano(objDraw, dblWide, dblBase, dblTall, tint(objWith, 0.4), dicMood.lit);
    else shapes.tree(objDraw, dblWide - max(150, dblWide * 0.2), dblBase - dblRise * 0.6, dblTall * 0.66, tint(objWith, 0.28));
    hill(objDraw, top(dblGround - dblRise * 0.25, dblRise * 0.95, 3.4), 0.5);
    hill(objDraw, fncFront, 1);
    shapes.camp(objDraw, dblWide, fncFront, tint(objWith, 1), dicMood.lit, intPlayers);
  });
  weather(objWith);
}

/** What the air is full of in this landscape. */
function weather({ sheets: objSheets, mood: dicMood, land: strLand }) {
  const [dblWide, dblHigh] = [objSheets.wide, objSheets.high];
  const lstAll = [0, 0, dblWide, dblHigh];
  if (dicMood.heavy) objSheets.flying(["snow", "aurora"].includes(strLand) ? "snow" : "rain", lstAll);
  else if (strLand === "snow") objSheets.flying("snow", lstAll);
  else if (strLand === "desert") objSheets.flying("dust", lstAll);
  else if (strLand === "volcano" && dicMood.lit) objSheets.flying("sparks", [dblWide * 0.45, 0, dblWide * 0.55, dblHigh]);
  else if (strLand === "hills" && (dicMood.stars || dicMood.name === "evening")) objSheets.flying("fireflies", lstAll);
}

/** Northern lights: three curtains of light that sway and fade against each other. */
function curtains(objSheets) {
  const { wide: dblWide, high: dblHigh } = objSheets;
  // The colors at the foot and at the top, how far down they hang, and where they start.
  const lstAll = [["#4DFFB0", "#7A5CFF", 0.5, 0.4], ["#39E6C8", "#4E7BFF", 0.62, 2.2], ["#8CFF9E", "#D35CFF", 0.4, 4.1]];
  lstAll.forEach(([strFoot, strTop, dblFoot, dblSeed], intAt) => {
    const [lstFoot, lstTop] = [parts(strFoot), parts(strTop)];
    const strips = (objDraw) => {
      for (let dblX = -SPARE; dblX < dblWide + SPARE; dblX += 5) {
        const dblAt = dblX / 120 + dblSeed;
        const dblLow = dblHigh * (dblFoot + 0.1 * sin(dblAt * 0.9) + 0.035 * sin(dblAt * 2.7));
        const dblLong = dblHigh * (0.34 + 0.08 * sin(dblAt * 1.7));
        const dblStrong = 0.35 + 0.65 * (0.5 + 0.5 * sin(dblAt * 1.15 + dblSeed)) * (0.7 + 0.3 * sin(dblAt * 7));
        const objStrip = objDraw.createLinearGradient(0, dblLow, 0, dblLow - dblLong);
        for (const [dblPlace, lstColor, dblHere] of [[0, lstFoot, 0], [0.1, lstFoot, 0.59], [0.5, lstTop, 0.27], [1, lstTop, 0]]) objStrip.addColorStop(dblPlace, paint(lstColor, dblHere * dblStrong));
        objDraw.fillStyle = objStrip;
        objDraw.fillRect(dblX, dblLow - dblLong, 5, dblLong);
      }
    };
    objSheets.moving([-SPARE, 0, dblWide + 2 * SPARE, dblHigh * 0.8], strips, { sway: 10 + 3 * intAt, period: 17 + 6 * intAt, pulse: 0.55, start: intAt * 2.1, less: 3 });
  });
}

/** The sea with an island. Lights float on it, one for each player. */
function sea(objWith) {
  const { sheets: objSheets, mood: dicMood, players: intPlayers } = objWith;
  const { wide: dblWide, high: dblHigh } = objSheets;
  const dblLine = dblHigh * 0.6;
  const dblDeep = dblHigh - dblLine;
  const dblLight = sky(objWith, dblLine);
  clouds(objWith);
  const dblTall = min(dblHigh, 460) * 0.5;
  const dblIsland = dblWide - max(130, dblWide * 0.15);
  objSheets.still((objDraw) => {
    const objWater = objDraw.createLinearGradient(0, dblLine, 0, dblHigh);
    objWater.addColorStop(0, paint(blend(tint(objWith, 0), dicMood.sky[2], 0.35)));
    objWater.addColorStop(1, paint(tint(objWith, 1)));
    objDraw.fillStyle = objWater;
    objDraw.fillRect(0, dblLine, dblWide, dblDeep);
    if (dicMood.glow) {
      objDraw.fillStyle = shapes.fade(objDraw, dblLight, dblLine, dblDeep * 1.6, dicMood.glow, [[0, 0.51], [1, 0]]);
      objDraw.fillRect(0, dblLine, dblWide, dblDeep);
    }
    shapes.tree(objDraw, dblIsland, dblLine - dblTall * 0.1, dblTall, tint(objWith, 0.4));
    // A flat hill for the tree to stand on. It ends where the water begins.
    objDraw.fillStyle = paint(tint(objWith, 0.62));
    objDraw.beginPath();
    objDraw.moveTo(dblIsland - dblTall * 0.95, dblLine + 1);
    objDraw.bezierCurveTo(dblIsland - dblTall * 0.4, dblLine - dblTall * 0.24, dblIsland + dblTall * 0.4, dblLine - dblTall * 0.24, dblIsland + dblTall * 1.1, dblLine + 1);
    objDraw.fill();
  });
  if (dicMood.glow) objSheets.flying("glints", [dblLight - 200, dblLine + 3, 400, dblDeep - 6]);
  [0.3, 0.58, 0.86].forEach((dblDown, intAt) => {
    const [dblBase, dblWave] = [dblLine + dblDeep * dblDown, 3 + 5 * dblDown];
    const swell = (objDraw) => {
      shapes.ridge(objDraw, -SPARE, dblWide + SPARE, (dblX) => shapes.height(dblX, dblWide, dblBase, dblWave, 1.7 * intAt + 2));
      objDraw.strokeStyle = paint(WHITE, 0.13);
      objDraw.stroke();
      objDraw.lineTo(dblWide + SPARE + 6, dblHigh + 8);
      objDraw.lineTo(-SPARE, dblHigh + 8);
      objDraw.fillStyle = paint(tint(objWith, 0.45 + 0.55 * dblDown), 0.59);
      objDraw.fill();
    };
    objSheets.moving([-SPARE, dblBase - dblWave - 2, dblWide + 2 * SPARE, dblHigh - dblBase + dblWave + 8], swell, { sway: 9 + 5 * intAt, rise: 1.4, period: 8 + 1.7 * intAt, start: intAt * 1.9 });
  });
  for (let intLamp = 0; dicMood.lit && intLamp < min(intPlayers, 32); intLamp += 1) {
    const [dblX, dblY] = [dblWide - 60 - intLamp * 21, dblLine + dblDeep * 0.5 + ((intLamp * 13) % 22)];
    objSheets.moving([dblX - 12, dblY - 12, 24, 24], (objDraw) => shapes.lamp(objDraw, dblX, dblY), { sway: 3, rise: 2, period: 5 + (intLamp % 4), start: intLamp * 0.9 });
  }
  weather(objWith);
}

/** A planet between stars. */
function space({ sheets: objSheets, mood: dicMood }) {
  const { wide: dblWide, high: dblHigh } = objSheets;
  const dblStrong = dicMood.lit ? 1 : 0.55;
  objSheets.still((objDraw) => {
    const objDark = objDraw.createLinearGradient(0, 0, dblWide, dblHigh);
    for (const [dblPlace, strColor] of [[0, "#05060F"], [0.6, "#0D1030"], [1, "#1B1238"]]) objDark.addColorStop(dblPlace, strColor);
    objDraw.fillStyle = objDark;
    objDraw.fillRect(0, 0, dblWide, dblHigh);
    // Clouds of gas.
    for (const [dblX, dblY, dblReach, strColor] of [[0.55, 0.3, 0.7, "#5B3FD0"], [0.82, 0.75, 0.8, "#B23A8E"], [0.68, 0.1, 0.5, "#1F7FD6"]]) {
      objDraw.fillStyle = shapes.fade(objDraw, dblX * dblWide, dblY * dblHigh, dblReach * max(dblHigh, dblWide * 0.4), parts(strColor), [[0, 0.43 * dblStrong], [1, 0]]);
      objDraw.fillRect(0, 0, dblWide, dblHigh);
    }
    shapes.stars(objDraw, dblWide, dblHigh, 236, dicMood.behind ? 0.4 : 0.75);
  });
  objSheets.flying("twinkle", [0, 0, dblWide, dblHigh]);
  const dblSize = min(dblHigh * 0.3, 120, dblWide * 0.24);
  const [dblX, dblY] = [dblWide * 0.82, dblHigh * 0.5];
  objSheets.moving([dblX - dblSize * 1.9, dblY - dblSize * 1.2, dblSize * 3.8, dblSize * 2.4], (objDraw) => shapes.planet(objDraw, dblX, dblY, dblSize, dicMood.lit), { rise: 3, period: 24 });
}

/** Large soft lights in the colors around the accent color. Nothing else, for a quiet screen. */
function glow({ sheets: objSheets, mood: dicMood, accent: lstAccent }) {
  const { wide: dblWide, high: dblHigh } = objSheets;
  const [dblHue, dblFull] = wheel(lstAccent);
  const near = (intTurn, dblLight, dblStrong = 1) => `hsl(${(dblHue + intTurn) % 360}deg ${max(47, dblFull * 100)}% ${dblLight / 2.55}% / ${dblStrong})`;
  objSheets.still((objDraw) => {
    const objBase = objDraw.createLinearGradient(0, 0, dblWide, dblHigh);
    objBase.addColorStop(0, near(10, 24));
    objBase.addColorStop(1, near(40, 40));
    objDraw.fillStyle = objBase;
    objDraw.fillRect(0, 0, dblWide, dblHigh);
  });
  const dblUnit = max(dblHigh, dblWide * 0.36);
  [[0.62, 0.15, 0.95, 0, 120], [0.9, 0.7, 0.9, 38, 130], [0.42, 1, 0.8, 330, 115], [0.12, 0.1, 0.6, 20, 90]].forEach(([dblAcross, dblDown, dblReach, intTurn, dblLight], intAt) => {
    const [dblX, dblY, dblFar] = [dblAcross * dblWide, dblDown * dblHigh, dblReach * dblUnit];
    const light = (objDraw) => {
      const objFade = objDraw.createRadialGradient(dblX, dblY, 0, dblX, dblY, dblFar);
      for (const [dblPlace, dblHere] of [[0, 0.82], [0.45, 0.35], [1, 0]]) objFade.addColorStop(dblPlace, near(intTurn, dblLight, dblHere * (dicMood.lit ? 1 : 0.5)));
      objDraw.fillStyle = objFade;
      objDraw.fillRect(dblX - dblFar, dblY - dblFar, 2 * dblFar, 2 * dblFar);
    };
    objSheets.moving([dblX - dblFar, dblY - dblFar, 2 * dblFar, 2 * dblFar], light, { sway: dblFar * 0.12, rise: dblFar * 0.07, period: 26 + 7 * intAt, pulse: 0.25, start: intAt * 1.7, less: 8 });
  });
}

const OTHERS = { sea, space, glow };

/** The name of a landscape that can be drawn. A picture of the owner's has none, so it is the usual one. */
export const known = (strLand) => (OTHERS[strLand] || SOIL[strLand] ? strLand : "hills");

/** Northern lights are only there in the dark. */
export const fitting = (strLand, strMood) => (strLand === "aurora" && ["day", "morning", "evening"].includes(strMood) ? "night" : strMood);

/** Draws a landscape. */
export function build(objWith) {
  (OTHERS[objWith.land] || land)(objWith);
}
