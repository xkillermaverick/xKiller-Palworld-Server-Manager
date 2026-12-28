/* A landscape as sheets that lie behind each other. Each one is drawn once and then only moved, which costs next to nothing.
 *
 * Whatever stands still between two moving things shares one sheet. What flies is drawn anew, a few times in a second, and
 * only while it can be seen and nobody asked for less movement.
 */

import * as bits from "/site/sky/bits.js";

// How far a sheet goes on beyond the edges, so that no edge shows when it moves.
export const SPARE = 40;
const EACH = 42; // Milliseconds between two pictures of what flies.
const CALM = matchMedia("(prefers-reduced-motion: reduce)");

/** The sheets of one landscape, in a place of this size. */
export class Sheets {
  /** Starts with none. `blnMoves` says if anything moves. */
  constructor(elmPlace, dblWide, dblHigh, blnMoves) {
    this.elmPlace = elmPlace;
    [this.wide, this.high] = [dblWide, dblHigh];
    this.moves = blnMoves && !CALM.matches;
    // A very large window does not need every dot of a fine screen.
    this.dblRatio = Math.min(devicePixelRatio || 1, dblWide * dblHigh > 2e6 ? 1 : 2);
    this.objStill = null;
    this.lstFlying = [];
  }

  /** A new canvas at a place. The drawing uses the same places as the whole picture does. */
  #canvas(dblX, dblY, dblWide, dblHigh, dblRatio = this.dblRatio) {
    const elmSheet = document.createElement("canvas");
    elmSheet.width = Math.max(1, Math.ceil(dblWide * dblRatio));
    elmSheet.height = Math.max(1, Math.ceil(dblHigh * dblRatio));
    Object.assign(elmSheet.style, { position: "absolute", left: `${dblX}px`, top: `${dblY}px`, width: `${dblWide}px`, height: `${dblHigh}px` });
    this.elmPlace.append(elmSheet);
    const objDraw = elmSheet.getContext("2d");
    objDraw.setTransform(dblRatio, 0, 0, dblRatio, -dblX * dblRatio, -dblY * dblRatio);
    return objDraw;
  }

  /** Draws something that stays where it is. */
  still(fncDraw) {
    this.objStill ??= this.#canvas(0, 0, this.wide, this.high);
    this.objStill.save();
    fncDraw(this.objStill);
    this.objStill.restore();
  }

  /** Draws something with a movement of its own.
   *
   * `drift` is in dots per second to the right, and what leaves on one side comes back on the other. `sway` and `rise` are
   * the dots to each side, and up and down, in `period` seconds. `pulse` says how much of it fades away and comes back.
   * Something without edges, such as a glow, can be drawn `less` times smaller.
   */
  moving([dblX, dblY, dblWide, dblHigh], fncDraw, { drift: dblDrift = 0, sway: dblSway = 0, rise: dblRise = 0, period: dblPeriod = 10, pulse: dblPulse = 0, start: dblStart = 0, less: intLess = 1 } = {}) {
    if (!this.moves) {
      this.still(fncDraw);
      return;
    }
    this.objStill = null;
    const objDraw = this.#canvas(dblX, dblY, dblWide, dblHigh, this.dblRatio / intLess);
    fncDraw(objDraw);
    const elmSheet = objDraw.canvas;
    const dicTurn = { iterations: Infinity, direction: "alternate", easing: "ease-in-out", duration: dblPeriod * 500, delay: -dblStart * 160 * dblPeriod };
    if (dblDrift) {
      const dblRound = this.wide + dblWide;
      elmSheet.animate({ transform: [`translateX(${-dblX - dblWide}px)`, `translateX(${this.wide - dblX}px)`] }, { iterations: Infinity, duration: (dblRound / dblDrift) * 1000, delay: (-(dblX + dblWide) / dblDrift) * 1000 });
    }
    if (dblSway) elmSheet.animate({ transform: [`translateX(${-dblSway}px)`, `translateX(${dblSway}px)`] }, dicTurn);
    if (dblRise) elmSheet.animate({ translate: [`0 ${dblRise}px`, `0 ${-dblRise}px`] }, { ...dicTurn, delay: dicTurn.delay - dblPeriod * 250 });
    if (dblPulse) elmSheet.animate({ opacity: [1, 1 - dblPulse] }, { ...dicTurn, duration: dblPeriod * 365 });
  }

  /** Lets something fly through a place, by its name in `bits.js`. */
  flying(strWhat, lstPlace) {
    if (!this.moves) return;
    this.objStill = null;
    const objDraw = this.#canvas(...lstPlace, 1);
    objDraw.setTransform(1, 0, 0, 1, 0, 0);
    this.lstFlying.push([bits[strWhat], objDraw, lstPlace[2], lstPlace[3]]);
  }

  /** Begins to draw what flies. It ends by itself once the landscape is gone, and rests while nobody can see it. */
  begin() {
    if (!this.lstFlying.length) return;
    let [dblLast, intFrame] = [0, 0];
    const step = (dblNow) => {
      if (!this.elmPlace.isConnected) {
        objWatch.disconnect();
        return;
      }
      intFrame = requestAnimationFrame(step);
      if (dblNow - dblLast < EACH) return;
      dblLast = dblNow;
      for (const [fncDraw, objDraw, dblWide, dblHigh] of this.lstFlying) {
        objDraw.clearRect(0, 0, dblWide, dblHigh);
        fncDraw(objDraw, dblWide, dblHigh, dblNow / 1000);
      }
    };
    const objWatch = new IntersectionObserver((lstSeen) => {
      cancelAnimationFrame(intFrame);
      if (lstSeen.at(-1).isIntersecting) intFrame = requestAnimationFrame(step);
      else if (!this.elmPlace.isConnected) objWatch.disconnect();
    });
    objWatch.observe(this.elmPlace);
  }
}
