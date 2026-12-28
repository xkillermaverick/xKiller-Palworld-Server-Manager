/* What flies through a landscape: snow, rain, sparks, dust, fireflies, and stars that twinkle or fall.
 *
 * Where each one is follows from the time alone, in seconds. So nothing has to be remembered, and it goes on where it was
 * after a rest. Each of them draws on a canvas as large as its place.
 */

import { WHITE, paint } from "/site/sky/moods.js";
import { dot, fade } from "/site/sky/shapes.js";

const { PI, max, min, round, sin } = Math;

/** A number from 0 to 1 that looks like chance but is always the same for the same one. */
const share = (intOne, dblStep) => (intOne * dblStep) % 1;

/** Does something for as many as fit into this width. */
function many(dblWide, dblEach, intMost, fncOne) {
  const intCount = round(min(intMost, dblWide / dblEach));
  for (let intOne = 0; intOne < intCount; intOne += 1) fncOne(intOne);
}

/** Flakes that fall slowly and sway. */
export function snow(objDraw, dblWide, dblHigh, dblTime) {
  many(dblWide, 14, 90, (intOne) => {
    const dblSize = 0.8 + 1.5 * share(intOne, 0.618);
    const dblDown = (share(intOne, 0.7548) + dblTime * (0.03 + 0.03 * share(intOne, 0.569))) % 1;
    objDraw.fillStyle = paint(WHITE, (90 + 60 * dblSize) / 255);
    dot(objDraw, share(intOne, 0.3819) * dblWide + sin(dblTime * 0.7 + intOne) * 12, dblDown * dblHigh, dblSize);
  });
}

/** Thin slanted lines. */
export function rain(objDraw, dblWide, dblHigh, dblTime) {
  objDraw.strokeStyle = paint([200, 214, 230], 0.27);
  objDraw.lineWidth = 1;
  objDraw.beginPath();
  many(dblWide, 11, 110, (intOne) => {
    const dblDown = (share(intOne, 0.7548) + dblTime * (1.1 + 0.5 * share(intOne, 0.569))) % 1;
    const dblX = share(intOne, 0.618) * (dblWide + 60) - dblDown * 30;
    objDraw.moveTo(dblX, dblDown * dblHigh);
    objDraw.lineTo(dblX - 2.4, dblDown * dblHigh + 13);
  });
  objDraw.stroke();
}

/** Glowing specks that rise and go out. */
export function sparks(objDraw, dblWide, dblHigh, dblTime) {
  many(dblWide, 22, 46, (intOne) => {
    const dblUp = (share(intOne, 0.7548) + dblTime * (0.05 + 0.06 * share(intOne, 0.569))) % 1;
    objDraw.fillStyle = paint([255, 150, 70], 0.86 * (1 - dblUp) ** 1.4);
    dot(objDraw, share(intOne, 0.618) * dblWide + sin(dblTime * 0.9 + intOne * 2) * 16, (1 - dblUp) * dblHigh, 0.8 + share(intOne, 0.445));
  });
}

/** Sand that the wind carries along near the ground. */
export function dust(objDraw, dblWide, dblHigh, dblTime) {
  many(dblWide, 16, 70, (intOne) => {
    const dblAcross = (share(intOne, 0.618) + dblTime * (0.02 + 0.05 * share(intOne, 0.569))) % 1;
    const dblDown = 0.45 + 0.55 * share(intOne, 0.7548) + 0.02 * sin(dblTime * 1.2 + intOne);
    objDraw.fillStyle = paint([255, 226, 180], 0.51 * sin(PI * dblAcross));
    dot(objDraw, dblAcross * dblWide, dblDown * dblHigh, 0.7 + 0.8 * share(intOne, 0.445));
  });
}

/** Small lights that wander over the grass and blink. */
export function fireflies(objDraw, dblWide, dblHigh, dblTime) {
  many(dblWide, 48, 26, (intOne) => {
    const dblGlow = max(0, sin(dblTime * 0.9 + intOne * 2.4));
    if (!dblGlow) return;
    const dblX = share(intOne, 0.618) * dblWide + 26 * sin(dblTime * 0.31 + intOne * 1.7);
    const dblY = (0.58 + 0.36 * share(intOne, 0.7548) + 0.03 * sin(dblTime * 0.53 + intOne)) * dblHigh;
    objDraw.fillStyle = fade(objDraw, dblX, dblY, 7, [226, 255, 150], [[0, 0.47 * dblGlow], [1, 0]]);
    dot(objDraw, dblX, dblY, 7);
    objDraw.fillStyle = paint([240, 255, 200], 0.9 * dblGlow);
    dot(objDraw, dblX, dblY, 1.3);
  });
}

/** A few bright stars that change, on top of the many that do not. */
export function twinkle(objDraw, dblWide, dblHigh, dblTime) {
  for (let intOne = 0; intOne < 22; intOne += 1) {
    const dblGlow = 0.5 + 0.5 * sin(dblTime * (0.7 + share(intOne, 0.569)) + intOne * 2.1);
    objDraw.fillStyle = paint(WHITE, 0.16 + 0.74 * dblGlow);
    dot(objDraw, share(intOne, 0.7236) * dblWide, share(intOne, 0.4142) ** 1.4 * dblHigh, 1 + 0.5 * dblGlow);
  }
  // One of them falls every eleven seconds, each time somewhere else.
  const [intTurn, dblWay] = [Math.floor(dblTime / 11), (dblTime % 11) / 0.9];
  if (dblWay >= 1) return;
  const dblX = (0.25 + 0.65 * share(intTurn, 0.618)) * dblWide - 150 * dblWay;
  const dblY = (0.08 + 0.5 * share(intTurn, 0.7548)) * dblHigh + 62 * dblWay;
  const objTrail = objDraw.createLinearGradient(dblX, dblY, dblX + 46, dblY - 19);
  objTrail.addColorStop(0, paint(WHITE, 0.9 * sin(PI * dblWay)));
  objTrail.addColorStop(1, paint(WHITE, 0));
  objDraw.strokeStyle = objTrail;
  objDraw.lineWidth = 1.6;
  objDraw.lineCap = "round";
  objDraw.beginPath();
  objDraw.moveTo(dblX, dblY);
  objDraw.lineTo(dblX + 46, dblY - 19);
  objDraw.stroke();
}

/** The light of the sun or the moon, broken by small waves. */
export function glints(objDraw, dblWide, dblHigh, dblTime) {
  for (let intOne = 0; intOne < 44; intOne += 1) {
    const dblDown = share(intOne, 0.7548) ** 1.3;
    const dblX = dblWide / 2 + (share(intOne, 0.618) - 0.5) * dblWide * (0.12 + 0.5 * dblDown) + 3 * sin(dblTime + intOne);
    const dblGlow = max(0, sin(dblTime * 1.5 + intOne * 2.7)) * (1 - 0.6 * dblDown);
    const dblLong = 3 + 9 * dblDown;
    objDraw.fillStyle = paint([255, 246, 220], 0.75 * dblGlow);
    objDraw.fillRect(dblX - dblLong / 2, dblDown * dblHigh, dblLong, 1.6);
  }
}
