/* Uploads, for the mods page and the files page. */

import { button, card, make, say } from "/site/dom.js";
import { send } from "/site/link.js";
import { size } from "/site/words.js";
import { shown } from "/site/speech.js";

/** Sends files one after another and shows how far they are. `fncWhere` gives the address for a name. */
export async function upload(elmPlace, lstFiles, fncWhere, fncDone) {
  let strSaid = "";
  for (const filOne of lstFiles) {
    const elmDone = make("div", {});
    const elmWords = make("p", { class: "soft number" }, "Waiting");
    const objStop = new AbortController();
    const elmCard = card("", "", make("div", { class: "line" }, make("div", { class: "words" }, make("strong", { translate: "no" }, filOne.name), elmWords), button("Cancel", () => objStop.abort())), make("div", { class: "bar" }, elmDone));
    elmDone.style.transform = "scaleX(0)";
    elmPlace.append(elmCard);
    try {
      const dicSaid = await send(
        fncWhere(filOne.name),
        filOne,
        (intSent, intAll) => {
          elmDone.style.transform = `scaleX(${intAll ? intSent / intAll : 1})`;
          elmWords.textContent = shown(intSent < intAll ? `${size(intSent)} of ${size(intAll)}` : "Being checked");
        },
        objStop.signal,
      );
      strSaid = dicSaid.said;
    } catch (objError) {
      if (!objError.quiet) say(`${filOne.name}: ${objError.message}`, true);
      strSaid = "";
    }
    elmCard.remove();
  }
  if (strSaid) say(lstFiles.length > 1 ? `${lstFiles.length} files were sent.` : strSaid);
  await fncDone();
}

/** A button that asks for files, and lets files be dropped on the page. */
export function picker(elmPage, strWords, strKinds, fncFiles, strLook = "primary") {
  const elmInput = make("input", { type: "file", multiple: true, accept: strKinds || null, hidden: true });
  elmInput.addEventListener("change", () => {
    const lstFiles = [...elmInput.files];
    elmInput.value = "";
    if (lstFiles.length) fncFiles(lstFiles);
  });
  elmPage.addEventListener("dragover", (objEvent) => {
    objEvent.preventDefault();
    elmPage.classList.add("drop");
  });
  elmPage.addEventListener("dragleave", (objEvent) => elmPage.contains(objEvent.relatedTarget) || elmPage.classList.remove("drop"));
  elmPage.addEventListener("drop", (objEvent) => {
    objEvent.preventDefault();
    elmPage.classList.remove("drop");
    if (objEvent.dataTransfer.files.length) fncFiles([...objEvent.dataTransfer.files]);
  });
  return [button(strWords, () => elmInput.click(), strLook, "upload"), elmInput];
}
