/* Draws a page of the website from its design. Visitors and the page maker both use it, so both see the same. */

import { icon, make } from "/site/dom.js";
import { mood, sky } from "/site/sky.js";
import { NAMES, choose, chosen, shown } from "/site/speech.js";
import { CONTENT } from "/site/home/content.js";
import { format, put } from "/site/home/format.js";
import { LIVE } from "/site/home/live.js";

const ELEMENTS = { ...CONTENT, ...LIVE };
const DAY = 86400;

export class View {
  /** `dicSite` is what the server wrote into the page. With `blnEdit` nothing leads anywhere, because a click selects. */
  constructor(dicSite, { blnEdit = false } = {}) {
    this.site = dicSite;
    this.edit = blnEdit;
    this.values = dicSite.values || {};
    this.blocks = new Map();
  }

  /* What the elements work with */

  /** A text of the design. The words that came with the app are shown in the language of the visitor. */
  say(strText) {
    return this.site.own ? strText : shown(strText);
  }

  /** An element with one text of the design, or nothing when there is none. `strField` lets the page maker edit it in place. */
  words(strTag, dicLook, strText, strField = "") {
    if (!strText && !(this.edit && strField)) return null;
    return put(strTag, { ...dicLook, ...(this.edit && strField && { "data-field": strField }) }, this.say(strText || ""));
  }

  /** A longer text with its formatting. */
  text(strText, strField = "") {
    if (!strText) return null;
    return put("div", { class: "prose", ...(this.edit && strField && { "data-text": strField }) }, ...format(this.say(strText), (elmLink, strLink) => this.follow(elmLink, strLink)));
  }

  /** The title of an element. */
  title(dicWith) {
    return this.words("h2", {}, dicWith.title, "title");
  }

