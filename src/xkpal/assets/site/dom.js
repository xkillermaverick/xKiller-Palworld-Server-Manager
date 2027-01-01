/* The building blocks of every page.
 *
 * Nothing in this folder ever turns text into HTML. Everything is made piece by piece here, so the name of a player or a
 * file can never become code. The rules in the server's answers would refuse it as well.
 *
 * Names begin with the kind of thing they hold: str text, int and dbl numbers, bln yes or no, lst lists, dic tables, obj
 * other things, fnc functions, elm parts of the page.
 */

import { shown } from "/site/speech.js";

/** The front page of the site. Below a path of another web server, core/site/below.py puts that path in here. */
export const HOME = new URL("/control/..", location.href).pathname;

const SVG = "http://www.w3.org/2000/svg";

// Attributes that people read, or that are read out to them.
const READ = new Set(["title", "aria-label", "placeholder", "data-head", "alt"]);

/** Makes one element. `dicLook` holds its attributes, and what begins with "on" is called when that happens.
 *
 * Words are shown in the language of the reader. With `translate: "no"` they stay as they are, which is right for names
 * and for what other people wrote.
 */
export function make(strTag, dicLook = {}, ...lstInside) {
  const elmNew = document.createElement(strTag);
  const read = dicLook.translate === "no" || strTag === "pre" || strTag === "code" ? (varPart) => varPart : shown;
  for (const [strName, varValue] of Object.entries(dicLook)) {
    if (varValue === undefined || varValue === null || varValue === false) continue;
    if (strName.startsWith("on")) elmNew.addEventListener(strName.slice(2), varValue);
    else if (strName === "class") elmNew.className = varValue;
    else if (strName === "value") elmNew.value = varValue;
    else elmNew.setAttribute(strName, varValue === true ? "" : READ.has(strName) ? read(varValue) : varValue);
  }
  elmNew.append(...lstInside.flat(Infinity).filter((varPart) => varPart !== null && varPart !== undefined && varPart !== false).map(read));
  return elmNew;
}

/** Makes one part of a drawing. */
export function draw(strTag, dicLook = {}, ...lstInside) {
  const elmNew = document.createElementNS(SVG, strTag);
  for (const [strName, varValue] of Object.entries(dicLook)) elmNew.setAttribute(strName, varValue);
  elmNew.append(...lstInside);
  return elmNew;
}

/** A small picture in the color of the words beside it. */
export function icon(strName) {
  const elmIcon = make("span", { class: "icon", "aria-hidden": "true" });
  const strFile = /^[a-z0-9-]+$/.test(strName) ? strName : "puzzle";
  elmIcon.style.maskImage = `url("/icons/${strFile}.svg")`;
  elmIcon.style.webkitMaskImage = elmIcon.style.maskImage;
  return elmIcon;
}

/** A button. It is gray while its work is being done, so nothing is asked for twice. */
export function button(strText, fncWork, strLook = "", strIcon = "") {
  const elmButton = make("button", { type: "button", class: `button ${strLook}` }, strIcon ? icon(strIcon) : null, strText);
  elmButton.addEventListener("click", () => busy(elmButton, fncWork));
  return elmButton;
}

/** A button that is only a picture. Its words are read out and shown when the pointer rests on it. */
export function picture(strIcon, strText, fncWork, strLook = "") {
  const elmButton = make("button", { type: "button", class: `picture ${strLook}`, title: strText, "aria-label": strText }, icon(strIcon));
  elmButton.addEventListener("click", () => busy(elmButton, fncWork));
  return elmButton;
}

/** Does something with a control turned off meanwhile, and says what went wrong. */
export async function busy(elmControl, fncWork) {
  if (elmControl.disabled) return;
  elmControl.disabled = true;
  try {
    await fncWork();
  } catch (objError) {
    if (!objError.quiet) say(objError.message || "That did not work.", true);
  } finally {
    elmControl.disabled = false;
  }
}

