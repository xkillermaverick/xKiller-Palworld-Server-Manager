/* The mods of the server. */

import { button, card, empty, line, make, picture, say, sure, table, toggle } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { picker, upload } from "/site/pages/sending.js";

export async function show(elmPage) {
  const elmBody = make("div", { class: "page" });
  const elmSending = make("div", { class: "page" });

  const change = async (strPath, dicWhat) => {
    say((await post(strPath, dicWhat)).said);
    await read();
  };

  /** One mod with what can be done to it. */
  function row(dicOne) {
    const remove = async () => (await sure(`Remove ${dicOne.name}?`, "Its files are deleted from the server.", "Remove", true)) && change("/api/mods/remove", { id: dicOne.id });
    return [
      make("div", { class: "words" }, make("span", { translate: "no" }, dicOne.name), make("small", { class: "soft" }, [dicOne.version, dicOne.author && `by ${dicOne.author}`].filter(Boolean).join(" "))),
      dicOne.kind,
      dicOne.ready ? "" : "Not made for servers",
      make("div", { class: "controls" }, dicOne.switch ? toggle(dicOne.on, dicOne.name, (blnOn) => change("/api/mods/switch", { id: dicOne.id, on: blnOn })) : null, dicOne.fixed ? null : picture("trash-2", `Remove ${dicOne.name}`, remove, "bad")),
    ];
  }

  async function read() {
    const dicAll = await get("/api/mods");
    elmBody.replaceChildren(
      card("", "", line("Load mods", "Turns all of them on or off. It counts after the next restart.", toggle(dicAll.allowed, "Load mods", (blnOn) => change("/api/mods/switch", { on: blnOn })))),
      card("", "", dicAll.mods.length ? table(["Mod", "Kind", "Note", ""], dicAll.mods.map(row)) : empty("puzzle", "There are no mods", "Upload a file with a mod. It is checked first, and loads at the next restart.")),
    );
  }

  const lstPicker = picker(elmPage, "Add a mod", ".zip,.7z,.rar,.pak", (lstFiles) => upload(elmSending, lstFiles, (strName) => `/api/mods/upload?name=${encodeURIComponent(strName)}`, read));
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Mods"), ...lstPicker), elmSending, elmBody);
  await read();
}
