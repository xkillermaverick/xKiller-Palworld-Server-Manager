/* The panel beside the page: elements to add, the chosen element, the pages, and the whole website. */

import { button, choice, icon, make, open, picture, say, sure, tabs } from "/site/dom.js";
import { get, save as saveFile } from "/site/link.js";
import { shown } from "/site/speech.js";
import { ago } from "/site/words.js";
import { fresh, twin } from "/site/maker/draft.js";
import { amount, entries, flip, leads, media, moment, named, pickOne, several, sign, typing, webAddress, writing } from "/site/maker/fields.js";
import { unpack } from "/site/maker/files.js";

const TABS = [["add", "Add"], ["element", "Element"], ["page", "Pages"], ["site", "Design"]];
const WIDTHS = [[3, "1/4"], [4, "1/3"], [6, "1/2"], [8, "2/3"], [12, "Full"]];
const BACKS = [["plain", "None"], ["card", "Card"], ["tint", "Tint"], ["accent", "Color"]];
const PLACES = [["", "Everywhere"], ["phone", "Computers only"], ["computer", "Phones only"]];
const MODES = [["system", "Automatic"], ["light", "Light"], ["dark", "Dark"]];
const FONTS = [["inter", "Inter"], ["system", "System"], ["round", "Rounded"], ["serif", "Serif"], ["narrow", "Narrow"], ["mono", "Typewriter"]];
const LOADERS = [["orbit", "Orbit"], ["ring", "Ring"], ["pulse", "Pulse"], ["bar", "Bar"], ["sphere", "Sphere"], ["none", "None"]];

export class Panel {
  constructor(elmPanel, objDraft, objCanvas) {
    this.draft = objDraft;
    this.canvas = objCanvas;
    this.tab = "add";
    this.elmTabs = make("div");
    this.elmBody = make("div", { class: "panel-body" });
    elmPanel.append(this.elmTabs, this.elmBody);
    this.open("add");
  }

  open(strTab) {
    const blnSame = strTab === this.tab;
    const intAt = this.elmBody.scrollTop;
    this.tab = strTab;
    this.elmTabs.replaceChildren(tabs(TABS, strTab, (strNew) => this.open(strNew)));
    this.elmBody.replaceChildren(...{ add: () => this.adding(), element: () => this.element(), page: () => this.pages(), site: () => this.site() }[strTab]().filter(Boolean));
    this.elmBody.scrollTop = blnSame ? intAt : 0;
  }

  /** Draws the open tab again, for example after a step back. */
  again() {
    this.open(this.tab);
  }

  /* Add */

  adding() {
    const lstGroups = ["Palworld", "Content"].map((strGroup) => {
      const lstKinds = this.draft.all.elements.filter((dicOne) => dicOne.group === strGroup);
      return make(
        "section",
        {},
        make("h3", {}, strGroup),
        make(
          "div",
          { class: "kinds" },
          ...lstKinds.map((dicOne) => {
            const elmKind = make("button", { type: "button", class: "kind" }, icon(dicOne.icon), make("span", {}, dicOne.title));
            elmKind.addEventListener("click", () => this.canvas.moved || this.draft.add(dicOne.id));
            elmKind.addEventListener("pointerdown", (objEvent) => {
              this.canvas.moved = false;
              if (objEvent.pointerType === "mouse" && !objEvent.button) this.canvas.drag(objEvent, "", dicOne.id);
            });
            return elmKind;
          }),
        ),
      );
    });
    return lstGroups;
  }

  /* The chosen element */

  /** Changes one thing about the chosen element. */
  set(strWhat, fncDo, blnWords = false) {
    const strId = this.draft.chosen;
    this.draft.change(`${strId} ${strWhat}`, () => fncDo(this.draft.block), { strTell: "block", varMore: strId, blnWords });
  }

