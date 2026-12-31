/* Copies of the world. */

import { button, card, empty, make, say, sure, table, tabs } from "/site/dom.js";
import { get, post, save } from "/site/link.js";
import { ago, size, when } from "/site/words.js";

export async function show(elmPage, objSite) {
  const elmBody = make("div", {});
  const blnWorld = objSite.may("world");

  let blnBusy = false;

  /** Says what has begun. The list is read again when it is over, also when it was over before the next news came. */
  function begun(dicAnswer) {
    blnBusy = true;
    say(dicAnswer.said);
  }

  /** Puts a copy back, after asking. */
  async function restore(dicOne) {
    const strText = `The world goes back to ${when(dicOne.at)}. The server stops for it, and the world as it is now is backed up first.`;
    if (await sure("Restore this backup?", strText, "Restore", true)) begun(await post("/api/backups/restore", { id: dicOne.id }));
  }

  /** Reads a backup to its end. Of a damaged one, what is left can be saved as a new one. */
  async function check(dicOne) {
    const strWhen = when(dicOne.at);
    if ((await post("/api/backups/check", { id: dicOne.id })).whole) return say(`The backup from ${strWhen} is complete.`);
    if (await sure(`The backup from ${strWhen} is damaged`, "What can still be read is saved as a new backup. The damaged one stays as it is.", "Save the rest")) begun(await post("/api/backups/mend", { id: dicOne.id }));
  }

  let lstAll = [];
  let strTab = "app";

  /** What can be done with a copy. Palworld's own have to be kept first, because they are deleted after a while. */
  function controls(dicOne) {
    const lstButtons = [];
    if (dicOne.game) lstButtons.push(button("Keep", async () => begun(await post("/api/backups/keep", { id: dicOne.id }))));
    else lstButtons.push(button("Check", () => check(dicOne)));
    if (!dicOne.game && blnWorld) lstButtons.push(button("Download", () => save(`/api/backups/file?id=${encodeURIComponent(dicOne.id)}`)));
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
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Backups"), elmTabs, button("Back up now", async () => begun(await post("/api/act", { action: "backup" })), "primary")), elmBody);
  await read();
  return objSite.news.on("state", (dicState) => {
    // The list is read again once the app has finished what it was doing.
    if (blnBusy && !dicState.job) read().catch(() => {});
    blnBusy = Boolean(dicState.job);
  });
}
