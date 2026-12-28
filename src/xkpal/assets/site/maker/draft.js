/* The website somebody works on: every change, the way back, and saving by itself. */

import { get, post } from "/site/link.js";
import { shown } from "/site/speech.js";

const STEPS = 100;
const SAME = 1200; // Typing within this time is one step back, not one for each letter.
const LATER = 900;
const WEEK = 7 * 86400;
// Texts that visitors read. Everything else is an address, a number or a choice.
const READ = new Set(["title", "text", "button", "button2", "caption", "about", "done"]);

/** A new ID for a page or an element. */
export const fresh = () => crypto.getRandomValues(new Uint32Array(1))[0].toString(16).padStart(8, "0");

/** A copy that shares nothing with the first one. */
export const twin = (varWhat) => structuredClone(varWhat);

export class Draft {
  /** `dicAll` is the answer of the server when the page maker opens. */
  constructor(dicAll) {
    this.all = dicAll;
    this.design = dicAll.draft.design;
    this.stamp = dicAll.draft.stamp;
    this.changed = dicAll.draft.changed;
    this.state = "";
    this.slug = "";
    this.chosen = "";
    this.elements = Object.fromEntries(dicAll.elements.map((dicOne) => [dicOne.id, dicOne]));
    this.ears = new Set();
    this.back = [];
    this.ahead = [];
    this.last = { strWhat: "", dblAt: 0 };
    this.timer = 0;
    this.busy = Promise.resolve();
  }

  /** Hears what changed: "design", "block", "look", "page", "choice", "state" or "files". */
  on(fncHear) {
    this.ears.add(fncHear);
  }

  tell(strWhat, varMore = null) {
    for (const fncHear of this.ears) fncHear(strWhat, varMore);
  }

  /** The page that is open. When it is gone, the first one is. */
  get page() {
    return this.design.pages.find((dicOne) => dicOne.slug === this.slug) || this.design.pages[0];
  }

  /** The chosen element, or nothing. */
  get block() {
    return this.page.blocks.find((dicOne) => dicOne.id === this.chosen) || null;
  }

  open(strSlug) {
    this.slug = strSlug;
    this.chosen = "";
    this.tell("page");
  }

  choose(strId, strFrom = "") {
    if (this.chosen === strId) return;
    this.chosen = strId;
    this.tell("choice", strFrom);
  }

  /** Changes something. `strWhat` says what, so changes of the same thing in one go become one step back. */
  change(strWhat, fncDo, { strTell = "design", varMore = null, blnWords = false } = {}) {
    const dblNow = Date.now();
    if (strWhat !== this.last.strWhat || dblNow - this.last.dblAt > SAME) {
      this.back.push(JSON.stringify([this.design, this.slug]));
      this.back.splice(0, this.back.length - STEPS);
    }
    this.last = { strWhat, dblAt: dblNow };
    this.ahead = [];
    if (blnWords && !this.design.own) this.own();
    fncDo(this.design);
    this.changed = true;
    this.tell(strTell, varMore);
    this.later();
  }

  /** From the first own word on, visitors read what stands here. So all other words are kept in this language too. */
  own() {
    const translate = (varIn) => {
      if (Array.isArray(varIn)) varIn.forEach(translate);
      else if (varIn && typeof varIn === "object") {
        for (const [strName, varOne] of Object.entries(varIn)) {
          if (typeof varOne === "string" && READ.has(strName)) varIn[strName] = shown(varOne);
          else translate(varOne);
        }
      }
    };
    translate(this.design.pages);
    translate(this.design.foot);
    for (const dicPart of [this.design.top, this.design.loader]) translate(dicPart);
    this.design.own = true;
  }

  /** Goes one step back or forward again. */
  step(lstFrom, lstTo) {
    if (!lstFrom.length) return;
    lstTo.push(JSON.stringify([this.design, this.slug]));
    [this.design, this.slug] = JSON.parse(lstFrom.pop());
    this.last = { strWhat: "", dblAt: 0 };
    this.changed = true;
    if (!this.block) this.chosen = "";
    this.tell("all");
    this.later();
  }

  undo() {
    this.step(this.back, this.ahead);
  }

  redo() {
    this.step(this.ahead, this.back);
  }

  /** Takes another design in the place of this one. It can be undone like everything else. */
  replace(dicDesign) {
    this.back.push(JSON.stringify([this.design, this.slug]));
    this.ahead = [];
    this.design = dicDesign;
    this.slug = "";
    this.chosen = "";
    this.changed = true;
    this.tell("all");
    this.later();
  }

  /* Saving */

