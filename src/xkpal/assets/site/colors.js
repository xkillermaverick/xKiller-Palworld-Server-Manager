/* The one color of the site. Words on it, and words in it, stay easy to read with any color. */

const ACCENTS = { blue: "#0071E3", purple: "#8944AB", pink: "#D30F63", red: "#C2202B", orange: "#C04C00", yellow: "#F5C400", green: "#248A3D", ice: "#BFE6FA" };

/** The three parts of a color such as #0071E3, each from 0 to 1. */
const parts = (strColor) => [1, 3, 5].map((intAt) => parseInt(strColor.slice(intAt, intAt + 2), 16) / 255);

/** How bright a color looks. */
function light(lstParts) {
  const [dblRed, dblGreen, dblBlue] = lstParts.map((dblOne) => (dblOne <= 0.03928 ? dblOne / 12.92 : ((dblOne + 0.055) / 1.055) ** 2.4));
  return 0.2126 * dblRed + 0.7152 * dblGreen + 0.0722 * dblBlue;
}

/** How well one color can be read on another. */
function contrast(lstOne, lstOther) {
  const [dblLow, dblHigh] = [light(lstOne), light(lstOther)].sort((dblFirst, dblSecond) => dblFirst - dblSecond);
  return (dblHigh + 0.05) / (dblLow + 0.05);
}

const mixed = (lstOne, lstOther, dblPart) => lstOne.map((dblOne, intAt) => dblOne * (1 - dblPart) + lstOther[intAt] * dblPart);
const text = (lstParts) => `#${lstParts.map((dblOne) => Math.round(dblOne * 255).toString(16).padStart(2, "0")).join("")}`;

/** Moves a color toward white or black until it can be read on the panel. */
function readable(lstColor, strPanel, strToward) {
  let lstNow = lstColor;
  for (let intStep = 0; intStep < 20 && contrast(lstNow, parts(strPanel)) < 5; intStep += 1) lstNow = mixed(lstNow, parts(strToward), 0.12);
  return text(lstNow);
}

/** Gives the site its color. `strWanted` is a name from the list or a color such as #0071E3. */
export function paint(strWanted) {
  const strColor = /^#[0-9a-f]{6}$/i.test(strWanted) ? strWanted : ACCENTS[strWanted] || ACCENTS.blue;
  const lstColor = parts(strColor);
  const blnBright = contrast(lstColor, parts("#FFFFFF")) < 4;
  const objStyle = document.documentElement.style;
  objStyle.setProperty("--accent", strColor);
  objStyle.setProperty("--accent-hover", text(mixed(lstColor, parts(blnBright ? "#000000" : "#FFFFFF"), 0.12)));
  objStyle.setProperty("--on-accent", blnBright ? "#1D1D1F" : "#FFFFFF");
  objStyle.setProperty("--ink-dark", readable(lstColor, "#262629", "#FFFFFF"));
  objStyle.setProperty("--ink-light", readable(lstColor, "#FFFFFF", "#000000"));
}
