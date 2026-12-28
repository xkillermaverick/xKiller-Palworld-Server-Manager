/* The page in the middle of the page maker. It is drawn by the same code as for visitors, inside a closed part of this
 * page, so the looks of the website and those of the page maker never mix. */

import { icon, make } from "/site/dom.js";
import { post } from "/site/link.js";
import { shown } from "/site/speech.js";
import { View } from "/site/home/view.js";

const FAR = 6; // So many pixels turn a click into a drag.
const EDGE = 70;
const EXTRA = `
  :host { position: absolute; inset: 0; display: block; overflow: hidden; background: var(--window); color-scheme: light; }
  .behind { position: absolute; }
  .roll { position: absolute; inset: 0; overflow: auto; overscroll-behavior: contain; scrollbar-width: thin; scrollbar-color: var(--edge) transparent; }
  .web { min-height: 100%; }
  .web * { -webkit-user-drag: none; }
  .block { position: relative; cursor: default; transition: none; min-height: 28px; touch-action: pan-y; }
  .block:hover { outline: 1.5px solid color-mix(in srgb, #0a84ff 55%, transparent); outline-offset: 3px; }
  .block.chosen { outline: 2px solid #0a84ff; outline-offset: 3px; z-index: 2; }
  .block.dragged { opacity: 0.35; }
  .block :is(video, iframe) { pointer-events: none; }
  .web a { cursor: default; }
  [data-field] { min-width: 1ch; }
  .chosen [data-field] { cursor: text; }
  .block:not(.chosen) [data-field]:empty { display: none; }
  [data-field]:empty::before { content: attr(data-hint); opacity: 0.45; font-weight: 400; }
  [contenteditable] { outline: none; user-select: text; }
  .grips { position: absolute; top: -21px; right: 8px; z-index: 6; display: flex; gap: 1px; padding: 3px; border-radius: 10px; background: #0a84ff; color: #fff; box-shadow: 0 3px 12px rgb(0 0 0 / 0.25); font: 500 13px/1 Inter, system-ui, sans-serif; }
  .web .grips button { width: 30px; height: 28px; display: grid; place-items: center; border: 0; border-radius: 7px; background: none; color: #fff; cursor: pointer; }
  .web .grips button:hover { background: rgb(255 255 255 / 0.22); }
  .grips .icon { width: 16px; height: 16px; }
  .web .grips .grip { cursor: grab; touch-action: none; }
  .block:first-child .grips { top: 8px; }
  .stretch { position: absolute; z-index: 6; top: 50%; right: -9px; width: 12px; height: 44px; margin-top: -22px; border: 0; border-radius: 6px; background: #0a84ff; box-shadow: 0 0 0 2px #fff; cursor: ew-resize; touch-action: none; padding: 0; }
  [data-full] > .stretch { right: 6px; }
  .mark { position: absolute; z-index: 8; background: #0a84ff; border-radius: 2px; pointer-events: none; }
  .hidden-here { opacity: 0.4; }
  .note { position: absolute; top: 8px; left: 8px; z-index: 5; display: flex; align-items: center; gap: 6px; padding: 4px 8px; border-radius: 7px; background: rgb(0 0 0 / 0.62); color: #fff; font: 500 12px/1.2 Inter, system-ui, sans-serif; pointer-events: none; }
  .note .icon { width: 13px; height: 13px; }
  .bare { grid-column: 1 / -1; display: grid; place-items: center; min-height: 260px; border: 2px dashed var(--edge); border-radius: var(--round); color: var(--soft); }
`;

/** Lets a style sheet for a whole page work inside the closed part. */
const inside = (strSheet) => strSheet.replace(/:root((?:\[[^\]]*\]|:[a-z-]+(?:\((?:[^()]|\([^)]*\))*\))?)*)/g, (_strAll, strMore) => (strMore ? `:host(${strMore})` : ":host"));

