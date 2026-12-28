/* The pictures, videos and files of the website: choosing one, uploading more, and throwing them away. */

import { busy, button, icon, make, open, picture, say, sure } from "/site/dom.js";
import { post, send } from "/site/link.js";
import { size } from "/site/words.js";

const TAKES = { picture: "image/png,image/jpeg,image/webp,image/gif,image/avif", video: "video/mp4,video/webm" };
const NEEDED = { picture: "Drop a picture here", video: "Drop a video here" };

/** Sends one file to the server. `elmBar` shows how much of it arrived. */
export async function upload(filWhat, elmBar = null, strPath = "/api/design/upload") {
  return send(`${strPath}?name=${encodeURIComponent(filWhat.name)}`, filWhat, (intDone, intAll) => elmBar && (elmBar.firstChild.style.transform = `scaleX(${intDone / intAll})`));
}

/** Asks for a file on this device. Gives null when nothing was chosen. */
export function pick(strTakes = "", blnMany = false) {
  return new Promise((fncDone) => {
    const elmPick = make("input", { type: "file", accept: strTakes || null, multiple: blnMany });
    elmPick.addEventListener("change", () => fncDone([...elmPick.files]));
    elmPick.addEventListener("cancel", () => fncDone([]));
    elmPick.click();
  });
}

/** Opens the list of uploaded files. Gives the ID of the chosen one, or null. */
export function library(objDraft, strKind) {
  return open(strKind === "picture" ? "Pictures" : strKind === "video" ? "Videos" : "Files", (close) => {
    const elmList = make("div", { class: "library" });
    const elmBar = make("div", { class: "bar", hidden: true }, make("div"));
    const draw = () => {
      const lstFiles = objDraft.all.files.filter((dicOne) => !strKind || dicOne.kind === strKind);
      elmList.replaceChildren(...lstFiles.map((dicOne) => tile(dicOne)), ...(lstFiles.length ? [] : [make("p", { class: "soft drop-here" }, icon("upload"), NEEDED[strKind] || "Drop a file here")]));
    };
    const tile = (dicOne) => {
      const elmShown = dicOne.kind === "picture" ? make("img", { src: `/media/${dicOne.id}`, alt: "", loading: "lazy" }) : dicOne.kind === "video" ? make("video", { src: `/media/${dicOne.id}#t=0.5`, preload: "metadata" }) : icon("file");
      const elmChoose = make("button", { type: "button", class: "file" }, make("span", { class: "thumb" }, elmShown), make("span", { translate: "no" }, dicOne.name), make("small", { class: "soft" }, size(dicOne.size)));
      elmChoose.addEventListener("click", () => close(dicOne.id));
      const drop = async () => {
        if (dicOne.used && !(await sure(`Delete ${dicOne.name}?`, "A page uses this file.", "Delete", true))) return;
        await post("/api/design/forget", { id: dicOne.id });
        await objDraft.files();
        draw();
      };
      return make("div", { class: "entry" }, elmChoose, picture("trash-2", "Delete", drop, "bad"));
    };
    const take = async (lstNew) => {
      if (!lstNew.length) return;
      elmBar.hidden = false;
      try {
        let strLast = "";
        for (const filOne of lstNew) strLast = (await upload(filOne, elmBar)).id;
        await objDraft.files();
        const dicLast = objDraft.all.files.find((dicOne) => dicOne.id === strLast);
        if (lstNew.length === 1 && dicLast && (!strKind || dicLast.kind === strKind)) close(strLast);
        else draw();
      } finally {
        elmBar.hidden = true;
      }
    };
    const elmAll = make("div", { class: "files" }, elmList, elmBar, make("div", { class: "foot" }, button("Cancel", () => close()), button("Upload", async () => take(await pick(TAKES[strKind], true)), "primary", "upload")));
    elmAll.addEventListener("dragover", (objEvent) => {
      objEvent.preventDefault();
      elmAll.classList.add("over");
    });
    elmAll.addEventListener("dragleave", () => elmAll.classList.remove("over"));
    elmAll.addEventListener("drop", (objEvent) => {
      objEvent.preventDefault();
      elmAll.classList.remove("over");
      busy(elmAll, () => take([...objEvent.dataTransfer.files]));
    });
    draw();
    return [elmAll];
  });
}

/** Everything about taking the website along: into a file, and back. */
export async function unpack(objDraft) {
  const [filOne] = await pick(".zip");
  if (!filOne) return;
  const dicSaid = await upload(filOne, null, "/api/design/unpack");
  objDraft.all.files = dicSaid.files;
  objDraft.replace(dicSaid.design);
  say("Imported. Publish it to show it.");
}
