/* Copies of the world. */

import { button, card, empty, make, say, sure, table } from "/site/dom.js";
import { get, post, save } from "/site/link.js";
import { ago, size, when } from "/site/words.js";

export async function show(elmPage, objSite) {
  const elmBody = make("div", {});
  const blnWorld = objSite.may("world");

  /** Puts a copy back, after asking. */
  async function restore(dicOne) {
    const strText = `The world goes back to ${when(dicOne.at)}. The server stops for it, and the world as it is now is backed up first.`;
    if (await sure("Put this backup back?", strText, "Put it back", true)) say((await post("/api/backups/restore", { id: dicOne.id })).said);
  }

  const read = async () => {
    const lstAll = await get("/api/backups");
    const lstRows = lstAll.map((dicOne) => [
      make("div", { class: "words" }, make("span", {}, when(dicOne.at)), make("small", { class: "soft" }, ago(dicOne.at))),
      dicOne.why,
      size(dicOne.size),
      make("div", { class: "controls" }, blnWorld ? button("Download", () => save(`/api/backups/file?id=${encodeURIComponent(dicOne.id)}`)) : null, blnWorld ? button("Put back", () => restore(dicOne)) : null),
    ]);
    elmBody.replaceChildren(card("", "", lstRows.length ? table(["Made", "Why", "Size", ""], lstRows) : empty("archive", "There is no backup yet", "Make the first one now. It takes a few seconds.")));
  };
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Backups"), button("Back up now", async () => say((await post("/api/act", { action: "backup" })).said), "primary")), elmBody);
  await read();
  let blnBusy = false;
  return objSite.news.on("state", (dicState) => {
    // The list is read again once the app has finished what it was doing.
    if (blnBusy && !dicState.job) read().catch(() => {});
    blnBusy = Boolean(dicState.job);
  });
}
