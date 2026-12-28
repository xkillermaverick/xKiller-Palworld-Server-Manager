/* Copies of the world. */

import { button, card, empty, make, say, sure, table, tabs } from "/site/dom.js";
import { get, post, save } from "/site/link.js";
import { ago, size, when } from "/site/words.js";

export async function show(elmPage, objSite) {
  const elmBody = make("div", {});
  const blnWorld = objSite.may("world");

  /** Puts a copy back, after asking. */
  async function restore(dicOne) {
    const strText = `The world goes back to ${when(dicOne.at)}. The server stops for it, and the world as it is now is backed up first.`;
    if (await sure("Restore this backup?", strText, "Restore", true)) say((await post("/api/backups/restore", { id: dicOne.id })).said);
  }

  let lstAll = [];
  let strTab = "app";

  /** What can be done with a copy. Palworld's own have to be kept first, because they are deleted after a while. */
  function controls(dicOne) {
    const lstButtons = [];
    if (dicOne.game) lstButtons.push(button("Keep", async () => say((await post("/api/backups/keep", { id: dicOne.id })).said)));
    else if (blnWorld) lstButtons.push(button("Download", () => save(`/api/backups/file?id=${encodeURIComponent(dicOne.id)}`)));
    if (blnWorld) lstButtons.push(button("Restore", () => restore(dicOne)));
    return make("div", { class: "controls" }, ...lstButtons);
  }

  /** Shows the copies of the chosen kind. */
  function fill() {
    const blnGame = strTab === "game";
    const lstRows = lstAll
      .filter((dicOne) => dicOne.game === blnGame)
      .map((dicOne) => [
        make("div", { class: "words" }, make("span", {}, when(dicOne.at)), make("small", { class: "soft" }, ago(dicOne.at))),
        ...(blnGame ? [] : [dicOne.why]),
        size(dicOne.size),
        controls(dicOne),
      ]);
    const elmNone = blnGame ? empty("archive", "No copies yet", "Palworld makes them while the server runs.") : empty("archive", "No backups yet", "Make the first one now. It takes a few seconds.");
    const lstTitles = blnGame ? ["Made", "Size", ""] : ["Made", "Why", "Size", ""];
    elmBody.replaceChildren(card("", "", lstRows.length ? table(lstTitles, lstRows) : elmNone));
  }

  const read = async () => {
    lstAll = await get("/api/backups");
    fill();
  };
  const elmTabs = tabs([["app", "This app"], ["game", "Palworld"]], strTab, (strChosen) => ((strTab = strChosen), fill()));
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Backups"), elmTabs, button("Back up now", async () => say((await post("/api/act", { action: "backup" })).said), "primary")), elmBody);
  await read();
  let blnBusy = false;
  return objSite.news.on("state", (dicState) => {
    // The list is read again once the app has finished what it was doing.
    if (blnBusy && !dicState.job) read().catch(() => {});
    blnBusy = Boolean(dicState.job);
  });
}
