/* The other websites on this computer: how they do, their backups, and what is safe to change from afar. */

import { button, card, choice, empty, field, line, make, open, picture, say, sure, table, toggle } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { ago, size, when } from "/site/words.js";

const PILLS = { Running: "good", Starting: "info", Problem: "error" };
const DAYS = [["0", "Never"], ["1", "Every day"], ["7", "Every week"]];

const KEEP = [["all", "Everything"], ["small", "All but new main versions"], ["", "Nothing"]];

/** A question about one website. */
const about = (strWhat, dicOne) => `/api/websites/${strWhat}?id=${encodeURIComponent(dicOne.id)}`;

/** A window with only a way out. */
const read = (strTitle, ...lstInside) => open(strTitle, (close) => [...lstInside, make("div", { class: "foot" }, button("Done", () => close(), "primary"))]);

/** Asks for the changes to a website. Gives them, or null. */
function edit(dicOne, lstPhps) {
  return open("Edit website", (close) => {
    const dicNew = {};
    const objName = field("Name", { value: dicOne.name, maxlength: 60, oninput: (objEvent) => (dicNew.name = objEvent.target.value) });
    const number = (strKey, strLabel, strUnit, intMin, intMax) => line(strLabel, strUnit, make("input", { type: "number", class: "field number", "aria-label": strLabel, value: dicOne[strKey], min: intMin, max: intMax, oninput: (objEvent) => (dicNew[strKey] = Number(objEvent.target.value)) }));
    const flag = (strKey, strLabel, strHelp) => line(strLabel, strHelp, toggle(dicOne[strKey], strLabel, (blnOn) => void (dicNew[strKey] = blnOn)));
    const lists = (strKey, strLabel, lstChoices, fncValue) => line(strLabel, "", choice(lstChoices, String(dicOne[strKey]), strLabel, (strValue) => void (dicNew[strKey] = fncValue(strValue))));
    // A choice from the app that is not in the list stays as it is.
    const lstDays = DAYS.some(([strDay]) => strDay === String(dicOne.copy_days)) ? DAYS : [...DAYS, [String(dicOne.copy_days), `Every ${dicOne.copy_days} days`]];
    const lstPhp = lstPhps.some(([strId]) => strId === dicOne.php) ? lstPhps : [...lstPhps, [dicOne.php, dicOne.runs[0] || dicOne.php]];
    return [
      objName.elmAll,
      make(
        "div",
        {},
        lists("php", "PHP", lstPhp, String),
        lists("copy_days", "Automatic backups", lstDays, Number),
        dicOne.press ? line("Keep WordPress up to date", "Its plug-ins and themes too. A backup is made first.", choice(KEEP, dicOne.keep_new, "Keep WordPress up to date", (strValue) => void (dicNew.keep_new = strValue))) : null,
        flag("home", "Open in this network", "Phones and other computers at home can open it."),
        flag("first_page", "Short addresses", "The first page answers for every address, as WordPress wants it."),
        number("upload_mb", "Largest upload", "MB", 1, 20480),
        dicOne.php ? [number("memory_mb", "Memory for a page", "MB", 32, 8192), number("seconds", "Time for a page", "seconds", 5, 3600), number("workers", "Pages at once", "", 1, 64)] : null,
      ),
      make("small", { class: "soft" }, "Folder, address and database are changed in the app."),
      make("div", { class: "foot" }, button("Cancel", () => close()), button("Save", () => close(dicNew), "primary")),
    ];
  });
}