  /** Saves a moment after the last change. */
  later() {
    clearTimeout(this.timer);
    this.say("waiting");
    this.timer = setTimeout(() => this.save().catch(() => {}), LATER);
  }

  say(strState) {
    this.state = strState;
    this.tell("state");
  }

  /** Saves now. One after the other, so an older one can never come last. */
  save() {
    clearTimeout(this.timer);
    this.busy = this.busy.catch(() => {}).then(async () => {
      if (this.state !== "waiting" && this.state !== "failed") return;
      this.say("saving");
      try {
        this.stamp = (await post("/api/design/save", { design: this.design, before: this.stamp })).stamp;
        if (this.state === "saving") this.say("saved");
      } catch (objError) {
        this.say("failed");
        this.problem = objError.message;
        this.tell("problem");
        throw objError;
      }
    });
    return this.busy;
  }

  async publish() {
    await this.save();
    const dicSaid = await post("/api/design/publish");
    this.stamp = dicSaid.stamp;
    this.changed = false;
    this.say("saved");
    return dicSaid.said;
  }

  async drop() {
    clearTimeout(this.timer);
    await this.busy.catch(() => {});
    const dicRow = await post("/api/design/drop");
    this.stamp = dicRow.stamp;
    this.replace(dicRow.design);
    clearTimeout(this.timer);
    this.changed = false;
    this.say("saved");
  }

  async files() {
    this.all.files = await get("/api/design/files");
    this.tell("files");
  }

  /* Elements */

  /** A new element with everything it needs. */
  make(strKind) {
    const dicKind = this.elements[strKind];
    const dicWith = this.entry(dicKind);
    // A countdown needs a day in the future, on the hour.
    if (strKind === "countdown") dicWith.when = Math.ceil(Date.now() / 3600000) * 3600 + WEEK;
    // Elements about the server have a title at once. The others are empty until somebody writes.
    if ("title" in dicWith && dicKind.group !== "Content") dicWith.title = this.design.own ? shown(dicKind.title) : dicKind.title;
    const lstRows = dicKind.fields.find((dicField) => dicField.kind === "rows");
    if (lstRows) dicWith.rows = [this.entry(lstRows)];
    return { id: fresh(), kind: strKind, wide: dicKind.wide, half: false, off: "", who: "all", back: dicKind.back, with: dicWith };
  }

  /** Everything an element or an entry of a list starts with. */
  entry(dicOf) {
    return Object.fromEntries(dicOf.fields.map((dicOne) => [dicOne.id, dicOne.kind === "when" ? Math.floor(Date.now() / 1000) : twin(dicOne.usual)]));
  }

  /** Puts an element at a place on the page. */
  add(strKind, intAt = null) {
    const dicNew = this.make(strKind);
    const intAfter = this.page.blocks.findIndex((dicOne) => dicOne.id === this.chosen);
    const intPlace = intAt ?? (intAfter < 0 ? this.page.blocks.length : intAfter + 1);
    this.change("add", () => this.page.blocks.splice(intPlace, 0, dicNew));
    this.choose(dicNew.id, "add");
    return dicNew;
  }

  /** Moves an element in front of the one that is at this place now. */
  move(strId, intTo) {
    const lstBlocks = this.page.blocks;
    const intFrom = lstBlocks.findIndex((dicOne) => dicOne.id === strId);
    if (intFrom < 0 || intTo === intFrom || intTo === intFrom + 1) return;
    this.change("move", () => {
      const [dicOne] = lstBlocks.splice(intFrom, 1);
      lstBlocks.splice(intTo > intFrom ? intTo - 1 : intTo, 0, dicOne);
    });
  }

  /** Moves the chosen element one place up or down. */
  nudge(intBy) {
    const intAt = this.page.blocks.findIndex((dicOne) => dicOne.id === this.chosen);
    const intTo = intAt + (intBy > 0 ? 2 : -1);
    if (intAt >= 0 && intTo >= 0 && intTo <= this.page.blocks.length) this.move(this.chosen, intTo);
  }

  copy() {
    const dicOne = this.block;
    if (!dicOne) return;
    const dicNew = { ...twin(dicOne), id: fresh() };
    this.change("copy", () => this.page.blocks.splice(this.page.blocks.indexOf(dicOne) + 1, 0, dicNew));
    this.choose(dicNew.id, "add");
  }

  remove() {
    const dicOne = this.block;
    if (!dicOne) return;
    this.chosen = "";
    this.change("remove", () => this.page.blocks.splice(this.page.blocks.indexOf(dicOne), 1));
    this.tell("choice");
  }
}