  /** The control that fits a field. `changed` gets the new value and if it is something people read. */
  control(dicField, dicIn, changed, strWay = "") {
    const varValue = dicIn[dicField.id];
    const { title: strTitle, kind: strKind } = dicField;
    // Until somebody writes, the words are those of the app. They are shown here as visitors read them.
    const say_ = (strText) => (this.draft.design.own ? strText : shown(strText));
    switch (strKind) {
      case "line":
        return typing(strTitle, say_(varValue), (strNew) => changed(strNew, true), { maxlength: 300 });
      case "text":
        return writing(strTitle, say_(varValue), (strNew) => changed(strNew, true), strWay + dicField.id);
      case "number":
        return amount(strTitle, varValue, dicField.range, changed);
      case "switch":
        return flip(strTitle, varValue, changed);
      case "choice":
        return pickOne(strTitle, varValue, dicField.choices, changed);
      case "picture":
        return media(this.draft, strTitle, varValue, "picture", changed);
      case "file":
        return media(this.draft, strTitle, varValue, dicField.id === "film" ? "video" : "", changed);
      case "address":
        return webAddress(strTitle, varValue, changed);
      case "link":
        return leads(this.draft, strTitle, varValue, changed);
      case "when":
        return moment(strTitle, varValue, changed);
      case "icon":
        return sign(this.draft, strTitle, varValue, changed);
      case "keys":
        return several(strTitle, varValue, dicField.choices.length ? dicField.choices : this.draft.all.settings, changed);
      default:
        return entries(this.draft, dicField, varValue, (fncDo = () => {}, strWhat = "", blnWords = false) => this.set(`${dicField.id} ${strWhat || fresh()}`, fncDo, blnWords), (...lstMore) => this.control(...lstMore));
    }
  }

  element() {
    const dicBlock = this.draft.block;
    if (!dicBlock) return [make("p", { class: "soft none" }, "Click an element on the page.")];
    const dicKind = this.draft.elements[dicBlock.kind];
    const lstFields = dicKind.fields.map((dicField) =>
      this.control(dicField, dicBlock.with, (varNew, blnWords = false) => {
        this.set(dicField.id, (dicOne) => (dicOne.with[dicField.id] = varNew), blnWords);
        if (dicField.kind === "choice") this.dress(dicBlock);
      }),
    );
    dicKind.fields.forEach((dicField, intAt) => (lstFields[intAt].dataset.of = dicField.id));
    const elmFields = make("div", { class: "fields" }, ...lstFields);
    this.elmFields = elmFields;
    this.dress(dicBlock);
    const lstWidths = WIDTHS.map(([intOne, strWords]) => [String(intOne), strWords]);
    return [
      make("h3", { class: "kind-name" }, icon(dicKind.icon), make("span", {}, dicKind.title)),
      elmFields,
      make("h3", {}, "Layout"),
      make(
        "div",
        { class: "fields" },
        named("Width", tabs(lstWidths, String(dicBlock.wide), (strNew) => this.set("wide", (dicOne) => (dicOne.wide = Number(strNew))))),
        dicBlock.kind === "banner" ? null : pickOne("Surface", dicBlock.back, BACKS, (strNew) => this.set("back", (dicOne) => (dicOne.back = strNew))),
        pickOne("Shown on", dicBlock.off, PLACES, (strNew) => this.set("off", (dicOne) => (dicOne.off = strNew))),
        dicBlock.off !== "phone" && dicBlock.wide < 12 ? flip("Half width on phones", dicBlock.half, (blnNew) => this.set("half", (dicOne) => (dicOne.half = blnNew))) : null,
        this.who("Visible to", dicBlock.who, (strNew) => this.set("who", (dicOne) => (dicOne.who = strNew))),
      ),
    ];
  }

  /** Hides what does not count right now, such as the picture of a banner that shows the landscape. */
  dress(dicBlock) {
    if (dicBlock.kind !== "banner") return;
    for (const [strField, strNeeds] of [["land", "landscape"], ["picture", "picture"], ["film", "video"]]) {
      const elmField = this.elmFields.querySelector(`[data-of="${strField}"]`);
      if (elmField) elmField.hidden = dicBlock.with.back !== strNeeds;
    }
  }

