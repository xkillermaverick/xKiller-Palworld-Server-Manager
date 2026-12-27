/* The files of the one folder that the host opened. */

import { button, card, empty, form, icon, make, picture, say, sure, table, tabs } from "/site/dom.js";
import { get, post, save } from "/site/link.js";
import { ago, size } from "/site/words.js";
import { picker, upload } from "/site/pages/sending.js";

export async function show(elmPage, objSite) {
  const blnAdd = objSite.may("files_add") && objSite.me.upload;
  const blnRemove = objSite.may("files_remove") && objSite.me.remove;
  const elmBody = make("div", {});
  const elmSending = make("div", { class: "page" });
  const elmPath = make("nav", { class: "crumbs", "aria-label": "Folder" });
  let strPlace = "";
  let strTab = "files";

  const inside = (strName) => (strPlace ? `${strPlace}/${strName}` : strName);
  const change = async (strPath, dicWhat, strWords = "") => {
    say((await post(strPath, dicWhat)).said || strWords);
    await read();
  };

  /** Goes into a folder. */
  async function open(strWhere) {
    const strBefore = strPlace;
    strPlace = strWhere;
    try {
      await read();
    } catch (objError) {
      strPlace = strBefore;
      throw objError;
    }
  }

  async function rename(dicOne) {
    const dicSaid = await form(`Rename ${dicOne.name}`, "", [{ name: "name", label: "New name", value: dicOne.name, maxlength: 200 }], "Rename");
    if (dicSaid && dicSaid.name !== dicOne.name) await change("/api/files/rename", { place: inside(dicOne.name), name: dicSaid.name.trim() }, "Renamed.");
  }

  async function remove(dicOne) {
    if (await sure(`Remove ${dicOne.name}?`, "It goes to the bin, and can be put back from there.", "Remove", true)) await change("/api/files/remove", { place: inside(dicOne.name) }, "It is in the bin.");
  }

  /** One file or folder. */
  function row(dicOne) {
    const elmName = make("button", { type: "button", class: `name ${dicOne.folder ? "folder" : ""}`, translate: "no" }, icon(dicOne.folder ? "folder" : "file"), dicOne.name);
    elmName.addEventListener("click", () => (dicOne.folder ? open(inside(dicOne.name)).catch((objError) => say(objError.message, true)) : save(`/api/files/file?place=${encodeURIComponent(inside(dicOne.name))}`)));
    return [
      elmName,
      dicOne.folder ? "" : size(dicOne.size),
      ago(dicOne.at),
      make("div", { class: "controls" }, blnAdd && blnRemove ? picture("pencil", `Rename ${dicOne.name}`, () => rename(dicOne)) : null, blnRemove ? picture("trash-2", `Remove ${dicOne.name}`, () => remove(dicOne), "bad") : null),
    ];
  }

  /** The way from the first folder to this one. */
  function drawPath() {
    const lstParts = strPlace.split("/").filter(Boolean);
    elmPath.replaceChildren(
      button("Files", () => open(""), "plain"),
      ...lstParts.flatMap((strPart, intAt) => [icon("chevron-right"), button(strPart, () => open(lstParts.slice(0, intAt + 1).join("/")), "plain")]),
    );
    elmPath.hidden = strTab === "bin";
  }

  async function read() {
    if (strTab === "bin") {
      const lstThrown = await get("/api/files/bin");
      const lstRows = lstThrown.map((dicOne) => [
        make("div", { class: "words" }, make("span", {}, dicOne.place), dicOne.replaced ? make("small", { class: "soft" }, "A newer file took its place") : null),
        dicOne.folder ? "Folder" : size(dicOne.size),
        `${ago(dicOne.at)} by ${dicOne.by}`,
        make("div", { class: "controls" }, button("Put back", () => change("/api/files/back", { id: dicOne.id }))),
      ]);
      const clean = async () => (await sure("Empty the bin?", "What is in it is gone for good.", "Empty it", true)) && change("/api/files/empty", {});
      elmBody.replaceChildren(card("", "", lstRows.length ? table(["What", "Size", "Removed", ""], lstRows) : empty("trash-2", "The bin is empty"), lstRows.length ? make("div", { class: "foot" }, button("Empty the bin", clean)) : null));
    } else {
      const lstItems = await get(`/api/files?place=${encodeURIComponent(strPlace)}`);
      elmBody.replaceChildren(card("", "", lstItems.length ? table(["Name", "Size", "Changed", ""], lstItems.map(row)) : empty("folder", "This folder is empty", blnAdd ? "Drop files here, or use the button." : "")));
    }
    drawPath();
  }

  const where = (strName) => `/api/files/upload?place=${encodeURIComponent(strPlace)}&name=${encodeURIComponent(strName)}`;
  const start = (lstFiles) => {
    const filLarge = lstFiles.find((filOne) => filOne.size > objSite.me.largest * 1024 ** 2);
    if (filLarge) say(`${filLarge.name} is too large. The most is ${size(objSite.me.largest * 1024 ** 2)}.`, true);
    else upload(elmSending, lstFiles, where, read);
  };
  const lstTop = [];
  if (blnRemove) {
    lstTop.push(
      tabs([["files", "Files"], ["bin", "Bin"]], strTab, (strChosen) => {
        strTab = strChosen;
        read().catch((objError) => say(objError.message, true));
      }),
    );
  }
  if (blnAdd) {
    const makeFolder = async () => {
      const dicSaid = await form("New folder", "", [{ name: "name", label: "Name", maxlength: 200 }], "Make it");
      if (dicSaid?.name.trim()) await change("/api/files/folder", { place: strPlace, name: dicSaid.name.trim() }, "The folder is there.");
    };
    lstTop.push(button("New folder", makeFolder, "", "plus"), ...picker(elmPage, "Upload", "", start));
  }
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Files"), ...lstTop), elmPath, elmSending, elmBody);
  await read();
}
