/* The sky for what the server is doing, as a weather app shows the weather. The same colors as in the app.
 *
 * Running follows the time of day. Stopped is a quiet night, starting is dawn, stopping is dusk, and a server that does
 * not answer is under gray cloud with rain. The words beside it say the same.
 */

/** A color such as #0A4FA8 as its three parts. */
export const parts = (strColor) => [1, 3, 5].map((intAt) => parseInt(strColor.slice(intAt, intAt + 2), 16));

/** Mixes two colors, each given as its parts. */
export const blend = (lstFirst, lstSecond, dblShare) => lstFirst.map((dblPart, intAt) => dblPart * (1 - dblShare) + lstSecond[intAt] * dblShare);

/** The same color lighter or, below 1, darker. */
export const lighter = (lstColor, dblTimes) => lstColor.map((dblPart) => Math.min(255, dblPart * dblTimes));

/** A color for the canvas. */
export const paint = (lstColor, dblStrong = 1) => `rgb(${lstColor.map(Math.round).join(" ")} / ${dblStrong.toFixed(3)})`;

export const WHITE = [255, 255, 255];

// The sky from top to bottom, the far and the near ground, the glow, and what is in the sky. `lit` says that the server runs.
const PLAIN = {
  day: { sky: ["#0A4FA8", "#2378CF", "#7DBBEC"], far: "#2F6FA6", near: "#17496B", glow: "#FFF3C4", sun: 0.74, clouds: "#FFFFFF", lit: true },
  morning: { sky: ["#1D4C94", "#5F7FBE", "#F6C08E"], far: "#6C6A97", near: "#2C3A63", glow: "#FFD9A0", sun: 0.2, clouds: "#FFE7D2", lit: true },
  evening: { sky: ["#2A2A6E", "#9A4778", "#F79A5B"], far: "#6B3B6C", near: "#2B2147", glow: "#FFC27A", sun: 0.14, clouds: "#FFC9A3", lit: true },
  night: { sky: ["#0B1744", "#1E3677", "#4F6BB0"], far: "#24407E", near: "#101E49", glow: "#9DB7FF", stars: 0.8, moon: true, lit: true },
  asleep: { sky: ["#0D0F1C", "#1B1F36", "#33395A"], far: "#222742", near: "#10121F", stars: 1, moon: true },
  dawn: { sky: ["#1F2458", "#6C4482", "#F29A76"], far: "#4E3A6E", near: "#211F42", glow: "#FFB98A", stars: 0.35, sun: 0.02 },
  dusk: { sky: ["#17153C", "#4B2A5E", "#B9566A"], far: "#38264F", near: "#17132C", glow: "#E58A7A", stars: 0.5, sun: -0.12 },
  storm: { sky: ["#22272E", "#3A424C", "#5C6672"], far: "#39424C", near: "#1C2127", clouds: "#8A949F", heavy: true },
};
const COLORS = ["far", "near", "glow", "clouds"];

/** One mood with its colors as parts. */
function read(strName) {
  const dicMood = { sun: 0, stars: 0, mist: 0, ...PLAIN[strName], sky: PLAIN[strName].sky.map(parts), name: strName };
  for (const strOne of COLORS) if (dicMood[strOne]) dicMood[strOne] = parts(dicMood[strOne]);
  return dicMood;
}

/** The same sky for behind a dark window: its bright colors deeper, so white words need hardly any veil over it. */
function deep(dicOne) {
  // Stars would look like dust behind the words on a card.
  const dicMood = { ...dicOne, stars: dicOne.stars * 0.5, behind: true };
  if (dicMood.sun <= 0) return dicMood;
  const lstDark = parts("#050A1C");
  return {
    ...dicMood,
    sky: dicMood.sky.map((lstOne, intAt) => blend(lstOne, lstDark, [0.42, 0.5, 0.56][intAt])),
    far: blend(dicMood.far, lstDark, 0.42),
    near: blend(dicMood.near, lstDark, 0.36),
    glow: blend(dicMood.glow, parts("#7A5A3A"), 0.45),
    clouds: dicMood.clouds && blend(dicMood.clouds, parts("#3C5C8C"), 0.7),
  };
}

/** The same sky for behind a light window, as if painted with much water. */
function bright(dicMood) {
  const lstMore = dicMood.sun > 0 ? [0.6, 0.66, 0.7] : [0.7, 0.7, 0.7];
  return {
    ...dicMood,
    sky: dicMood.sky.map((lstOne, intAt) => blend(lstOne, WHITE, lstMore[intAt])),
    glow: dicMood.glow && WHITE,
    clouds: dicMood.clouds && WHITE,
    stars: 0,
    mist: 0.6,
  };
}

/** The colors for one mood: as they are, or for behind a "dark" or a "light" window. */
export function colors(strMood, strWindow = "") {
  const dicMood = read(PLAIN[strMood] ? strMood : "day");
  return strWindow === "dark" ? deep(dicMood) : strWindow === "light" ? bright(dicMood) : dicMood;
}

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
