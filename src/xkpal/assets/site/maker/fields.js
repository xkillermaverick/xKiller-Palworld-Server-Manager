/* The controls of the panel: one for each kind of field in core/site/design/elements.py. */

import { choice, icon, make, open, picture, tabs, toggle } from "/site/dom.js";
import { shown } from "/site/speech.js";
import { library } from "/site/maker/files.js";

const SIGNS = [["bold", "Bold", "**", "**"], ["italic", "Italic", "*", "*"], ["link", "Add link", "[", "](https://)"], ["heading", "Heading", "\n## ", ""], ["list", "List", "\n- ", ""]];

/** A control with its name above it, or beside it when it is small. */
export function named(strTitle, elmControl, blnBeside = false) {
  return make(blnBeside ? "label" : "div", { class: blnBeside ? "beside" : "named" }, make("span", {}, strTitle), elmControl);
}

/** A box to type in. `changed` hears every letter. */
export function typing(strTitle, strValue, changed, dicLook = {}) {
  const elmBox = make("input", { class: "field", type: "text", autocomplete: "off", "aria-label": strTitle, value: strValue, ...dicLook });
  elmBox.addEventListener("input", () => changed(elmBox.value));
  return named(strTitle, elmBox);
}

/** A longer text with buttons for its formatting. */
export function writing(strTitle, strValue, changed, strField = "") {
  const elmBox = make("textarea", { class: "field", rows: 5, "aria-label": strTitle, value: strValue, "data-box": strField });
  elmBox.addEventListener("input", () => changed(elmBox.value));
  const elmSigns = make("div", { class: "signs" });
  for (const [strIcon, strName, strBefore, strAfter] of SIGNS) {
    elmSigns.append(
      picture(strIcon, strName, () => {
        const [intFrom, intTo] = [elmBox.selectionStart, elmBox.selectionEnd];
        const strStart = strBefore.startsWith("\n") && (!intFrom || elmBox.value[intFrom - 1] === "\n") ? strBefore.slice(1) : strBefore;
        const strInside = elmBox.value.slice(intFrom, intTo) || (strAfter ? shown("Text") : "");
        elmBox.setRangeText(strStart + strInside + strAfter, intFrom, intTo, "end");
        elmBox.focus();
        elmBox.setSelectionRange(intFrom + strStart.length, intFrom + strStart.length + strInside.length);
        changed(elmBox.value);
      }),
    );
  }
  return make("div", { class: "named" }, make("div", { class: "over" }, make("span", {}, strTitle), elmSigns), elmBox);
}

/** A number with a slider. */
export function amount(strTitle, intValue, [intLeast, intMost], changed, strUnit = "", intStep = 1) {
  const elmNumber = make("output", {}, `${intValue}${strUnit}`);
  const elmSlider = make("input", { type: "range", min: intLeast, max: intMost, step: intStep, "aria-label": strTitle, value: intValue });
  const fill = () => elmSlider.style.setProperty("--filled", `${((elmSlider.value - intLeast) / (intMost - intLeast)) * 100}%`);
  fill();
  elmSlider.addEventListener("input", () => {
    elmNumber.textContent = `${elmSlider.value}${strUnit}`;
    fill();
    changed(Number(elmSlider.value));
  });
  return make("div", { class: "named" }, make("div", { class: "over" }, make("span", {}, strTitle), elmNumber), elmSlider);
}

/** A switch with its name beside it. */
export const flip = (strTitle, blnOn, changed) => named(strTitle, toggle(blnOn, strTitle, changed), true);

/** How much room some words take, counted in letters. One of Japanese, Korean or Chinese is as wide as two others. */
const space = (strWords) => [...strWords].reduce((intAll, strOne) => intAll + (strOne >= "\u2e80" ? 2 : 1), 0);