/** A group with a title. */
export function card(strTitle, strHelp, ...lstInside) {
  return make(
    "section",
    { class: "card" },
    strTitle ? make("header", {}, make("h2", {}, strTitle), strHelp ? make("p", { class: "soft" }, strHelp) : null) : null,
    ...lstInside,
  );
}

/** One line of a group: words on the left, a control on the right. */
export function line(strTitle, strHelp, ...lstControls) {
  return make(
    "div",
    { class: "line" },
    make("div", { class: "words" }, make("span", {}, strTitle), strHelp ? make("small", { class: "soft" }, strHelp) : null),
    make("div", { class: "controls" }, ...lstControls),
  );
}

/** What is shown when there is nothing to show. */
export function empty(strIcon, strTitle, strText = "", ...lstMore) {
  return make("div", { class: "empty" }, icon(strIcon), make("h3", {}, strTitle), strText ? make("p", { class: "soft" }, strText) : null, ...lstMore);
}

/** A switch. */
export function toggle(blnOn, strLabel, fncChanged) {
  const elmSwitch = make("input", { type: "checkbox", role: "switch", class: "toggle", "aria-label": strLabel });
  elmSwitch.checked = blnOn;
  elmSwitch.addEventListener("change", () =>
    busy(elmSwitch, async () => {
      try {
        await fncChanged(elmSwitch.checked);
      } catch (objError) {
        elmSwitch.checked = !elmSwitch.checked;
        throw objError;
      }
    }),
  );
  return elmSwitch;
}

/** A box to type in, with its name above it. */
export function field(strLabel, dicLook = {}, strHelp = "") {
  const elmInput = make(dicLook.rows ? "textarea" : "input", { class: "field", autocomplete: "off", ...dicLook });
  return { elmInput, elmAll: make("label", { class: "named" }, make("span", {}, strLabel), elmInput, strHelp ? make("small", { class: "soft" }, strHelp) : null) };
}

/** A list to choose from. Each choice is [value, words], and the language of its words when it is another one. */
export function choice(lstChoices, strValue, strLabel, fncChanged = null) {
  const elmList = make("select", { class: "field", "aria-label": strLabel }, ...lstChoices.map(([strOne, strWords, strIn]) => make("option", { value: strOne, ...(strIn && (strIn === "no" ? { translate: "no" } : { lang: strIn })) }, strWords)));
  elmList.value = strValue;
  if (fncChanged) elmList.addEventListener("change", () => busy(elmList, () => fncChanged(elmList.value)));
  return elmList;
}

