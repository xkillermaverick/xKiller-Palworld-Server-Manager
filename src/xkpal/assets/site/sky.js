/* The landscape of the app, in the light that fits the server and the time of day.
 *
 * `sky` makes one for a banner. `Backdrop` puts it behind the whole page, under as much of a quiet color as the words need.
 * What is in the landscapes stands in the folder `sky`.
 */

import { blend, colors, mood, paint, parts } from "/site/sky/moods.js";
import { build, fitting, known } from "/site/sky/scenes.js";
import { Sheets } from "/site/sky/sheets.js";
import { contrast, lightness, washed, wheel } from "/site/sky/tones.js";

export { mood };

const STRIPS = 8; // The veil is worked out for so many strips, one below the other, as the sky is darker than the horizon.
const ENOUGH = 4.5; // The contrast that words need.

/** A color of the page, such as --window, as its parts. */
function shade(strName, strOther = "#0A84FF") {
  const strColor = getComputedStyle(document.documentElement).getPropertyValue(strName).trim();
  return parts(/^#[0-9a-f]{6}$/i.test(strColor) ? strColor : strOther);
}

/** A number the style sheet has under this name, such as 74% or 8px. */
const amount = (strName) => parseFloat(getComputedStyle(document.documentElement).getPropertyValue(strName)) || 0;

/** Calls something when a place has a new size, and once at the start. A phone's address bar alone does not count. */
function sized(elmPlace, fncDraw) {
  let [intWide, intHigh, intLater] = [0, 0, 0];
  const objWatch = new ResizeObserver(() => {
    const [intNewWide, intNewHigh] = [elmPlace.clientWidth, elmPlace.clientHeight];
    if (!intNewWide || !intNewHigh || (intNewWide === intWide && intNewHigh <= intHigh && intNewHigh > intHigh * 0.8)) return;
    const blnFirst = !intWide;
    [intWide, intHigh] = [intNewWide, intNewHigh];
    clearTimeout(intLater);
    // While somebody drags the edge of the window, it is drawn once at the end.
    if (blnFirst) fncDraw(intWide, intHigh);
    else intLater = setTimeout(() => fncDraw(intWide, intHigh), 160);
  });
  objWatch.observe(elmPlace);
}

/** Fills a place with a landscape. */
function paintInto(elmPlace, intWide, intHigh, { mood: strMood, players: intPlayers, land: strLand, window: strWindow, moves: blnMoves }) {
  const strKnown = known(strLand);
  elmPlace.replaceChildren();
  const objSheets = new Sheets(elmPlace, intWide, intHigh, blnMoves);
  build({ sheets: objSheets, mood: colors(fitting(strKnown, strMood), strWindow), players: intPlayers, land: strKnown, accent: shade("--accent") });
  objSheets.begin();
}

/** A place that is filled edge to edge and that nobody can touch or hear. */
function place(strClass) {
  const elmPlace = document.createElement("div");
  elmPlace.className = strClass;
  elmPlace.setAttribute("aria-hidden", "true");
  Object.assign(elmPlace.style, { position: "absolute", inset: "0", overflow: "hidden", pointerEvents: "none" });
  return elmPlace;
}

/** A landscape for one mood and a number of players. It fills the element it is put in. */
export function sky(strMood, intPlayers, strLandscape, blnMoves = true) {
  const elmSky = place("sky");
  sized(elmSky, (intWide, intHigh) => paintInto(elmSky, intWide, intHigh, { mood: strMood, players: intPlayers, land: strLandscape, window: "", moves: blnMoves }));
  return elmSky;
}

/** The landscape behind the whole page. */
export class Backdrop {
  /** Puts it into the page. `dicLook` is what the server says about the look of the app. */
  constructor(dicLook) {
    this.dicLook = dicLook;
    this.strMood = mood({ state: "running" });
    this.intPlayers = 0;
    this.elmAll = place("backdrop");
    Object.assign(this.elmAll.style, { position: "fixed", zIndex: "-1" });
    this.elmVeil = place("veil");
    sized(this.elmAll, () => this.draw());
    // The names of both looks are the same, but not their colors.
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => this.elmAll.isConnected && this.draw());
  }

  /** Takes over what the server is doing. */
  follow(dicState) {
    const [strMood, intPlayers] = [mood(dicState), dicState.players || 0];
    if (strMood === this.strMood && intPlayers === this.intPlayers) return;
    [this.strMood, this.intPlayers] = [strMood, intPlayers];
    if (this.elmAll.childElementCount) this.draw();
  }

  /** Puts it into the page. Whatever moves in it stopped when it was taken away, so then it is drawn anew. */
  place() {
    const blnAgain = !this.elmAll.isConnected && this.elmAll.childElementCount;
    document.body.prepend(this.elmAll);
    if (blnAgain) this.draw();
  }

  /** Draws it anew. The one before stays until the new one has come up over it. */
  draw() {
    const [intWide, intHigh] = [this.elmAll.clientWidth, this.elmAll.clientHeight];
    if (!intWide || !intHigh) return;
    const lstOld = [...this.elmAll.querySelectorAll(".sky")];
    const elmNew = place("sky");
    this.elmAll.append(elmNew, this.elmVeil);
    const blnDark = lightness(shade("--window", "#18181A")) < 0.18;
    paintInto(elmNew, intWide, intHigh, { mood: this.strMood, players: this.intPlayers, land: this.dicLook.landscape, window: blnDark ? "dark" : "light", moves: this.dicLook.moves });
    if (amount("--blur")) elmNew.style.filter = `blur(${amount("--blur")}px)`;
    this.#cover(elmNew);
    const clear = () => lstOld.forEach((elmOne) => elmOne.remove());
    if (lstOld.length) elmNew.animate({ opacity: [0, 1] }, { duration: 700 }).finished.then(clear, clear);
  }

  /** Lays the color of the window over it, strip by strip, only as strong as the words need. */
  #cover(elmSky) {
    const objSmall = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
    [objSmall.canvas.width, objSmall.canvas.height] = [24, STRIPS * 4];
    objSmall.imageSmoothingQuality = "high";
    const [dblAcross, dblDown] = [24 / elmSky.clientWidth, (STRIPS * 4) / elmSky.clientHeight];
    for (const elmSheet of elmSky.children) {
      const { left, top, width, height } = elmSheet.style;
      objSmall.drawImage(elmSheet, parseFloat(left) * dblAcross, parseFloat(top) * dblDown, parseFloat(width) * dblAcross, parseFloat(height) * dblDown);
    }
    const [lstWindow, lstPanel, lstText, lstSoft] = ["--window", "--panel", "--text", "--soft"].map((strOne) => shade(strOne));
    const dblSee = 1 - amount("--solid-card") / 100;
    const reads = (lstBase, lstShown) => [[lstBase, 1], [lstPanel, dblSee]].every(([lstGround, dblThrough]) => {
      const lstUnder = blend(lstGround, lstShown, dblThrough);
      return Math.min(contrast(lstText, lstUnder), contrast(lstSoft, lstUnder)) >= ENOUGH;
    });
    const dblMost = lightness(lstWindow) < 0.18 ? 0.62 : 0.95;
    const lstVeil = Array.from({ length: STRIPS }, (_, intStrip) => {
      const objDots = objSmall.getImageData(0, intStrip * 4, 24, 4).data;
      const lstDots = Array.from({ length: objDots.length / 4 }, (_none, intAt) => [...objDots.slice(intAt * 4, intAt * 4 + 3)]).sort((lstOne, lstTwo) => lightness(lstOne) - lightness(lstTwo));
      // The color of the window takes on the hue of what it lies over: blue over the sky, green over the grass.
      const lstMiddle = [0, 1, 2].map((intPart) => lstDots.reduce((dblSum, lstOne) => dblSum + lstOne[intPart], 0) / lstDots.length);
      const lstBase = washed(lstWindow, lstMiddle, Math.min(dblMost, wheel(lstMiddle)[1] * 1.4));
      let dblVeil = this.dicLook.dim / 100;
      while (dblVeil < 1 && ![lstDots[0], lstDots.at(-1)].every((lstOne) => reads(lstBase, blend(lstOne, lstBase, dblVeil)))) dblVeil += 0.02;
      return [lstBase, Math.min(1, dblVeil)];
    });
    // Between two strips the stronger one counts, so words can be read everywhere.
    const lstStops = Array.from({ length: STRIPS + 1 }, (_, intEdge) => {
      const [[lstUpper, dblUpper], [lstLower, dblLower]] = [lstVeil[Math.max(0, intEdge - 1)], lstVeil[Math.min(STRIPS - 1, intEdge)]];
      return paint(blend(lstUpper, lstLower, 0.5), Math.max(dblUpper, dblLower));
    });
    this.elmVeil.style.background = `linear-gradient(${lstStops.join(", ")})`;
  }
}
