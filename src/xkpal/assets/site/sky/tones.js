/* How a color looks to the eye: its hue, how light it is, and how well it can be told from another one. */

const { abs, max, min } = Math;

/** How light a color looks, from 0 to 1. */
export function lightness(lstColor) {
  const [dblRed, dblGreen, dblBlue] = lstColor.map((dblPart) => (dblPart / 255 <= 0.04045 ? dblPart / 255 / 12.92 : ((dblPart / 255 + 0.055) / 1.055) ** 2.4));
  return 0.2126 * dblRed + 0.7152 * dblGreen + 0.0722 * dblBlue;
}

/** How well two colors can be told apart, from 1 to 21. */
export function contrast(lstOne, lstOther) {
  const [dblLow, dblHigh] = [lightness(lstOne), lightness(lstOther)].sort((dblFirst, dblSecond) => dblFirst - dblSecond);
  return (dblHigh + 0.05) / (dblLow + 0.05);
}

/** The hue of a color in degrees, and how far it is from gray, from 0 to 1. */
export function wheel(lstColor) {
  const [dblRed, dblGreen, dblBlue] = lstColor.map((dblPart) => dblPart / 255);
  const [dblMost, dblLeast] = [max(dblRed, dblGreen, dblBlue), min(dblRed, dblGreen, dblBlue)];
  const dblRange = dblMost - dblLeast;
  if (!dblRange) return [0, 0];
  const dblTurn = dblMost === dblRed ? (dblGreen - dblBlue) / dblRange : dblMost === dblGreen ? 2 + (dblBlue - dblRed) / dblRange : 4 + (dblRed - dblGreen) / dblRange;
  return [(dblTurn * 60 + 360) % 360, dblRange / (1 - abs(dblMost + dblLeast - 1))];
}

/** A color from its hue in degrees, how far it is from gray, and its light, both from 0 to 1. */
function mixed(dblHue, dblFull, dblLight) {
  const dblReach = dblFull * min(dblLight, 1 - dblLight);
  return [0, 8, 4].map((intPart) => {
    const dblAt = (intPart + dblHue / 30) % 12;
    return 255 * (dblLight - dblReach * max(-1, min(dblAt - 3, 9 - dblAt, 1)));
  });
}

/** A gray with a breath of another color, exactly as light to the eye as before, so words on it read the same. */
export function washed(lstColor, lstTint, dblFull) {
  const dblWanted = lightness(lstColor);
  const [dblHue] = wheel(lstTint);
  let [dblLow, dblHigh, lstFound] = [0, 1, lstColor];
  for (let intStep = 0; intStep < 12; intStep += 1) {
    const dblLight = (dblLow + dblHigh) / 2;
    lstFound = mixed(dblHue, dblFull, dblLight);
    if (lightness(lstFound) < dblWanted) dblLow = dblLight;
    else dblHigh = dblLight;
  }
  return lstFound;
}
