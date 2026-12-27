/* The world settings. Changes wait on the page until they are saved together. */

import { busy, button, card, choice, empty, make, picture, say, sure, toggle } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { count } from "/site/words.js";
import { shown } from "/site/speech.js";

const same = (varOne, varOther) => JSON.stringify(varOne) === JSON.stringify(varOther);

export async function show(elmPage, objSite) {
  const elmFind = make("input", { type: "search", class: "field", placeholder: "Find a setting", "aria-label": "Find a setting" });
  const elmSets = make("div", { class: "controls" });
  const elmGroups = make("div", { class: "page" });
  const elmWords = make("span", {});
  const elmSaving = make("div", { class: "saving", hidden: true });
  let dicChanged = {};
  let dicAll = { groups: [], platforms: [] };

  /** Remembers a change, or forgets it when it is as it was. */
  function changed(dicOne, elmLine, varValue) {
    if (same(varValue, dicOne.value)) delete dicChanged[dicOne.key];
    else dicChanged[dicOne.key] = varValue;
    elmLine.classList.toggle("changed", dicOne.key in dicChanged);
    const intMany = Object.keys(dicChanged).length;
    elmSaving.hidden = !intMany;
    elmWords.textContent = shown(`${count(intMany, "change")} not saved yet`);
  }

  /** The control that fits a setting. Gives it, and a function that shows another value. */
  function control(dicOne, fncChanged) {
    if (dicOne.type === "bool") {
      const elmSwitch = toggle(dicOne.value, dicOne.label, fncChanged);
      return [elmSwitch, (varValue) => (elmSwitch.checked = varValue)];
    }
    if (dicOne.type === "choice") {
      const lstChoices = dicOne.choices || [];
      // A newer game may know a choice that this list does not.
      const elmList = choice(lstChoices.some(([strOne]) => strOne === dicOne.value) ? lstChoices : [...lstChoices, [dicOne.value, dicOne.value]], dicOne.value, dicOne.label, fncChanged);
      return [elmList, (varValue) => (elmList.value = varValue)];
    }
    if (dicOne.type === "platforms") {
      const lstBoxes = dicAll.platforms.map((strName) => {
        const elmBox = make("input", { type: "checkbox", value: strName });
        elmBox.checked = dicOne.value.includes(strName);
        elmBox.addEventListener("change", () => fncChanged(lstBoxes.filter((elmOne) => elmOne.checked).map((elmOne) => elmOne.value)));
        return elmBox;
      });
      return [make("div", { class: "checks" }, ...lstBoxes.map((elmBox) => make("label", {}, elmBox, elmBox.value))), (varValue) => lstBoxes.forEach((elmBox) => (elmBox.checked = varValue.includes(elmBox.value)))];
    }
    const blnNumber = dicOne.type === "int" || dicOne.type === "rate";
    const blnList = dicOne.type === "list";
    const words = (varValue) => (blnList ? varValue.join(", ") : String(varValue));
    const elmBox = make("input", { class: `field ${blnNumber ? "number" : ""}`, "aria-label": dicOne.label, inputmode: blnNumber ? "decimal" : null, maxlength: 2000 });
    elmBox.value = words(dicOne.value);
    elmBox.addEventListener("input", () => {
      const strText = elmBox.value.trim();
      const dblValue = Number(strText.replace(",", "."));
      const blnWrong = blnNumber && (!strText || !Number.isFinite(dblValue) || (dicOne.least !== null && dblValue < dicOne.least) || (dicOne.most !== null && dblValue > dicOne.most));
      elmBox.setCustomValidity(blnWrong ? "wrong" : "");
      elmBox.setAttribute("aria-invalid", String(blnWrong));
      fncChanged(blnList ? strText.split(",").map((strOne) => strOne.trim()).filter(Boolean) : blnNumber && !blnWrong ? dblValue : strText);
    });
    return [elmBox, (varValue) => (elmBox.value = words(varValue))];
  }

  /** One setting with its words, its control and a way back to the usual value. */
  function setting(dicOne) {
    const strRange = dicOne.type === "int" || dicOne.type === "rate" ? [dicOne.least !== null && dicOne.most !== null ? `${dicOne.least}–${dicOne.most}` : "", dicOne.unit && dicOne.unit !== "x" ? shown(dicOne.unit) : ""].filter(Boolean).join(" ") : "";
    const elmLine = make("div", { class: "line setting", "data-find": `${dicOne.label} ${dicOne.help} ${dicOne.key}`.toLowerCase() });
    const [elmControl, fncShow] = control(dicOne, (varValue) => {
      changed(dicOne, elmLine, varValue);
      elmBack.hidden = same(varValue, dicOne.usual);
    });
    const elmBack = picture("undo-2", "Back to the usual value", () => {
      fncShow(dicOne.usual);
      changed(dicOne, elmLine, dicOne.usual);
      elmBack.hidden = true;
    });
    elmBack.hidden = same(dicOne.value, dicOne.usual);
    elmLine.append(
      make("div", { class: "words" }, make("span", {}, dicOne.label), make("small", { class: "soft" }, [dicOne.help, strRange].filter(Boolean).join(" ")), dicOne.waiting ? make("small", { class: "soft" }, "Counts after the next restart.") : null),
      make("div", { class: "controls" }, elmBack, elmControl),
    );
    return elmLine;
  }

  /** Shows only what fits the search. */
  function find() {
    const strWanted = elmFind.value.trim().toLowerCase();
    let blnAny = false;
    for (const elmGroup of elmGroups.querySelectorAll(".card")) {
      let blnHere = false;
      for (const elmLine of elmGroup.querySelectorAll(".setting")) {
        elmLine.hidden = !elmLine.dataset.find.includes(strWanted);
        blnHere ||= !elmLine.hidden;
      }
      elmGroup.hidden = !blnHere;
      blnAny ||= blnHere;
    }
    elmNothing.hidden = blnAny;
  }
  const elmNothing = card("", "", empty("search", "No setting fits"));
  elmNothing.hidden = true;

  const read = async () => {
    dicAll = await get("/api/settings");
    dicChanged = {};
    elmSaving.hidden = true;
    elmGroups.replaceChildren(...dicAll.groups.map((dicGroup) => card(dicGroup.title, "", ...dicGroup.settings.map(setting))));
    find();
  };
  const elmSave = button("Save", async () => {
    const elmWrong = elmGroups.querySelector(".changed [aria-invalid=true]");
    if (elmWrong) {
      elmWrong.focus();
      throw new Error("One of the numbers is outside of what the game accepts.");
    }
    say((await post("/api/settings", { values: dicChanged })).said);
    await read();
  }, "primary");
  elmSaving.append(elmWords, button("Discard", read), elmSave);
  elmFind.addEventListener("input", find);

  const lstSets = await get("/api/presets");
  if (lstSets.length) {
    const elmList = choice([["", "Use a set"], ...lstSets.map((dicOne) => [dicOne.name, dicOne.name])], "", "Use a set of settings");
    elmList.addEventListener("change", () =>
      busy(elmList, async () => {
        const dicSet = lstSets.find((dicOne) => dicOne.name === elmList.value);
        elmList.value = "";
        if (dicSet && (await sure(`Use ${dicSet.name}?`, `${dicSet.help} It replaces the settings that belong to it.`, "Use it"))) {
          say((await post("/api/act", { action: "preset", with: { name: dicSet.name } })).said);
          await read();
        }
      }),
    );
    elmSets.append(elmList);
  }
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "World settings"), elmSets), elmFind, elmNothing, elmGroups, elmSaving);
  await read();
  objSite.unsaved = () => Object.keys(dicChanged).length > 0;
}