export class Canvas {
  constructor(elmStage, objDraft) {
    this.draft = objDraft;
    this.stage = elmStage;
    this.host = make("div", { class: "sheet" });
    this.root = this.host.attachShadow({ mode: "open" });
    this.looks = new CSSStyleSheet();
    this.values = {};
    this.asked = 0;
    this.timer = 0;
    this.root.addEventListener("pointerdown", (objEvent) => this.press(objEvent));
    this.root.addEventListener("click", (objEvent) => this.click(objEvent));
    this.root.addEventListener("dblclick", (objEvent) => this.write(objEvent));
    this.root.addEventListener("submit", (objEvent) => objEvent.preventDefault());
    elmStage.append(this.host);
  }

  /** Loads the style sheets of the website once. */
  async start() {
    const lstTexts = await Promise.all(["/site/fonts.css", "/site/home/loader.css", "/site/home/home.css"].map(async (strPath) => (await fetch(strPath)).text()));
    this.fixed = new CSSStyleSheet();
    this.fixed.replaceSync(inside(lstTexts.join("\n").replace(/@font-face\s*\{[^}]*\}/g, "").replace(/^@view-transition.*$/gm, "")));
    this.own = new CSSStyleSheet();
    this.own.replaceSync(EXTRA);
    this.root.adoptedStyleSheets = [this.fixed, this.looks, this.own];
    await this.ask();
    this.draw();
  }

  /** Light or dark in the page maker, whatever the device says. */
  light(strLook) {
    this.host.dataset.look = strLook;
    this.host.style.colorScheme = strLook;
  }

  /** Asks the server how the design looks and what the live elements show. */
  async ask() {
    const intThis = ++this.asked;
    const { slug: strPage } = this.draft.page;
    const dicSaid = await post("/api/design/preview", { design: this.draft.design, page: strPage });
    if (intThis !== this.asked) return;
    this.looks.replaceSync(inside(dicSaid.sheet + this.draft.design.style));
    this.values = dicSaid.values;
    this.view?.update(this.values);
    this.mark();
  }

  /** Asks a moment later, when nothing more is changed. */
  soon(intAfter = 250) {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.ask().catch(() => {}), intAfter);
  }

  /** The drawing of one page of a design, as visitors get it. */
  viewOf(dicDesign, dicPage, dicValues) {
    const { name: strName, landscape: strLandscape, moves: blnMoves } = this.draft.all;
    const { top: dicTop } = dicDesign;
    return new View(
      {
        ...dicDesign,
        page: dicPage,
        menu: dicDesign.pages.filter((dicOne) => dicOne.menu),
        guest: "",
        name: dicTop.name || strName,
        logo: dicTop.logo ? `/media/${dicTop.logo}` : "/images/mark.png",
        landscape: strLandscape,
        moves: blnMoves,
        values: dicValues,
      },
      { blnEdit: true },
    );
  }

  /** The first page of a design as a small picture. */
  async small(dicDesign) {
    const dicSaid = await post("/api/design/preview", { design: dicDesign, page: "" });
    const elmHost = make("div", { class: "small-page", inert: true });
    const objRoot = elmHost.attachShadow({ mode: "open" });
    const objLooks = new CSSStyleSheet();
    objLooks.replaceSync(inside(dicSaid.sheet));
    objRoot.adoptedStyleSheets = [this.fixed, objLooks, this.own];
    if (dicDesign.look.mode !== "system") elmHost.dataset.look = dicDesign.look.mode;
    const [elmBehind, elmWeb] = this.viewOf(dicDesign, dicDesign.pages[0], dicSaid.values).draw();
    objRoot.append(elmBehind, elmWeb);
    return elmHost;
  }

  /** Draws the whole page. */
  draw() {
    const { design: dicDesign, page: dicPage } = this.draft;
    const dblAt = this.roll?.scrollTop || 0;
    this.host.lang = document.documentElement.lang;
    this.view = this.viewOf(dicDesign, dicPage, this.values);
    const [elmBehind, elmWeb] = this.view.draw();
    this.roll = make("div", { class: "roll" }, elmWeb);
    this.root.replaceChildren(elmBehind, this.roll);
    if (!dicPage.blocks.length) this.view.elmMain.append(make("div", { class: "bare" }, "Drag an element here."));
    this.roll.scrollTop = dblAt;
    this.view.tick();
    this.mark();
  }

  /** Draws one element again. */
  redraw(strId) {
    const objKept = this.view.blocks.get(strId);
    const dicBlock = this.draft.page.blocks.find((dicOne) => dicOne.id === strId);
    if (!objKept || !dicBlock) return;
    this.view.place(dicBlock, objKept.elmBlock);
    this.view.tick();
    this.mark();
  }

  /** Shows which element is chosen, with its controls, and what is not shown to everybody. */
  mark() {
    if (!this.view) return;
    for (const elmOld of this.root.querySelectorAll(".grips, .stretch, .note")) elmOld.remove();
    const blnPhone = this.host.offsetWidth < 641;
    for (const [strId, { dicBlock, elmBlock }] of this.view.blocks) {
      const blnChosen = strId === this.draft.chosen;
      elmBlock.classList.toggle("chosen", blnChosen);
      elmBlock.tabIndex = 0;
      elmBlock.setAttribute("aria-label", this.draft.elements[dicBlock.kind].title);
      for (const elmText of elmBlock.querySelectorAll("[data-field]:not([data-hint])")) elmText.dataset.hint = shown(elmText.dataset.field.endsWith("title") ? "Title" : "Text");
      // Something hidden on this screen stays in reach, only paler.
      const blnAway = dicBlock.off === (blnPhone ? "phone" : "computer");
      elmBlock.dataset.off = "";
      elmBlock.classList.toggle("hidden-here", blnAway);
      if (blnAway || dicBlock.who !== "all") elmBlock.append(make("span", { class: "note" }, blnAway ? icon(blnPhone ? "monitor" : "smartphone") : icon("lock"), blnAway ? (blnPhone ? "Only on computers" : "Only on phones") : "Not for everybody"));
      if (blnChosen) elmBlock.append(...this.grips(dicBlock, elmBlock));
    }
  }

  /** The controls on the chosen element. */
  grips(dicBlock, elmBlock) {
    const tool = (strIcon, strText, fncDo, strLook = "") => {
      const elmTool = make("button", { type: "button", class: strLook, title: strText, "aria-label": strText }, icon(strIcon));
      elmTool.addEventListener("click", (objEvent) => {
        objEvent.stopPropagation();
        fncDo();
      });
      return elmTool;
    };
    const elmStretch = make("button", { type: "button", class: "stretch", title: "Width", "aria-label": "Width" });
    elmStretch.addEventListener("pointerdown", (objEvent) => this.stretch(objEvent, dicBlock, elmBlock));
    return [
      make("div", { class: "grips" }, tool("grip-vertical", "Move", () => {}, "grip"), tool("arrow-up", "Up", () => this.draft.nudge(-1)), tool("arrow-down", "Down", () => this.draft.nudge(1)), tool("copy", "Duplicate", () => this.draft.copy()), tool("trash-2", "Delete", () => this.draft.remove())),
      ...(this.host.offsetWidth > 640 ? [elmStretch] : []),
    ];
  }

  /** Brings the chosen element into view. */
  show() {
    this.view.blocks.get(this.draft.chosen)?.elmBlock.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  /* Choosing and writing */

  click(objEvent) {
    objEvent.preventDefault();
    if (this.moved) return;
    const elmMenu = objEvent.target.closest?.("[data-slug], .name");
    if (elmMenu) {
      this.draft.open(elmMenu.dataset.slug || "");
      return;
    }
    const strId = objEvent.target.closest?.(".block")?.dataset.id || "";
    // The second click on a text of the chosen element starts writing, as in every other editor.
    if (strId && strId === this.draft.chosen) this.write(objEvent);
    this.draft.choose(strId, "canvas");
  }

  /** Lets a short text be changed right where it stands. */
  write(objEvent) {
    const elmBlock = objEvent.target.closest?.(".block");
    const elmText = objEvent.target.closest?.("[data-field]");
    if (!elmText || elmText.isContentEditable) {
      const elmLong = objEvent.target.closest?.("[data-text]");
      if (elmLong) this.draft.tell("text", elmLong.dataset.text);
      return;
    }
    const strId = elmBlock.dataset.id;
    const lstWay = elmText.dataset.field.split(".");
    elmText.setAttribute("contenteditable", "plaintext-only");
    elmText.focus();
    const typed = () =>
      this.draft.change(
        `${strId} ${elmText.dataset.field}`,
        () => {
          const dicBlock = this.draft.page.blocks.find((dicOne) => dicOne.id === strId);
          const dicIn = lstWay.slice(0, -1).reduce((varIn, strPart) => varIn[strPart], dicBlock.with);
          dicIn[lstWay.at(-1)] = elmText.textContent.replace(/\s+/g, " ").slice(0, 300);
        },
        { strTell: "typed", varMore: strId, blnWords: true },
      );
    elmText.addEventListener("input", typed);
    elmText.addEventListener("keydown", (objKey) => {
      objKey.stopPropagation();
      if (objKey.key !== "Enter" && objKey.key !== "Escape") return;
      objKey.preventDefault();
      elmText.blur();
    });
    elmText.addEventListener("blur", () => this.redraw(strId), { once: true });
  }

  /* Dragging */

  /** Begins to drag an element of the page, once the pointer has moved far enough. */
  press(objEvent) {
    this.moved = false;
    const elmBlock = objEvent.target.closest?.(".block");
    const blnGrip = Boolean(objEvent.target.closest?.(".grip"));
    // A finger scrolls the page. Only the grip moves an element then.
    if (!elmBlock || objEvent.button || (objEvent.pointerType !== "mouse" && !blnGrip) || objEvent.target.closest(".stretch, [contenteditable]")) return;
    if (objEvent.target.closest(".grips") && !blnGrip) return;
    this.drag(objEvent, elmBlock.dataset.id, null);
  }

  /** Follows the pointer and puts the element where it is let go. `strNew` is the kind of an element from the list. */
  drag(objStart, strId, strNew) {
    const [dblX, dblY] = [objStart.clientX, objStart.clientY];
    let elmGhost = null;
    let intTo = null;
    const move = (objEvent) => {
      if (!elmGhost) {
        if (Math.hypot(objEvent.clientX - dblX, objEvent.clientY - dblY) < FAR) return;
        this.moved = true;
        const dicKind = this.draft.elements[strNew || this.draft.page.blocks.find((dicOne) => dicOne.id === strId)?.kind];
        elmGhost = make("div", { class: "ghost" }, icon(dicKind.icon), make("span", {}, dicKind.title));
        document.body.append(elmGhost);
        document.body.classList.add("dragging");
        this.view.blocks.get(strId)?.elmBlock.classList.add("dragged");
        getSelection().removeAllRanges();
      }
      objEvent.preventDefault();
      elmGhost.style.translate = `${objEvent.clientX + 12}px ${objEvent.clientY + 12}px`;
      intTo = this.aim(objEvent.clientX, objEvent.clientY);
    };
    const end = (objEvent) => {
      removeEventListener("pointermove", move);
      removeEventListener("pointerup", end);
      removeEventListener("pointercancel", end);
      removeEventListener("keydown", stop, true);
      elmGhost?.remove();
      this.elmMark?.remove();
      this.elmMark = null;
      document.body.classList.remove("dragging");
      this.view.blocks.get(strId)?.elmBlock.classList.remove("dragged");
      if (!elmGhost || intTo === null || objEvent.type !== "pointerup") return;
      if (strNew) this.draft.add(strNew, intTo);
      else {
        this.draft.move(strId, intTo);
        this.draft.choose(strId, "canvas");
      }
    };
    const stop = (objEvent) => {
      if (objEvent.key === "Escape") end(objEvent);
    };
    addEventListener("pointermove", move);
    addEventListener("pointerup", end);
    addEventListener("pointercancel", end);
    addEventListener("keydown", stop, true);
  }

  /** Finds the place under the pointer and shows it with a line. Gives null outside the page. */
  aim(dblX, dblY) {
    const objStage = this.host.getBoundingClientRect();
    this.elmMark?.remove();
    if (dblX < objStage.left || dblX > objStage.right || dblY < objStage.top || dblY > objStage.bottom) return null;
    // Near the upper or lower end the page rolls on.
    if (dblY < objStage.top + EDGE) this.roll.scrollTop -= (objStage.top + EDGE - dblY) / 4;
    if (dblY > objStage.bottom - EDGE) this.roll.scrollTop += (dblY - objStage.bottom + EDGE) / 4;
    const lstRects = [...this.view.blocks.values()].map(({ elmBlock }) => elmBlock.getBoundingClientRect());
    if (!lstRects.length) return 0;
    const far = (objRect) => Math.hypot(Math.max(objRect.left - dblX, 0, dblX - objRect.right), Math.max(objRect.top - dblY, 0, dblY - objRect.bottom));
    const intNear = lstRects.reduce((intBest, objRect, intAt) => (far(objRect) < far(lstRects[intBest]) ? intAt : intBest), 0);
    const objNear = lstRects[intNear];
    // Beside another element it is about left and right, otherwise about above and below.
    const blnBeside = lstRects.some((objRect, intAt) => intAt !== intNear && Math.abs(objRect.top - objNear.top) < 8);
    const blnAfter = blnBeside ? dblX > objNear.left + objNear.width / 2 : dblY > objNear.top + objNear.height / 2;
    const elmMark = make("div", { class: "mark" });
    const [dblLeft, dblTop] = [objNear.left - objStage.left, objNear.top - objStage.top];
    Object.assign(
      elmMark.style,
      blnBeside
        ? { left: `${dblLeft + (blnAfter ? objNear.width + 7 : -11)}px`, top: `${dblTop}px`, width: "4px", height: `${objNear.height}px` }
        : { left: `${Math.max(4, dblLeft)}px`, top: `${dblTop + (blnAfter ? objNear.height + 6 : -10)}px`, width: `${objNear.width}px`, height: "4px" },
    );
    this.root.append(elmMark);
    this.elmMark = elmMark;
    return intNear + (blnAfter ? 1 : 0);
  }

  /** Makes an element wider or narrower, in twelfths of the page. */
  stretch(objStart, dicBlock, elmBlock) {
    objStart.preventDefault();
    objStart.stopPropagation();
    this.moved = true;
    const dblColumn = this.view.elmMain.clientWidth / 12;
    const dblLeft = elmBlock.getBoundingClientRect().left;
    const move = (objEvent) => {
      const intWide = Math.min(12, Math.max(2, Math.round((objEvent.clientX - dblLeft) / dblColumn)));
      if (intWide === dicBlock.wide) return;
      this.draft.change(`${dicBlock.id} wide`, () => (dicBlock.wide = intWide), { strTell: "block", varMore: dicBlock.id });
    };
    const end = () => {
      removeEventListener("pointermove", move);
      removeEventListener("pointerup", end);
      removeEventListener("pointercancel", end);
      this.draft.tell("choice", "canvas");
    };
    addEventListener("pointermove", move);
    addEventListener("pointerup", end);
    addEventListener("pointercancel", end);
  }
}
