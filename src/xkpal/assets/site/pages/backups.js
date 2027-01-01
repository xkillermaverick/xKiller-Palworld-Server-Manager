/* Copies of the world. */

import { button, card, choice, empty, line, make, open, say, sure, table, tabs } from "/site/dom.js";
import { get, post, save } from "/site/link.js";
import { askWhatReturns } from "/site/pages/recalling.js";
import { ago, count, size, when } from "/site/words.js";

export async function show(elmPage, objSite) {
  const elmBody = make("div", {});
  const blnPaused = objSite.paused; // Then the world can be taken along, and nothing else.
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

  /** Makes a backup the world that events and lessons begin with. */
  async function begin(dicOne) {
    if (!(await sure("Use it as the starting world?", "The timetable can put it back at set times, for events and lessons. It is never deleted by itself.", "Use"))) return;
    await post("/api/backups/start", { id: dicOne.id });
    say("Saved.");
    await read();
  }

  /** Reads a backup to its end. Of a damaged one, what is left can be saved as a new one. */
  async function check(dicOne) {
    const strWhen = when(dicOne.at);
    if ((await post("/api/backups/check", { id: dicOne.id })).whole) return say(`The backup from ${strWhen} is complete.`);
    if (await sure(`The backup from ${strWhen} is damaged`, "What can still be read is saved as a new backup. The damaged one stays as it is.", "Save the rest")) begun(await post("/api/backups/mend", { id: dicOne.id }));
  }

  const elmOne = make("div", {});

  /** Brings one player back, and leaves everybody else as they are. */
  async function recall() {
    const lstPeople = await get("/api/recall/people");
    if (!lstPeople.length) throw new Error("There are no players in this world yet.");
    const elmWho = choice(lstPeople.map((dicOne) => [dicOne.id, `${dicOne.name} (${dicOne.level})`, "no"]), lstPeople[0].id, "Player");
    const blnGo = await open("Bring back one player", (close) => [line("Player", "", elmWho), make("div", { class: "foot" }, button("Cancel", () => close(false)), button("Next", () => close(true), "primary"))]);
    if (!blnGo) return;
    const dicWho = lstPeople.find((dicOne) => dicOne.id === elmWho.value);
    const dicChosen = await askWhatReturns(dicWho.name, await get(`/api/recall/copies?id=${encodeURIComponent(dicWho.id)}`));
    if (!dicChosen) return;
    begun(await post("/api/recall", { id: dicWho.id, ...dicChosen }));
    await offer();
  }

  /** The line for one player, as long as somebody may do it. */
  async function offer() {
    const dicMay = blnWorld && !blnPaused ? await get("/api/recall") : { most: 0 };
    if (dicMay.most === 0) return elmOne.replaceChildren();
    const elmGo = button("Choose a player", recall);
    elmGo.disabled = dicMay.left === 0;
    const elmLeft = dicMay.most ? make("span", { class: "soft" }, `${dicMay.left} left this week`) : null;
    elmOne.replaceChildren(card("", "", line("Bring back one player", "Out of an older copy. Everybody else goes on as they are. The server restarts.", elmLeft, elmGo)));
  }

  let lstAll = [];
  let dicPlan = {}; // What the plan of a rented server allows.
  let strTab = "app";

  /** What can be done with a copy. Palworld's own have to be kept first, because they are deleted after a while. */
  function controls(dicOne) {
    const lstButtons = [];
    if (blnPaused) return dicOne.game ? null : button("Download", () => save(`/api/backups/file?id=${encodeURIComponent(dicOne.id)}`));
    if (dicOne.game) lstButtons.push(button("Keep", async () => begun(await post("/api/backups/keep", { id: dicOne.id }))));
    else lstButtons.push(button("Check", () => check(dicOne)));
    if (!dicOne.game && blnWorld) lstButtons.push(button("Download", () => save(`/api/backups/file?id=${encodeURIComponent(dicOne.id)}`)));
    if (!dicOne.game && blnWorld && !dicOne.start) lstButtons.push(button("Starting world", () => begin(dicOne)));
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
    const lstRoom = blnGame ? [] : [dicPlan.backups && `${lstAll.filter((dicOne) => !dicOne.game).length} of ${count(dicPlan.backups, "backup")}`, dicPlan.disk && `${size(dicPlan.used)} of ${dicPlan.disk} GB`].filter(Boolean);
    const elmRoom = lstRoom.length ? make("div", { class: "foot" }, ...lstRoom.map((strRoom) => make("span", { class: "soft" }, strRoom))) : null;
    elmBody.replaceChildren(card("", "", lstRows.length ? table(lstTitles, lstRows) : elmNone, elmRoom));
  }

  const read = async () => {
    const [lstNew, dicState] = await Promise.all([get("/api/backups"), get("/api/state")]);
    [lstAll, dicPlan] = [lstNew, dicState.plan ?? {}];
    fill();
  };
  const elmTabs = tabs([["app", "This app"], ["game", "Palworld"]], strTab, (strChosen) => ((strTab = strChosen), fill()));
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Backups"), elmTabs, blnPaused ? null : button("Back up now", async () => begun(await post("/api/act", { action: "backup" })), "primary")), elmOne, elmBody);
  await Promise.all([read(), offer()]);
  return objSite.news.on("state", (dicState) => {
    // The list is read again once the app has finished what it was doing.
    if (blnBusy && !dicState.job) read().catch(() => {});
    blnBusy = Boolean(dicState.job);
  });
}
