/* The elements of the group Content. Each function has the ID of its element in core/site/design/elements.py, gets what
 * somebody chose for it, and gives what belongs on the page. */

import { icon, make } from "/site/dom.js";
import { day } from "/site/words.js";
import { put } from "/site/home/format.js";

/** A list of entries with a title above it. `one` draws each entry. */
function entries(dicWith, objView, strClass, one) {
  const lstRows = (dicWith.rows || []).map((dicRow, intAt) => one(dicRow, `rows.${intAt}.`)).filter(Boolean);
  return [objView.title(dicWith), lstRows.length ? put("div", { class: strClass }, ...lstRows) : hint(objView, "No entries yet.")];
}

/** What an empty element says in the page maker. Visitors never see it. */
export function hint(objView, strText) {
  return objView.edit ? make("p", { class: "hint" }, strText) : null;
}

/** A picture that opens large when somebody clicks it. */
function large(objView, strName, strAbout) {
  const elmOpen = make("button", { type: "button", class: "look", "aria-label": strAbout || "Open picture" }, objView.picture(strName, strAbout));
  elmOpen.addEventListener("click", () => {
    if (objView.edit) return;
    const elmBox = make("dialog", { class: "large", "aria-label": strAbout || "Picture" }, objView.picture(strName, strAbout, { loading: "eager" }), strAbout ? put("p", {}, objView.say(strAbout)) : null);
    elmBox.addEventListener("click", () => elmBox.close());
    elmBox.addEventListener("close", () => elmBox.remove());
    objView.elmWeb.append(elmBox);
    elmBox.showModal();
  });
  return elmOpen;
}

