/* What the landscapes are made of: hills, mountains, clouds, the great tree and the camp of the players.
 *
 * Every shape is drawn from its size and place alone, so it is sharp on any screen and needs no picture file. `objDraw` is
 * always the canvas to draw on. Everything is measured in dots of the page.
 */

import { WHITE, lighter, paint, parts } from "/site/sky/moods.js";

const TURN = Math.PI * 2;
const LAMP = [255, 205, 110];

/** A filled circle or ellipse. */
export function dot(objDraw, dblX, dblY, dblWide, dblHigh = dblWide) {
  objDraw.beginPath();
  objDraw.ellipse(dblX, dblY, Math.abs(dblWide), Math.abs(dblHigh), 0, 0, TURN);
  objDraw.fill();
}

/** A light that gets weaker towards its edge. Each step is [place, strength]. */
export function fade(objDraw, dblX, dblY, dblReach, lstColor, lstSteps) {
  const objFade = objDraw.createRadialGradient(dblX, dblY, 0, dblX, dblY, dblReach);
  for (const [dblPlace, dblStrong] of lstSteps) objFade.addColorStop(dblPlace, paint(lstColor, dblStrong));
  return objFade;
}

/** A closed shape through points. */
function outline(objDraw, lstPoints) {
  objDraw.beginPath();
  for (const [dblX, dblY] of lstPoints) objDraw.lineTo(dblX, dblY);
  objDraw.closePath();
  objDraw.fill();
}

/** The height of a hill at one point. It is counted from the right, so hills keep their shape while the window changes. */
export function height(dblX, dblWide, dblBase, dblRise, dblSeed) {
  const dblBack = (dblWide + 18 - dblX) / 100;
  const dblWave = Math.sin(dblBack * 0.62 + dblSeed) * 0.55 + Math.sin(dblBack * 1.31 + dblSeed * 2.3) * 0.3 + Math.sin(dblBack * 2.9 + dblSeed) * 0.1;
  return dblBase - dblRise * (0.5 + 0.5 * dblWave);
}

/** The upper edge of a row of hills or of a wave, from one place to another. */
export function ridge(objDraw, dblFrom, dblTo, fncHeight) {
  objDraw.beginPath();
  for (let dblX = dblFrom; dblX <= dblTo + 6; dblX += 6) objDraw.lineTo(dblX, fncHeight(dblX));
}

/** The great tree on the horizon. */
export function tree(objDraw, dblX, dblY, dblTall, lstColor) {
  const [across, down] = [(dblAt) => dblX + dblAt * dblTall, (dblAt) => dblY + dblAt * dblTall];
  objDraw.fillStyle = paint(lstColor);
  objDraw.beginPath();
  objDraw.moveTo(across(-0.13), down(0.1));
  objDraw.bezierCurveTo(across(-0.03), down(-0.05), across(-0.03), down(-0.42), across(-0.12), down(-0.62));
  objDraw.lineTo(across(0.12), down(-0.62));
  objDraw.bezierCurveTo(across(0.03), down(-0.4), across(0.03), down(-0.1), across(0.15), down(0.1));
  objDraw.fill();
  const lstCrown = [[-0.36, -0.57, 0.34, 0.15], [0.37, -0.6, 0.36, 0.16], [-0.2, -0.7, 0.4, 0.2], [0.2, -0.74, 0.4, 0.2], [0, -0.82, 0.38, 0.2], [0, -0.64, 0.56, 0.18]];
  for (const [dblAt, dblUp, dblWide, dblHigh] of lstCrown) dot(objDraw, across(dblAt), down(dblUp), (dblWide * dblTall) / 1.7, (dblHigh * dblTall) / 1.5);
}

/** One soft cloud. All of it is one shape, so it is nowhere stronger where its parts meet. */
export function cloud(objDraw, dblX, dblY, dblSize, lstColor, dblStrong) {
  objDraw.save();
  objDraw.beginPath();
  objDraw.rect(dblX - dblSize * 1.2, dblY - dblSize, dblSize * 2.4, dblSize * 1.42);
  objDraw.clip();
  objDraw.fillStyle = paint(lstColor, dblStrong);
  objDraw.beginPath();
  objDraw.roundRect(dblX - dblSize, dblY, dblSize * 2, dblSize * 0.42, dblSize * 0.21);
  for (const [dblAt, dblRound] of [[-0.42, 0.34], [0.08, 0.46], [0.52, 0.28]]) {
    objDraw.moveTo(dblX + (dblAt + dblRound) * dblSize, dblY + dblSize * 0.12);
    objDraw.arc(dblX + dblAt * dblSize, dblY + dblSize * 0.12, dblRound * dblSize, 0, TURN);
  }
  objDraw.fill();
  objDraw.restore();
}