export async function show(elmPage) {
  const elmList = make("div", {});
  let dicAll = null;
  let blnBusy = false;
  let strDrawn = "";

  /** The backups of a website, and the way back to one. */
  async function backups(dicOne) {
    const { copies: lstCopies } = await get(about("copies", dicOne));
    const restore = async (dicCopy, close) => {
      close();
      if (!(await sure("Restore this backup?", "The website is backed up first. Nobody can open it until this is done.", "Restore", true))) return;
      say((await post("/api/websites/restore", { id: dicOne.id, copy: dicCopy.id })).said);
      await fresh();
    };
    await open(dicOne.name, (close) => [
      lstCopies.length
        ? table(
            ["Made", "Why", "Size", ""],
            lstCopies.map((dicCopy) => [when(dicCopy.at), dicCopy.why, size(dicCopy.size), make("div", { class: "controls" }, button("Restore", () => restore(dicCopy, close)))]),
          )
        : empty("archive", "No backups yet"),
      make(
        "div",
        { class: "foot" },
        button("Done", () => close()),
        button(
          "Back up now",
          async () => {
            say((await post("/api/websites/copy", { id: dicOne.id })).said);
            close();
            await fresh();
          },
          "primary",
        ),
      ),
    ]);
  }

  /** What looks wrong in its folder. */
  async function check(dicOne) {
    const { found: lstFound, wrong: lstWrong } = await get(about("check", dicOne));
    const finding = (dicFound) => make("div", { class: "line" }, make("div", { class: "words" }, make("span", { class: `pill ${dicFound.bad ? "error" : "warning"}` }, dicFound.title || dicFound.text), dicFound.title ? make("small", { class: "soft" }, dicFound.text) : null, dicFound.path ? make("small", { class: "soft", translate: "no" }, dicFound.path) : null));
    const part = (strTitle, lstAll, strFine) => card(strTitle, "", ...(lstAll.length ? lstAll.map(finding) : [make("p", { class: "pill good" }, strFine)]));
    await read("Security", part("Files", lstFound, "Nothing suspicious was found."), part("Permissions", lstWrong, "Only you can change the files."));
  }

  /** Updates a WordPress with everything in it. */
  async function renew(dicOne) {
    say((await post("/api/websites/renew", { id: dicOne.id })).said);
    await fresh();
  }

  /** The last errors of its PHP. */
  async function errors(dicOne) {
    const { lines: lstLines } = await get(about("errors", dicOne));
    const elmLog = make("pre", { class: "log", tabindex: "0" }, lstLines.join("\n"));
    const objShown = read("Errors", elmLog);
    elmLog.scrollTop = elmLog.scrollHeight;
    await objShown;
  }

  /** Changes a website. */
  async function change(dicOne) {
    const dicNew = await edit(dicOne, dicAll.phps);
    if (!dicNew || !Object.keys(dicNew).length) return;
    say((await post("/api/websites/save", { id: dicOne.id, site: dicNew })).said);
    await fresh();
  }

  /** One website with its state and everything that can be done with it. */
  function entry(dicOne) {
    const blnWorking = dicAll.busy && dicAll.for === dicOne.id;
    const lstWords = [
      make("strong", { translate: "no" }, dicOne.name),
      blnWorking ? make("span", { class: "pill info" }, dicAll.busy) : make("span", { class: `pill ${PILLS[dicOne.state] || ""}` }, dicOne.state),
      dicOne.why ? make("small", { class: "soft" }, dicOne.why) : null,
      dicOne.address ? make("a", { href: dicOne.address, target: "_blank", rel: "noopener", translate: "no" }, dicOne.address.replace("https://", "")) : null,
      dicOne.runs.length ? make("small", { class: "soft", translate: "no" }, dicOne.runs.join(", ")) : null,
      make("small", { class: "soft" }, dicOne.saved ? `Last backup: ${ago(dicOne.saved)}` : "No backups yet"),
    ];
    const turn = async (blnOn) => {
      await post("/api/websites/turn", { id: dicOne.id, on: blnOn });
      await fresh();
    };
    return make(
      "div",
      { class: "line plan bare" },
      make("div", { class: "words" }, ...lstWords),
      make(
        "div",
        { class: "controls" },
        picture("archive", "Backups", () => backups(dicOne)),
        picture("shield-check", "Security", () => check(dicOne)),
        dicOne.press && dicOne.state === "Running" ? picture("refresh-cw", "Update WordPress", () => renew(dicOne)) : null,
        dicOne.errors ? picture("circle-alert", "Errors", () => errors(dicOne)) : null,
        picture("pencil", "Edit", () => change(dicOne)),
        toggle(dicOne.on, dicOne.name, turn),
      ),
    );
  }

  /** Reads everything again and draws it. */
  async function fresh() {
    dicAll = await get("/api/websites");
    // A job that has ended since the last look says how it went.
    if (blnBusy && !dicAll.busy) say(dicAll.note, !dicAll.well);
    blnBusy = Boolean(dicAll.busy);
    // Drawn again only when something is different, so that nobody loses the button under the finger.
    const strNow = JSON.stringify([dicAll, dicAll.sites.map((dicOne) => ago(dicOne.saved))]);
    if (strNow === strDrawn) return;
    strDrawn = strNow;
    elmList.replaceChildren(...(dicAll.sites.length ? dicAll.sites.map(entry) : [empty("panels-top-left", "No websites yet", "Add the first one in the app.")]));
  }

  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Other websites")), card("", "", elmList));
  await fresh();
  const intAgain = setInterval(() => document.hidden || document.querySelector("dialog") || fresh().catch(() => {}), 3000);
  return () => clearInterval(intAgain);
}