export const CONTENT = {
  banner(dicWith, objView) {
    const elmBanner = make("div", { class: `banner ${dicWith.high}`, "data-align": dicWith.align, "data-on": dicWith.back });
    if (dicWith.back === "landscape") elmBanner.append(objView.landscape(dicWith.land));
    else if (dicWith.back === "picture" && dicWith.picture) elmBanner.append(objView.picture(dicWith.picture, "", { loading: "eager", class: "film" }));
    else if (dicWith.back === "video" && dicWith.film) elmBanner.append(objView.film(dicWith.film));
    // Without a title of its own the banner has the name of the server.
    const elmTitle = dicWith.title ? objView.words("h1", {}, dicWith.title, "title") : put("h1", { ...(objView.edit && { "data-field": "title" }) }, objView.site.name);
    const lstButtons = [objView.button(dicWith.button, dicWith.link, "main", "button"), objView.button(dicWith.button2, dicWith.link2, "", "button2")].filter(Boolean);
    elmBanner.append(put("div", { class: "over" }, elmTitle, objView.text(dicWith.text, "text"), lstButtons.length ? put("div", { class: "row" }, ...lstButtons) : null));
    return elmBanner;
  },

  heading: (dicWith, objView) => put("div", { class: "head", "data-align": dicWith.align }, objView.title(dicWith), objView.text(dicWith.text, "text")),

  text(dicWith, objView) {
    const elmText = objView.text(dicWith.text, "text") || hint(objView, "No text yet.");
    if (elmText) elmText.dataset.align = dicWith.align;
    return elmText;
  },

  picture(dicWith, objView) {
    if (!dicWith.picture) return hint(objView, "No picture yet.");
    const elmPicture = objView.picture(dicWith.picture, dicWith.about || dicWith.caption);
    const elmInside = dicWith.link ? objView.follow(put("a", {}, elmPicture), dicWith.link) : elmPicture;
    return put("figure", { "data-shape": dicWith.shape }, elmInside, objView.words("figcaption", {}, dicWith.caption, dicWith.caption ? "caption" : ""));
  },

  gallery: (dicWith, objView) =>
    entries(dicWith, objView, "gallery", (dicRow, strAt) => dicRow.picture && put("figure", {}, large(objView, dicRow.picture, dicRow.caption), objView.words("figcaption", {}, dicRow.caption, dicRow.caption ? `${strAt}caption` : ""))),

  video(dicWith, objView) {
    const lstFound = [objView.title(dicWith)];
    if (dicWith.film) lstFound.push(make("video", { class: "movie", src: `/media/${dicWith.film}`, controls: true, preload: "metadata", playsinline: true }));
    else if (dicWith.player || (objView.edit && dicWith.address)) {
      // Nothing is asked of the other website before somebody wants to see the film.
      const elmPlay = make("button", { type: "button", class: "movie play", "aria-label": "Play video" }, icon("play"));
      elmPlay.addEventListener("click", () => {
        if (!objView.edit) elmPlay.replaceWith(make("iframe", { class: "movie", src: `${dicWith.player}?autoplay=1`, title: "Video", allow: "autoplay; fullscreen; encrypted-media; picture-in-picture", allowfullscreen: true, referrerpolicy: "strict-origin-when-cross-origin", sandbox: "allow-scripts allow-same-origin allow-presentation allow-popups" }));
      });
      lstFound.push(elmPlay);
    } else lstFound.push(hint(objView, "No link yet."));
    return lstFound;
  },

  buttons(dicWith, objView) {
    const lstButtons = (dicWith.rows || []).map((dicRow, intAt) => objView.button(dicRow.title, dicRow.link, dicRow.main ? "main" : "", `rows.${intAt}.title`)).filter(Boolean);
    return lstButtons.length ? put("div", { class: "row", "data-align": dicWith.align }, ...lstButtons) : hint(objView, "No buttons yet.");
  },

  cards: (dicWith, objView) =>
    entries(dicWith, objView, "cards", (dicRow, strAt) =>
      objView.follow(
        put(dicRow.link ? "a" : "div", { class: "tile-card" }, objView.picture(dicRow.picture, dicRow.title), dicRow.icon && !dicRow.picture ? put("span", { class: "badge" }, icon(dicRow.icon)) : null, objView.words("h3", {}, dicRow.title, `${strAt}title`), objView.text(dicRow.text, `${strAt}text`)),
        dicRow.link,
      ),
    ),

  questions: (dicWith, objView) =>
    entries(dicWith, objView, "folds", (dicRow, strAt) => {
      const elmFold = put("details", {}, put("summary", {}, objView.words("span", {}, dicRow.title, `${strAt}title`), icon("chevron-down")), objView.text(dicRow.text, `${strAt}text`));
      return elmFold;
    }),

  countdown(dicWith, objView) {
    const lstUnits = ["days", "hours", "minutes", "seconds"];
    const elmClock = make("div", { class: "clock", role: "timer", "data-until": dicWith.when || Math.floor(Date.now() / 1000) }, ...lstUnits.map((strUnit) => make("div", {}, put("strong", {}, "0"), make("small", {}, strUnit))));
    return [objView.title(dicWith), elmClock, dicWith.done ? objView.words("p", { class: "done" }, dicWith.done) : null, dicWith.when ? null : hint(objView, "No date yet.")];
  },

  news(dicWith, objView) {
    const lstNewest = (dicWith.rows || []).map((dicRow, intAt) => ({ ...dicRow, strAt: `rows.${intAt}.` })).sort((dicOne, dicOther) => dicOther.when - dicOne.when);
    return entries({ ...dicWith, rows: lstNewest.slice(0, dicWith.most) }, objView, "news", (dicRow) =>
      put("article", {}, objView.picture(dicRow.picture, dicRow.title), dicRow.when ? put("time", { datetime: new Date(dicRow.when * 1000).toISOString() }, day(dicRow.when)) : null, objView.words("h3", {}, dicRow.title, `${dicRow.strAt}title`), objView.text(dicRow.text, `${dicRow.strAt}text`)),
    );
  },

  rules(dicWith, objView) {
    const lstRules = (dicWith.rows || []).map((dicRow, intAt) => put("li", {}, objView.words("strong", {}, dicRow.title, `rows.${intAt}.title`), objView.text(dicRow.text, `rows.${intAt}.text`)));
    return [objView.title(dicWith), lstRules.length ? put("ol", { class: "rules" }, ...lstRules) : hint(objView, "No entries yet.")];
  },

  team: (dicWith, objView) =>
    entries(dicWith, objView, "team", (dicRow, strAt) =>
      objView.follow(put(dicRow.link ? "a" : "div", { class: "person" }, objView.picture(dicRow.picture, dicRow.title) || put("span", { class: "face", "aria-hidden": "true" }, objView.say(dicRow.title || "?").slice(0, 1).toUpperCase()), objView.words("h3", {}, dicRow.title, `${strAt}title`), objView.words("small", {}, dicRow.text, `${strAt}text`)), dicRow.link),
    ),

  downloads: (dicWith, objView) =>
    entries(dicWith, objView, "lines", (dicRow, strAt) =>
      put("div", { class: "line" }, put("div", {}, objView.words("strong", {}, dicRow.title, `${strAt}title`), objView.text(dicRow.text, `${strAt}text`)), objView.follow(make("a", { class: "go", ...(dicRow.file && !objView.edit && { download: "" }) }, icon("download"), "Download"), dicRow.file ? `/media/${dicRow.file}` : dicRow.link)),
    ),

  quote: (dicWith, objView) => put("figure", { class: "quote" }, put("blockquote", {}, objView.text(dicWith.text, "text") || hint(objView, "No text yet.")), objView.words("figcaption", {}, dicWith.title, dicWith.title ? "title" : "")),

  frame(dicWith, objView) {
    if (!/^https:/.test(dicWith.address)) return hint(objView, "Type an address that begins with https.");
    // The page maker shows a stand-in, because the browser only lets visitors' pages open other websites.
    const elmFrame = objView.edit ? make("div", { class: "movie hint" }, icon("app-window"), put("span", {}, new URL(dicWith.address).host)) : make("iframe", { src: dicWith.address, title: objView.say(dicWith.title) || "Other website", loading: "lazy", referrerpolicy: "no-referrer", sandbox: "allow-scripts allow-same-origin allow-forms allow-popups" });
    elmFrame.style.height = `${dicWith.high}px`;
    return [objView.title(dicWith), elmFrame];
  },

  space(dicWith) {
    const elmSpace = make(dicWith.line ? "hr" : "div", { class: "space", ...(!dicWith.line && { "aria-hidden": "true" }) });
    elmSpace.style.marginBlock = `${dicWith.high / 2}px`;
    return elmSpace;
  },
};