/** Sharp mountains with white tops. */
export function peaks(objDraw, dblWide, dblGround, dblHigh, lstColor, lstSnow) {
  const dblMiddle = dblWide - Math.max(170, dblWide * 0.2);
  for (const [dblAt, dblTall, dblBroad] of [[-0.95, 0.4, 0.62], [0.85, 0.46, 0.66], [0, 0.68, 0.72]]) {
    const [dblX, dblTop] = [dblMiddle + dblAt * dblHigh * 0.8, dblGround - dblTall * dblHigh];
    objDraw.fillStyle = paint(lighter(lstColor, 1 + dblTall / 10));
    outline(objDraw, [[dblX, dblTop], [dblX + dblBroad * dblHigh, dblGround], [dblX - dblBroad * dblHigh, dblGround]]);
    objDraw.fillStyle = paint(lstSnow);
    const lstCap = [[0, 0], [0.3, 0.3], [0.16, 0.24], [0.06, 0.34], [-0.05, 0.23], [-0.16, 0.33], [-0.3, 0.3]];
    outline(objDraw, lstCap.map(([dblShare, dblDown]) => [dblX + dblShare * dblBroad * dblHigh, dblTop + dblDown * dblTall * dblHigh]));
  }
}

/** Flat-topped rocks, as in the desert. */
export function mesas(objDraw, dblWide, dblGround, dblHigh, lstColor) {
  const dblMiddle = dblWide - Math.max(150, dblWide * 0.2);
  const lstRock = [[-0.62, 1], [0.62, 1], [0.66, 0.8], [0.78, 0.76], [0.84, 0.42], [1.1, 0.34], [1.45, 0], [-1.45, 0], [-1.08, 0.36], [-0.82, 0.44], [-0.76, 0.78], [-0.65, 0.82]];
  for (const [dblAt, dblTall, dblBroad, dblLighter] of [[-1, 0.34, 0.3, 1.12], [0.95, 0.42, 0.34, 1.12], [0, 0.56, 0.42, 1]]) {
    objDraw.fillStyle = paint(lighter(lstColor, dblLighter));
    outline(objDraw, lstRock.map(([dblX, dblY]) => [dblMiddle + (dblAt + dblX * dblBroad) * dblHigh, dblGround - dblTall * dblY * dblHigh]));
  }
}

/** A smoking mountain. It glows while the server runs. */
export function volcano(objDraw, dblWide, dblGround, dblHigh, lstColor, blnLit) {
  const [dblX, dblTop] = [dblWide - Math.max(170, dblWide * 0.2), dblGround - dblHigh * 0.6];
  const [across, down] = [(dblAt) => dblX + dblAt * dblHigh, (dblAt) => dblTop + dblAt * dblHigh];
  for (let intPuff = 0; intPuff < 5; intPuff += 1) {
    const dblReach = dblHigh * (0.07 + 0.035 * intPuff);
    objDraw.fillStyle = paint([210, 200, 205], (58 - intPuff * 9) / 255);
    dot(objDraw, across(intPuff * 0.13), down(-0.04 - 0.055 * intPuff), dblReach * 1.5, dblReach);
  }
  if (blnLit) {
    objDraw.fillStyle = fade(objDraw, dblX, dblTop, dblHigh * 0.42, [255, 110, 48], [[0, 0.78], [1, 0]]);
    dot(objDraw, dblX, dblTop, dblHigh * 0.42);
  }
  objDraw.fillStyle = paint(lstColor);
  objDraw.beginPath();
  objDraw.moveTo(across(-0.13), dblTop);
  objDraw.lineTo(across(-0.05), down(0.035));
  objDraw.lineTo(across(0.06), down(0.03));
  objDraw.lineTo(across(0.13), dblTop);
  objDraw.bezierCurveTo(across(0.3), down(0.32), across(0.5), down(0.48), across(0.95), dblGround);
  objDraw.lineTo(across(-0.95), dblGround);
  objDraw.bezierCurveTo(across(-0.5), down(0.48), across(-0.3), down(0.32), across(-0.13), dblTop);
  objDraw.fill();
  if (!blnLit) return;
  objDraw.strokeStyle = "#FF9A4A";
  objDraw.lineWidth = Math.max(1.5, dblHigh * 0.013);
  objDraw.lineCap = "round";
  for (const [dblAt, dblBend, dblDown] of [[-0.03, -0.05, 0.3], [0.03, 0.09, 0.22]]) {
    objDraw.beginPath();
    objDraw.moveTo(across(dblAt), down(0.035));
    objDraw.bezierCurveTo(across(dblAt - dblBend * 0.4), down(dblDown * 0.4), across(dblAt + dblBend * 1.4), down(dblDown * 0.7), across(dblAt + dblBend), down(dblDown));
    objDraw.stroke();
  }
}