/** One of a few. Up to three short ones stand side by side. */
export function pickOne(strTitle, strValue, lstChoices, changed) {
  const blnShort = lstChoices.length < 4 && lstChoices.reduce((intAll, [, strWords]) => intAll + space(shown(strWords)) + 4, 0) < 38;
  return named(strTitle, blnShort ? tabs(lstChoices, strValue, changed) : choice(lstChoices, strValue, strTitle, changed));
}

/** An address on another website. */
export function webAddress(strTitle, strValue, changed) {
  const elmBox = make("input", { class: "field", type: "url", autocomplete: "off", spellcheck: "false", "aria-label": strTitle, placeholder: "https://", value: strValue });
  elmBox.addEventListener("input", () => changed(elmBox.value.trim()));
  return named(strTitle, elmBox);
}

/** Where a link leads: a page of this website, an element on it, or any address. */
export function leads(objDraft, strTitle, strValue, changed) {
  const strList = `places-${Math.random().toString(36).slice(2)}`;
  const lstPages = objDraft.design.pages.map((dicOne) => [dicOne.slug ? `/page/${dicOne.slug}` : "/", dicOne.title]);
  const setKinds = new Set(objDraft.page.blocks.map((dicOne) => dicOne.kind));
  const lstPlaces = [...setKinds].filter((strKind) => strKind !== "space").map((strKind) => [`#${strKind}`, objDraft.elements[strKind].title]);
  const elmBox = make("input", { class: "field", type: "text", inputmode: "url", autocomplete: "off", spellcheck: "false", list: strList, "aria-label": strTitle, placeholder: "Page or address", value: strValue });
  elmBox.addEventListener("input", () => changed(elmBox.value.trim()));
  return named(strTitle, make("div", {}, elmBox, make("datalist", { id: strList }, ...[...lstPages, ...lstPlaces].map(([strOne, strWords]) => make("option", { value: strOne, label: shown(strWords) })))));
}

/** An uploaded picture, video or file. */
export function media(objDraft, strTitle, strValue, strKind, changed) {
  const elmAll = make("div", { class: "media" });
  const draw = (strNow) => {
    const dicFile = objDraft.all.files.find((dicOne) => dicOne.id === strNow);
    const choose = async () => {
      const strNew = await library(objDraft, strKind);
      if (!strNew) return;
      draw(strNew);
      changed(strNew);
    };
    const elmShown = make("button", { type: "button", class: "thumb", "aria-label": strTitle }, dicFile?.kind === "picture" ? make("img", { src: `/media/${strNow}`, alt: "" }) : icon(dicFile ? (dicFile.kind === "video" ? "video" : "file") : "plus"), dicFile && dicFile.kind !== "picture" ? make("span", { translate: "no" }, dicFile.name) : null);
    elmShown.addEventListener("click", choose);
    elmAll.replaceChildren(elmShown, ...(strNow ? [picture("x", "Remove", () => (draw(""), changed("")))] : []));
  };
  draw(strValue);
  return named(strTitle, elmAll);
}

/** A moment, in the time of this device. */
export function moment(strTitle, intValue, changed) {
  const dtmLocal = intValue ? new Date(intValue * 1000 - new Date(intValue * 1000).getTimezoneOffset() * 60000).toISOString().slice(0, 16) : "";
  const elmBox = make("input", { class: "field", type: "datetime-local", "aria-label": strTitle, value: dtmLocal });
  elmBox.addEventListener("change", () => changed(elmBox.value ? Math.floor(new Date(elmBox.value).getTime() / 1000) : 0));
  return named(strTitle, elmBox);
}

/** One of the icons of the app. */
export function sign(objDraft, strTitle, strValue, changed) {
  const elmShown = make("button", { type: "button", class: "thumb small", "aria-label": strTitle }, icon(strValue || "plus"));
  elmShown.addEventListener("click", async () => {
    const strNew = await open("Icons", (close) => {
      const lstIcons = objDraft.all.icons.map((strOne) => picture(strOne, strOne.replaceAll("-", " "), () => close(strOne), strOne === strValue ? "chosen" : ""));
      return [make("div", { class: "icons" }, ...lstIcons), make("div", { class: "foot" }, make("button", { type: "button", class: "button", onclick: () => close("none") }, "No icon"), make("button", { type: "button", class: "button", onclick: () => close() }, "Cancel"))];
    });
    if (!strNew) return;
    elmShown.replaceChildren(icon(strNew === "none" ? "plus" : strNew));
    changed(strNew === "none" ? "" : strNew);
  });
  return named(strTitle, elmShown, true);
}