/** A few choices side by side, of which one is always chosen. */
export function tabs(lstChoices, strChosen, fncChanged) {
  const elmTabs = make("div", { class: "tabs", role: "tablist" });
  for (const [strOne, strWords] of lstChoices) {
    const elmTab = make("button", { type: "button", role: "tab", "aria-selected": String(strOne === strChosen) }, strWords);
    elmTab.addEventListener("click", () => {
      for (const elmOther of elmTabs.children) elmOther.setAttribute("aria-selected", String(elmOther === elmTab));
      fncChanged(strOne);
    });
    elmTabs.append(elmTab);
  }
  // On a phone the chosen one can lie outside of what fits.
  requestAnimationFrame(() => elmTabs.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest", inline: "nearest" }));
  return elmTabs;
}

/** A table that turns into cards on a phone. `lstRows` holds lists of cells. */
export function table(lstHeads, lstRows) {
  return make(
    "div",
    { class: "scroll" },
    make(
      "table",
      {},
      make("thead", {}, make("tr", {}, ...lstHeads.map((strHead) => make("th", { scope: "col" }, strHead)))),
      make("tbody", {}, ...lstRows.map((lstCells) => make("tr", {}, ...lstCells.map((varCell, intAt) => make("td", { "data-head": lstHeads[intAt] }, varCell))))),
    ),
  );
}

let elmSaid = null;
let intSaidFor = 0;

/** A short message at the bottom that goes away by itself. */
export function say(strText, blnBad = false) {
  if (!strText) return;
  if (!elmSaid) {
    elmSaid = make("div", { class: "said", role: "status", "aria-live": "polite" });
    document.body.append(elmSaid);
  }
  clearTimeout(intSaidFor);
  elmSaid.replaceChildren(icon(blnBad ? "circle-alert" : "circle-check"), make("span", {}, strText));
  elmSaid.classList.toggle("bad", blnBad);
  elmSaid.classList.add("shown");
  intSaidFor = setTimeout(() => elmSaid.classList.remove("shown"), Math.max(3500, strText.length * 70));
}

/** A window over the page. `fncFill` gets a function that closes it with an answer. `strLook` is for one with a shape of its own. */
export function open(strTitle, fncFill, strLook = "") {
  return new Promise((fncDone) => {
    const elmDialog = make("dialog", { "aria-label": strTitle, class: strLook });
    let varAnswer = null;
    const close = (varWith = null) => {
      varAnswer = varWith;
      elmDialog.close();
    };
    elmDialog.append(make("h2", {}, strTitle), ...[fncFill(close)].flat());
    elmDialog.addEventListener("close", () => {
      elmDialog.remove();
      fncDone(varAnswer);
    });
    // A click beside the window closes it, as long as nothing was typed there.
    elmDialog.addEventListener("mousedown", (objEvent) => {
      const blnTyped = [...elmDialog.querySelectorAll("input, textarea")].some((elmOne) => elmOne.value && elmOne.type !== "checkbox");
      if (objEvent.target === elmDialog && !blnTyped) close();
    });
    document.body.append(elmDialog);
    elmDialog.showModal();
    // The first box to type in gets the keys. A list or a button would be changed by accident.
    (elmDialog.querySelector("input:not([type=checkbox]), textarea") || elmDialog.querySelector(".foot button"))?.focus();
  });
}

/** Asks if something should really be done. */
export function sure(strTitle, strText, strYes, blnDanger = false) {
  return open(strTitle, (close) => [
    make("p", { class: "soft" }, strText),
    make("div", { class: "foot" }, button("Cancel", () => close(false)), button(strYes, () => close(true), blnDanger ? "danger" : "primary")),
  ]);
}

/** Asks for a few things at once. Gives them by name, or null. `lstAsked` holds {name, label, ...attributes}. */
export function form(strTitle, strText, lstAsked, strYes, blnDanger = false) {
  return open(strTitle, (close) => {
    const dicFields = {};
    const elmForm = make("form", { method: "dialog", novalidate: true });
    for (const { name: strName, label: strLabel, help: strHelp, choices: lstChoices, ...dicLook } of lstAsked) {
      const { elmInput, elmAll } = field(strLabel, lstChoices ? {} : { name: strName, ...dicLook }, strHelp);
      dicFields[strName] = lstChoices ? choice(lstChoices, dicLook.value ?? lstChoices[0]?.[0], strLabel) : elmInput;
      if (lstChoices) elmInput.replaceWith(dicFields[strName]);
      elmForm.append(elmAll);
    }
    elmForm.append(make("div", { class: "foot" }, button("Cancel", () => close()), make("button", { type: "submit", class: `button ${blnDanger ? "danger" : "primary"}` }, strYes)));
    elmForm.addEventListener("submit", (objEvent) => {
      objEvent.preventDefault();
      close(Object.fromEntries(Object.entries(dicFields).map(([strName, elmOne]) => [strName, elmOne.value])));
    });
    return [strText ? make("p", { class: "soft" }, strText) : null, elmForm].filter(Boolean);
  });
}

/** Puts something in the clipboard. */
export async function copy(strText) {
  try {
    await navigator.clipboard.writeText(strText);
    say("Copied.");
  } catch {
    // Browsers only allow it with https. A box with the text always works.
    await form("Copy", "", [{ name: "text", label: "Press Ctrl+C, or hold the text on a phone", value: strText, readonly: true }], "Done");
  }
}