  /** Lets an element lead somewhere. Another website opens beside this one. */
  follow(elmLink, strLink) {
    if (!strLink) return elmLink;
    if (this.edit) elmLink.setAttribute("role", "link");
    else if (/^(https?|mailto|steam|discord|tel):|^[/#]/i.test(strLink)) elmLink.setAttribute("href", strLink);
    if (/^https?:/i.test(strLink) && !this.edit) {
      elmLink.setAttribute("target", "_blank");
      elmLink.setAttribute("rel", "noopener noreferrer");
    }
    return elmLink;
  }

  /** A button that leads somewhere. */
  button(strText, strLink, strLook = "", strField = "") {
    return strText || (this.edit && strField && strLink) ? this.follow(this.words("a", { class: `go ${strLook}` }, strText, strField), strLink) : null;
  }

  /** An uploaded picture. */
  picture(strName, strAbout = "", dicLook = {}) {
    return strName ? put("img", { src: `/media/${strName}`, alt: this.say(strAbout), loading: "lazy", decoding: "async", ...dicLook }) : null;
  }

  /** The landscape of the app or another one, in the light that fits the server and the time of day. */
  landscape(strWhich = "") {
    const dicStatus = Object.values(this.values).find((varOne) => varOne?.state);
    const elmSky = sky(mood({ state: dicStatus?.state || "running", asleep: dicStatus?.asleep }), dicStatus?.players || 0, strWhich || this.site.landscape);
    elmSky.setAttribute("class", "sky");
    return elmSky;
  }

  /** A video that plays by itself without a sound, as a background. */
  film(strName) {
    const elmFilm = make("video", { class: "film", src: `/media/${strName}`, loop: true, playsinline: true, autoplay: true, "aria-hidden": "true" });
    elmFilm.muted = true;
    return elmFilm;
  }

  /* The page */

  /** Everything on the page: what lies behind it, and the page itself. */
  draw() {
    this.elmBehind = this.behind();
    this.elmWeb = make("div", { class: "web", "data-surface": this.site.look.surface, "data-top": this.site.top.kind });
    this.elmMain = make("main", { id: "main", tabindex: "-1" });
    if (this.site.page) this.fill();
    else this.elmMain.append(this.nothing());
    this.elmWeb.append(...[this.top(), this.elmMain, this.foot()].filter(Boolean));
    return [this.elmBehind, this.elmWeb];
  }

  /** What lies behind the whole page. */
  behind() {
    const { back: strBack, picture: strPicture, film: strFilm } = this.site.look;
    const elmBack = make("div", { class: "behind", "data-back": strBack, "aria-hidden": "true" });
    if (strBack === "landscape") elmBack.append(this.landscape());
    else if (strBack === "picture" && strPicture) elmBack.append(this.picture(strPicture, "", { loading: "eager" }));
    else if (strBack === "video" && strFilm) elmBack.append(this.film(strFilm));
    return elmBack;
  }

  /** Name, pages and controls at the top. */
  top() {
    const dicTop = this.site.top;
    if (dicTop.kind === "none") return null;
    const strHere = this.site.page?.slug;
    const lstPages = this.site.menu.map((dicOne) => {
      const elmLink = this.follow(this.words("a", { "data-slug": dicOne.slug }, dicOne.title), dicOne.slug ? `/page/${dicOne.slug}` : "/");
      if (dicOne.slug === strHere) elmLink.setAttribute("aria-current", "page");
      return elmLink;
    });
    const elmName = this.follow(make("a", { class: "name" }, make("img", { src: this.site.logo, alt: "", width: 32, height: 32 }), put("strong", {}, this.site.name)), "/");
    const elmMenu = lstPages.length > 1 ? put("nav", { "aria-label": "Pages" }, ...lstPages) : null;
    const elmTools = make("div", { class: "tools" }, dicTop.languages ? this.languages() : null, dicTop.looks && this.site.look.mode === "system" ? this.lights() : null, dicTop.control ? this.follow(make("a", { class: "plain", title: this.site.guest ? "Control panel" : "Sign in", "aria-label": this.site.guest ? "Control panel" : "Sign in" }, icon(this.site.guest ? "gauge" : "user")), "/control") : null, this.button(dicTop.button, dicTop.link, "main"));
    const elmTop = make("header", { class: "web-top" }, elmName, elmMenu, elmTools);
    if (elmMenu) {
      const elmMore = make("button", { type: "button", class: "plain menu", "aria-label": "Pages", "aria-expanded": "false" }, icon("menu"));
      elmMore.addEventListener("click", () => elmMore.setAttribute("aria-expanded", String(elmTop.classList.toggle("open"))));
      elmTools.append(elmMore);
    }
    return elmTop;
  }

  /** The list of languages, behind a small globe. */
  languages() {
    const lstOptions = [make("option", { value: "" }, "Browser language"), ...Object.entries(NAMES).map(([strCode, strName]) => put("option", { value: strCode, lang: strCode }, strName))];
    const elmList = make("select", { "aria-label": "Language", disabled: this.edit }, ...lstOptions);
    elmList.value = chosen();
    elmList.addEventListener("change", () => {
      choose(elmList.value);
      location.reload();
    });
    return make("label", { class: "plain", title: "Language" }, icon("globe"), elmList);
  }

  /** Changes between light and dark. */
  lights() {
    const elmLights = make("button", { type: "button", class: "plain", title: "Light or dark", "aria-label": "Light or dark", disabled: this.edit }, icon("sun-moon"));
    elmLights.addEventListener("click", () => {
      const elmRoot = document.documentElement;
      const blnDark = (elmRoot.dataset.look || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")) === "dark";
      elmRoot.dataset.look = blnDark ? "light" : "dark";
      try {
        localStorage.setItem("look", elmRoot.dataset.look);
      } catch {
        // It still counts for this page.
      }
    });
    return elmLights;
  }

  /** The end of every page. */
  foot() {
    const { text: strText, links: lstLinks } = this.site.foot;
    if (!strText && !lstLinks.length) return null;
    return put("footer", {}, this.text(strText), lstLinks.length ? put("nav", { "aria-label": "Links" }, ...lstLinks.map((dicOne) => this.follow(this.words("a", {}, dicOne.title || dicOne.link), dicOne.link))) : null);
  }

  /** A page that is not there, or not for this visitor. */
  nothing() {
    const blnLocked = this.site.locked;
    return make(
      "section",
      { class: "nothing" },
      icon(blnLocked ? "lock" : "search"),
      make("h1", {}, blnLocked ? (this.site.guest ? "This page is not for your role" : "This page is for members") : "This page does not exist"),
      this.follow(make("a", { class: "go main" }, blnLocked && !this.site.guest ? "Sign in" : "Home"), blnLocked && !this.site.guest ? "/control" : "/"),
    );
  }

  /** Puts every element on the page. */
  fill() {
    const setKinds = new Set();
    this.blocks.clear();
    this.elmMain.replaceChildren(
      ...this.site.page.blocks.map((dicBlock) => {
        const elmBlock = make("section", { class: "block", "data-id": dicBlock.id });
        // A link such as #join leads to the first element of that kind.
        if (!setKinds.has(dicBlock.kind)) elmBlock.id = dicBlock.kind;
        setKinds.add(dicBlock.kind);
        this.blocks.set(dicBlock.id, { dicBlock, elmBlock, strShown: "" });
        this.place(dicBlock, elmBlock);
        return elmBlock;
      }),
    );
  }

  /** Gives an element its size and its content. */
  place(dicBlock, elmBlock) {
    elmBlock.dataset.kind = dicBlock.kind;
    elmBlock.dataset.back = dicBlock.back;
    elmBlock.dataset.wide = dicBlock.wide > 8 ? "all" : dicBlock.wide > 4 ? "half" : "third";
    elmBlock.toggleAttribute("data-half", dicBlock.half);
    elmBlock.toggleAttribute("data-full", dicBlock.with.full === true && dicBlock.wide === 12);
    elmBlock.dataset.off = dicBlock.off;
    elmBlock.style.setProperty("--span", dicBlock.wide);
    const objKept = this.blocks.get(dicBlock.id);
    if (objKept) Object.assign(objKept, { dicBlock, strShown: JSON.stringify(this.values[dicBlock.id] ?? null) });
    const lstInside = [ELEMENTS[dicBlock.kind]?.(dicBlock.with, this, this.values[dicBlock.id])].flat(2).filter(Boolean);
    elmBlock.replaceChildren(...lstInside);
    // An element with nothing to show takes no room. In the page maker it stays, so it can be filled.
    elmBlock.hidden = !lstInside.length && !this.edit;
  }

  /** Shows new live values, and touches only the elements whose value is another one. */
  update(dicValues) {
    this.values = dicValues;
    for (const [strId, objKept] of this.blocks) {
      if (strId in dicValues && JSON.stringify(dicValues[strId]) !== objKept.strShown) this.place(objKept.dicBlock, objKept.elmBlock);
    }
  }

  /** Moves everything that counts seconds. */
  tick() {
    for (const elmClock of this.elmWeb.querySelectorAll("[data-until]")) {
      const dblLeft = Math.max(0, Number(elmClock.dataset.until) - Date.now() / 1000);
      const lstParts = [Math.floor(dblLeft / DAY), Math.floor((dblLeft % DAY) / 3600), Math.floor((dblLeft % 3600) / 60), Math.floor(dblLeft % 60)];
      elmClock.querySelectorAll("strong").forEach((elmPart, intAt) => (elmPart.textContent = String(lstParts[intAt]).padStart(intAt ? 2 : 1, "0")));
      elmClock.classList.toggle("over", !dblLeft);
    }
  }
}