/** A small light with its glow, for one player. */
export function lamp(objDraw, dblX, dblY) {
  objDraw.fillStyle = fade(objDraw, dblX, dblY, 11, LAMP, [[0, 0.75], [1, 0]]);
  dot(objDraw, dblX, dblY, 11);
  objDraw.fillStyle = "#FFE9B8";
  dot(objDraw, dblX, dblY, 2.4);
}

/** The base on the near hill: its windows are lit while the server runs, with a lantern for each player. */
export function camp(objDraw, dblWide, fncTop, lstGround, blnLit, intPlayers) {
  const [dblStart, lstWall] = [dblWide - 170, lighter(lstGround, 0.78)];
  for (const [intOffset, intSize] of [[0, 26], [38, 19], [68, 23]]) {
    const [dblX, dblWall] = [dblStart + intOffset, intSize * 0.72];
    const dblY = fncTop(dblX + intSize / 2) + 3;
    objDraw.fillStyle = paint(lstWall);
    outline(objDraw, [[dblX, dblY], [dblX, dblY - dblWall], [dblX + intSize / 2, dblY - dblWall * 1.75], [dblX + intSize, dblY - dblWall], [dblX + intSize, dblY]]);
    objDraw.fillStyle = blnLit ? "#FFD27A" : paint(WHITE, 0.1);
    for (const dblPane of [0.24, 0.58]) objDraw.fillRect(dblX + intSize * dblPane, dblY - dblWall * 0.72, 4.6, 4.6);
  }
  if (!blnLit) return;
  for (let intLamp = 0; intLamp < Math.min(intPlayers, 32); intLamp += 1) {
    const dblX = dblStart - 16 - intLamp * 15;
    const dblY = fncTop(dblX) - 9;
    objDraw.fillStyle = paint(lstWall);
    objDraw.fillRect(dblX - 0.7, dblY, 1.4, 12);
    lamp(objDraw, dblX, dblY);
  }
}

/** A round world with a ring, lit from the left. */
export function planet(objDraw, dblX, dblY, dblSize, blnLit) {
  /** Half of the ring, which lies aslant. */
  const ring = (blnFront) => {
    objDraw.save();
    objDraw.translate(dblX, dblY);
    objDraw.rotate(-Math.PI / 10);
    objDraw.strokeStyle = paint([230, 215, 255], blnLit ? 0.59 : 0.32);
    objDraw.lineWidth = dblSize * 0.1;
    objDraw.beginPath();
    objDraw.ellipse(0, 0, dblSize * 1.7, dblSize * 0.42, 0, blnFront ? 0 : Math.PI, blnFront ? Math.PI : TURN);
    objDraw.stroke();
    objDraw.restore();
  };
  ring(false);
  const objBall = objDraw.createRadialGradient(dblX - dblSize * 0.5, dblY - dblSize * 0.5, 0, dblX - dblSize * 0.5, dblY - dblSize * 0.5, dblSize * 1.9);
  for (const [dblPlace, strColor] of [[0, "#FFD9A8"], [0.35, "#E8836B"], [0.7, "#6A2F6B"], [1, "#1A1030"]]) objBall.addColorStop(dblPlace, paint(lighter(parts(strColor), blnLit ? 1 : 0.53)));
  objDraw.fillStyle = objBall;
  dot(objDraw, dblX, dblY, dblSize);
  ring(true);
}

/** The moon, a few days old. */
export function moon(objDraw, dblX, dblY) {
  objDraw.fillStyle = "#EEF2FF";
  objDraw.beginPath();
  objDraw.arc(dblX, dblY, 18, -1.78, 2.5);
  objDraw.arc(dblX - 8.8, dblY - 4.2, 16.4, 1.98, -1.25, true);
  objDraw.fill();
}

/** Many small stars, always at the same places. */
export function stars(objDraw, dblWide, dblHigh, intCount, dblStrong, dblSeed = 0) {
  for (let intStar = 0; intStar < intCount; intStar += 1) {
    const dblBright = 0.35 + 0.65 * ((intStar * 0.5698402909) % 1);
    objDraw.fillStyle = paint(WHITE, 0.82 * dblStrong * dblBright);
    dot(objDraw, ((intStar * 0.6180339887 + dblSeed) % 1) * dblWide, ((intStar * 0.7548776662) % 1) ** 1.3 * dblHigh, 0.5 + 0.7 * dblBright);
  }
}