  /** Who gets to see something. */
  who(strTitle, strValue, changed) {
    return named(strTitle, choice([["all", "Everybody"], ["members", "Signed-in people"], ...this.draft.all.roles.map((dicOne) => [dicOne.id, dicOne.title])], strValue, strTitle, changed));
  }

  /* The pages */

  pages() {
    const { design: dicDesign, page: dicPage } = this.draft;
    const blnFirst = dicPage === dicDesign.pages[0];
    const own = (strText) => (dicDesign.own ? strText : shown(strText));
    const change = (strWhat, fncDo, blnWords = false) => this.draft.change(`page ${strWhat}`, fncDo, { strTell: "frame", blnWords });
    const move = (intAt, intBy) => {
      this.draft.change("pages", () => {
        const [dicOne] = dicDesign.pages.splice(intAt, 1);
        dicDesign.pages.splice(intAt + intBy, 0, dicOne);
        this.slugs();
      });
      this.again();
    };
    const lstRows = dicDesign.pages.map((dicOne, intAt) => {
      const elmOpen = make("button", { type: "button", class: "open", "aria-current": dicOne === dicPage ? "page" : null }, icon(intAt ? (dicOne.who === "all" ? "file-text" : "lock") : "house"), make("span", { translate: "no" }, own(dicOne.title)));
      elmOpen.addEventListener("click", () => this.draft.open(dicOne.slug));
      return make("div", { class: "page-row" }, elmOpen, intAt ? picture("arrow-up", "Up", () => move(intAt, -1)) : null, intAt < dicDesign.pages.length - 1 ? picture("arrow-down", "Down", () => move(intAt, 1)) : null);
    });
    const add = (dicNew) => {
      this.draft.change("pages", () => {
        dicDesign.pages.push(dicNew);
        this.slugs();
      });
      this.draft.open(dicNew.slug);
    };
    const remove = async () => {
      if (!(await sure(`Delete “${own(dicPage.title)}”?`, "Everything on it is deleted too.", "Delete", true))) return;
      this.draft.change("pages", () => {
        dicDesign.pages.splice(dicDesign.pages.indexOf(dicPage), 1);
        this.slugs();
      });
      this.draft.open("");
    };
    return [
      make("div", { class: "page-list" }, ...lstRows),
      button("Add page", () => add({ id: fresh(), slug: "", title: shown("New page"), about: "", who: "all", menu: true, blocks: [] }), "add", "plus"),
      make("h3", {}, "This page"),
      make(
        "div",
        { class: "fields" },
        typing("Title", own(dicPage.title), (strNew) => change("title", () => (dicPage.title = strNew || shown("Page")), true), { maxlength: 80 }),
        blnFirst ? null : typing("Address", dicPage.slug, (strNew) => change("slug", () => {
          dicPage.slug = this.free(strNew, dicPage);
          this.draft.slug = dicPage.slug;
        }), { maxlength: 60, spellcheck: "false" }),
        typing("Description for search engines", own(dicPage.about), (strNew) => change("about", () => (dicPage.about = strNew), true), { maxlength: 300 }),
        this.who("Visible to", dicPage.who, (strNew) => change("who", () => (dicPage.who = strNew))),
        flip("In the menu", dicPage.menu, (blnNew) => change("menu", () => (dicPage.menu = blnNew))),
        make("div", { class: "row" }, button("Duplicate", () => add({ ...twin(dicPage), id: fresh(), slug: "", title: `${own(dicPage.title)} 2` })), dicDesign.pages.length > 1 ? button("Delete", remove) : null),
      ),
    ];
  }