/** Several of a list. With many choices there is a box to search in. */
export function several(strTitle, lstValue, lstChoices, changed) {
  const setChosen = new Set(lstValue);
  const elmList = make("div", { class: "several" });
  const draw = (strWanted = "") => {
    const lstShown = lstChoices.filter(([, strWords]) => shown(strWords).toLowerCase().includes(strWanted.toLowerCase()));
    // What is chosen comes first, so a long list says at once what the page shows.
    if (lstChoices.length > 12) lstShown.sort(([strOne], [strOther]) => setChosen.has(strOther) - setChosen.has(strOne));
    elmList.replaceChildren(
      ...lstShown.map(([strOne, strWords]) => {
        const elmCheck = make("input", { type: "checkbox" });
        elmCheck.checked = setChosen.has(strOne);
        elmCheck.addEventListener("change", () => {
          if (elmCheck.checked) setChosen.add(strOne);
          else setChosen.delete(strOne);
          changed([...setChosen]);
        });
        return make("label", {}, elmCheck, make("span", {}, strWords));
      }),
    );
  };
  draw();
  if (lstChoices.length < 13) return named(strTitle, elmList);
  const elmFind = make("input", { class: "field", type: "search", placeholder: "Search", "aria-label": "Search" });
  elmFind.addEventListener("input", () => draw(elmFind.value));
  return named(strTitle, make("div", { class: "found" }, elmFind, elmList));
}

/** A list of entries, each with fields of its own. */
export function entries(objDraft, dicField, lstRows, changed, control) {
  const elmAll = make("div", { class: "entries" });
  let intOpen = lstRows.length === 1 ? 0 : -1;
  const draw = () =>
    elmAll.replaceChildren(
      ...lstRows.map((dicRow, intAt) => {
        const elmTitle = make("span", {}, dicRow.title || dicRow.caption || `${intAt + 1}`);
        const move = (intBy) => {
          [lstRows[intAt], lstRows[intAt + intBy]] = [lstRows[intAt + intBy], lstRows[intAt]];
          intOpen = -1;
          changed();
          draw();
        };
        const remove = () => {
          lstRows.splice(intAt, 1);
          intOpen = -1;
          changed();
          draw();
        };
        const elmFold = make("details", { open: intAt === intOpen }, make("summary", {}, icon("chevron-right"), elmTitle, make("span", { class: "tools" }, intAt ? picture("arrow-up", "Up", () => move(-1)) : null, intAt < lstRows.length - 1 ? picture("arrow-down", "Down", () => move(1)) : null, picture("trash-2", "Delete", remove, "bad"))), make("div", { class: "fields" }, ...dicField.fields.map((dicOne) =>
          control(dicOne, dicRow, (varNew, blnWords) => {
            changed(() => (dicRow[dicOne.id] = varNew), `${intAt} ${dicOne.id}`, blnWords);
            if (dicOne.id === "title" || dicOne.id === "caption") elmTitle.textContent = varNew || `${intAt + 1}`;
          }, `${dicField.id}.${intAt}.`),
        )));
        elmFold.querySelector(".tools").addEventListener("click", (objEvent) => objEvent.preventDefault());
        elmFold.addEventListener("toggle", () => {
          if (elmFold.open) intOpen = intAt;
        });
        return elmFold;
      }),
      make("button", { type: "button", class: "button add", onclick: () => {
        lstRows.push(objDraft.entry(dicField));
        intOpen = lstRows.length - 1;
        changed();
        draw();
      } }, icon("plus"), "Add"),
    );
  draw();
  return named(dicField.title, elmAll);
}