  /** An address that no other page has. Core works it out again when it is saved, by the same rule. */
  free(strWanted, dicPage) {
    const strPlain = strWanted.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60) || "page";
    const setTaken = new Set(["", "api", "control", "site", "page", "icons", "images", "languages", "plug-ins", "media", ...this.draft.design.pages.filter((dicOne) => dicOne !== dicPage).map((dicOne) => dicOne.slug)]);
    let [strSlug, intNumber] = [strPlain, 1];
    while (setTaken.has(strSlug)) strSlug = `${strPlain}-${(intNumber += 1)}`;
    return strSlug;
  }

  /** The first page is the start of the website and has no address of its own. Every other one needs one. */
  slugs() {
    const dicOpen = this.draft.page;
    this.draft.design.pages.forEach((dicOne, intAt) => {
      if (intAt === 0) dicOne.slug = "";
      else if (!dicOne.slug) dicOne.slug = this.free(dicOne.title, dicOne);
    });
    this.draft.slug = dicOpen.slug;
  }

  /* The whole website */

  site() {
    const { design: dicDesign, all: dicAll } = this.draft;
    const { look: dicLook, top: dicTop, foot: dicFoot, loader: dicLoader } = dicDesign;
    const own = (strText) => (dicDesign.own ? strText : shown(strText));
    const look = (strWhat) => (varNew) => this.draft.change(`look ${strWhat}`, () => (dicLook[strWhat] = varNew), { strTell: "look" });
    const frame = (dicPart, strWhat, blnWords = false) => (varNew) => this.draft.change(`frame ${strWhat}`, () => (dicPart[strWhat] = varNew), { strTell: "frame", blnWords });
    const load = (strWhat) => (varNew) => {
      this.draft.change(`loader ${strWhat}`, () => (dicLoader[strWhat] = varNew), { strTell: "nothing", blnWords: strWhat === "text" });
      this.play();
    };
    const fold = (strTitle, strIcon, ...lstInside) => {
      const elmFold = make("details", { class: "part", open: this.unfolded === strTitle, name: "part" }, make("summary", {}, icon(strIcon), make("span", {}, strTitle), icon("chevron-right")), make("div", { class: "fields" }, ...lstInside));
      elmFold.addEventListener("toggle", () => {
        if (elmFold.open) this.unfolded = strTitle;
        else if (this.unfolded === strTitle) this.unfolded = "";
      });
      return elmFold;
    };
    const backs = (strNew) => {
      look("back")(strNew);
      this.again();
    };
    const blnBack = dicLook.back === "picture" || dicLook.back === "video";
    const elmStyle = make("textarea", { class: "field code", rows: 10, spellcheck: "false", "aria-label": "CSS", placeholder: ".banner h1 { letter-spacing: 0.02em; }", value: dicDesign.style });
    elmStyle.addEventListener("input", () => this.draft.change("style", () => (dicDesign.style = elmStyle.value), { strTell: "look" }));
    return [
      button("Ready-made designs", () => this.ready(), "add", "layout-template"),
      fold(
        "Colors",
        "palette",
        named("Theme", choice([["", "Same as the app"], ["none", "Standard"], ...dicAll.themes], dicLook.theme, "Theme", look("theme"))),
        this.accent(dicLook.accent, look("accent")),
        pickOne("Appearance", dicLook.mode, MODES, look("mode")),
      ),
      fold("Text", "type", named("Font", choice(FONTS, dicLook.font, "Font", look("font"))), named("Headings", choice(FONTS, dicLook.heads, "Headings", look("heads"))), amount("Size", dicLook.size, [85, 130], look("size"), "%")),
      fold(
        "Layout",
        "layout-grid",
        amount("Page width", dicLook.wide, [640, 1800], look("wide"), " px", 20),
        pickOne("Spacing", dicLook.space, [["tight", "Tight"], ["normal", "Normal"], ["wide", "Wide"]], look("space")),
        amount("Corners", dicLook.round, [0, 36], look("round"), " px"),
        pickOne("Cards", dicLook.surface, [["solid", "Solid"], ["glass", "Glass"], ["line", "Outline"], ["flat", "Flat"]], look("surface")),
        pickOne("Shadow", dicLook.shadow, [["none", "None"], ["soft", "Soft"], ["deep", "Deep"]], look("shadow")),
        flip("Animations", dicLook.motion, look("motion")),
      ),
      fold(
        "Background",
        "image",
        pickOne("Background", dicLook.back, [["plain", "Plain"], ["gradient", "Gradient"], ["landscape", "Landscape"], ["picture", "Picture"], ["video", "Video"]], backs),
        dicLook.back === "picture" ? media(this.draft, "Picture", dicLook.picture, "picture", look("picture")) : null,
        dicLook.back === "video" ? media(this.draft, "Video", dicLook.film, "video", look("film")) : null,
        blnBack || dicLook.back === "landscape" ? amount("Cover", dicLook.dim, [0, 90], look("dim"), "%") : null,
      ),
      fold(
        "Header",
        "panels-top-left",
        typing("Name", dicTop.name, frame(dicTop, "name"), { maxlength: 60, placeholder: dicAll.name }),
        media(this.draft, "Logo", dicTop.logo, "picture", frame(dicTop, "logo")),
        media(this.draft, "Browser tab icon", dicTop.tab, "picture", frame(dicTop, "tab")),
        pickOne("Style", dicTop.kind, [["bar", "Bar"], ["center", "Centered"], ["clear", "Clear"], ["none", "None"]], frame(dicTop, "kind")),
        typing("Button", own(dicTop.button), frame(dicTop, "button", true), { maxlength: 40 }),
        leads(this.draft, "Link to", dicTop.link, frame(dicTop, "link")),
        flip("Light or dark", dicTop.looks, frame(dicTop, "looks")),
        flip("Languages", dicTop.languages, frame(dicTop, "languages")),
        flip("Sign in", dicTop.control, frame(dicTop, "control")),
      ),
      fold("Footer", "separator-horizontal", writing("Text", own(dicFoot.text), frame(dicFoot, "text", true)), entries(this.draft, { id: "links", title: "Links", fields: [{ id: "title", title: "Text", kind: "line", usual: "" }, { id: "link", title: "Link to", kind: "link", usual: "" }] }, dicFoot.links, (fncDo = () => {}, strWhat = "", blnWords = false) => this.draft.change(`foot ${strWhat || fresh()}`, fncDo, { strTell: "frame", blnWords }), (...lstMore) => this.control(...lstMore))),
      fold("Loading screen", "refresh-cw", pickOne("Animation", dicLoader.kind, LOADERS, load("kind")), ...(dicAll.loading ? [make("p", { class: "soft" }, "It says xKiller Clan. With a commercial license, it shows your own logo and text.")] : [flip("Logo", dicLoader.logo, load("logo")), typing("Text", own(dicLoader.text), load("text"), { maxlength: 80 })]), button("Preview", () => this.play(), "", "play")),
      fold(
        "Advanced",
        "settings-2",
        flip("Show in search engines", dicDesign.found, (blnNew) => this.draft.change("found", () => (dicDesign.found = blnNew), { strTell: "nothing" })),
        named("CSS", elmStyle),
        make("div", { class: "row" }, button("Export", async () => {
          await this.draft.save();
          saveFile("/api/design/packed");
        }, "", "download"), button("Import", () => unpack(this.draft), "", "upload")),
        make("div", { class: "row" }, button("Versions", () => this.versions(), "", "history"), button("Discard draft", async () => {
          if (await sure("Discard the draft?", "The editor goes back to what visitors see.", "Discard", true)) await this.draft.drop();
        })),
      ),
    ];
  }

  /** The accent colors of the app, and any other. */
  accent(strValue, changed) {
    const elmAll = make("div", { class: "colors", role: "radiogroup", "aria-label": "Accent color" });
    const draw = (strNow) => {
      const pick = (strNew) => {
        changed(strNew);
        draw(strNew);
      };
      const blnOwn = strNow.startsWith("#");
      const elmOwn = make("input", { type: "color", title: "Other color", "aria-label": "Other color", value: blnOwn ? strNow : "#8a8f98" });
      elmOwn.addEventListener("input", () => changed(elmOwn.value));
      elmOwn.addEventListener("change", () => pick(elmOwn.value));
      elmAll.replaceChildren(
        ...[["", "Same as the theme", ""], ...this.draft.all.accents].map(([strId, strName, strColor]) => {
          const elmColor = make("button", { type: "button", role: "radio", title: strName, "aria-label": strName, "aria-checked": String(strId === strNow) }, strColor ? null : icon("palette"));
          if (strColor) elmColor.style.background = strColor;
          elmColor.addEventListener("click", () => pick(strId));
          return elmColor;
        }),
        make("label", { class: blnOwn ? "own chosen" : "own" }, elmOwn, icon("plus")),
      );
    };
    draw(strValue);
    return named("Accent color", elmAll);
  }

  /** Shows the loading screen over the page for a moment. */
  play() {
    clearTimeout(this.playing);
    const { loader: dicLoader, top: dicTop, own: blnOwn } = this.draft.design;
    this.canvas.root.querySelector(".loader")?.remove();
    if (dicLoader.kind === "none") return;
    const strClan = this.draft.all.loading;
    const strLogo = strClan ? "/images/loading.png" : dicTop.logo ? `/media/${dicTop.logo}` : "/images/mark.png";
    const elmLogo = strClan || dicLoader.logo ? make("img", { src: strLogo, alt: "" }) : null;
    const strText = strClan || dicLoader.text;
    const elmLoader = make("div", { class: "loader", "data-kind": dicLoader.kind }, make("div", { class: "turn" }, make("i"), make("i"), make("i"), elmLogo), strText ? make("p", blnOwn || strClan ? { translate: "no" } : {}, strText) : null);
    elmLoader.style.position = "absolute";
    this.canvas.root.append(elmLoader);
    this.playing = setTimeout(() => elmLoader.remove(), 2800);
  }

  /** Ready-made websites, each with a small picture of its first page. */
  async ready() {
    const lstAll = await Promise.all(
      this.draft.all.starts.map(async ({ id: strId, title: strTitle }) => {
        const dicDesign = await get(`/api/design/start?id=${strId}`);
        return { strTitle, dicDesign, elmSmall: await this.canvas.small(dicDesign) };
      }),
    );
    const dicNew = await open("Ready-made designs", (close) => [
      make("p", { class: "soft" }, "Replaces all pages. You can undo it."),
      make("div", { class: "ready" }, ...lstAll.map(({ strTitle, dicDesign, elmSmall }) => make("button", { type: "button", onclick: () => close(dicDesign) }, make("span", { class: "frame" }, elmSmall), make("span", {}, strTitle)))),
      make("div", { class: "foot" }, button("Cancel", () => close())),
    ]);
    if (!dicNew) return;
    const { top: dicTop, found: blnFound } = this.draft.design;
    // Name and logo belong to the server and not to the design.
    Object.assign(dicNew.top, { name: dicTop.name, logo: dicTop.logo, tab: dicTop.tab });
    dicNew.found = blnFound;
    this.draft.replace(dicNew);
    this.canvas.roll.scrollTop = 0;
  }

  /** Earlier versions of the website. */
  async versions() {
    const { versions: lstVersions } = await get("/api/design/about");
    if (!lstVersions.length) {
      say("No earlier versions yet.");
      return;
    }
    const strId = await open("Versions", (close) => [
      make("div", { class: "versions" }, ...lstVersions.map((dicOne) => make("div", { class: "line" }, make("div", { class: "words" }, make("span", {}, ago(dicOne.at)), make("small", { class: "soft", translate: "no" }, dicOne.by)), button("Open", () => close(dicOne.id))))),
      make("div", { class: "foot" }, button("Cancel", () => close())),
    ]);
    if (strId) this.draft.replace(await get(`/api/design/version?id=${encodeURIComponent(strId)}`));
  }
}
