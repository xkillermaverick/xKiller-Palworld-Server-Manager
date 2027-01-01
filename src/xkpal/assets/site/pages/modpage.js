/* The page of one mod: what it is, one button that does everything, and how to do it by hand.
 *
 * The app gets the loaders a mod needs, the mod itself, and restarts the server once. Nexus Mods only gives its files to
 * people who are signed in there, so that one step stays with the person, and the file is enough for the rest.
 */

import { button, card, empty, icon, line, make, say, sure, toggle } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { picker, upload } from "/site/pages/sending.js";
import { ago, count, date, number, size } from "/site/words.js";

const LONG = 700; // Letters of a description that are shown at once.

/** The picture of a mod. It comes through the app, because this page asks no other website for anything. */
export function cover(strSource, strId, blnPicture) {
  const elmCover = make("div", { class: "mod-cover", "aria-hidden": "true" }, icon("puzzle"));
  const fetchIt = async () => {
    const dicOne = await get(`/api/mods/picture?${new URLSearchParams({ source: strSource, id: strId })}`).catch(() => ({}));
    if (dicOne.picture) elmCover.replaceChildren(make("img", { src: dicOne.picture, alt: "" }));
  };
  if (blnPicture) {
    // Only what somebody gets to see is fetched.
    const objEye = new IntersectionObserver((lstSeen) => {
      if (!lstSeen.some((objOne) => objOne.isIntersecting)) return;
      objEye.disconnect();
      fetchIt();
    });
    objEye.observe(elmCover);
  }
  return elmCover;
}

/** A text by a stranger as paragraphs and lists. */
function prose(strText) {
  const lstParts = [];
  let elmList = null;
  for (const strLine of strText.split("\n").map((strOne) => strOne.trim())) {
    if (/^[-•*] ?\S/.test(strLine)) {
      if (!elmList) lstParts.push((elmList = make("ul", {})));
      elmList.append(make("li", { translate: "no" }, strLine.replace(/^[-•*] ?/, "")));
      continue;
    }
    if (!strLine) continue;
    elmList = null;
    lstParts.push(make("p", { translate: "no" }, strLine));
  }
  return lstParts;
}

/** What the author wrote, short at first. */
function about(strAll, strName) {
  // Many authors begin with the name, which stands above it already.
  const strText = strAll.startsWith(`${strName}\n`) ? strAll.slice(strName.length).trim() : strAll;
  const elmText = make("div", { class: "prose" }, ...prose(strText));
  if (strText.length <= LONG) return card("Description", "", elmText);
  elmText.classList.add("short");
  const elmMore = button("Read more", () => (elmText.classList.remove("short"), elmMore.remove()), "plain");
  return card("Description", "", elmText, elmMore);
}

/** A link to another website. */
const away = (strWords, strPage, strLook = "") => make("a", { class: `button ${strLook}`, href: strPage, target: "_blank", rel: "noopener noreferrer" }, strWords);

/** How to do all of it without this app. */
function byHand(lstSteps) {
  const lstShown = lstSteps.map((dicStep) =>
    make("li", {}, make("span", {}, dicStep.words), dicStep.page ? away("Open page", dicStep.page, "plain") : null, dicStep.path ? make("code", {}, dicStep.path) : null),
  );
  return make("details", { class: "card fold" }, make("summary", {}, make("h2", {}, "Install by hand"), icon("chevron-right")), make("ol", { class: "steps" }, ...lstShown));
}

/** Shows the page of one mod. Gives a function for when somebody leaves it. */
export async function show(elmPage, objSite, strSource, strId, strBack) {
  const strAsk = new URLSearchParams({ source: strSource, id: strId }).toString();
  const elmBack = make("a", { class: "back", href: strBack }, icon("chevron-left"), "Mods");
  const elmAll = make("div", { class: "page" }, make("div", { class: "card" }, make("div", { class: "bar waiting" }, make("div", {}))));
  const elmSending = make("div", { class: "page" });
  let [intAgain, intPlayers, blnGone] = [0, 0, false];
  let dicMod = null;
  elmPage.append(elmBack, elmAll);

  const fncDeaf = objSite.news.on("state", (dicState) => (intPlayers = dicState.running ? dicState.players : 0));

  /** Asks before players are sent away for a moment. Nobody is asked when nobody plays. */
  const mayRestart = async (strTitle, strYes) => !dicMod.running || !intPlayers || sure(strTitle, `${count(intPlayers, "player")} online. The server restarts once.`, strYes);
  /** A new version or a loader only goes in while the server is off. */
  const restarts = () => dicMod.running && (dicMod.missing.length > 0 || dicMod.here !== null);

  /** Follows the work until it is over, and then shows what is there now. */
  async function follow(elmState) {
    clearTimeout(intAgain);
    const dicNow = await get(`/api/mods/progress?${strAsk}`).catch(() => null);
    if (blnGone) return;
    if (dicNow === null || dicNow.busy) {
      if (dicNow) {
        // Nothing is asked for twice. A download in the browser can still be swapped for a file.
        elmState.parentElement.classList.toggle("working", !dicNow.waits);
        const elmDone = make("div", {});
        elmDone.style.transform = `scaleX(${(dicNow.percent ?? 0) / 100})`;
        elmState.replaceChildren(make("p", {}, dicNow.words), make("div", { class: `bar ${dicNow.percent === null ? "waiting" : ""}` }, elmDone));
      }
      intAgain = setTimeout(() => follow(elmState), 1000);
      return;
    }
    await read(dicNow.problem);
  }

  /** The part with the buttons: what can be done now. */
  function doing(strProblem) {
    const elmState = make("div", { class: "mod-state", role: "status" });
    // The whole card takes a file that is dropped on it.
    const elmTop = make("section", { class: "card mod-top" });
    const [dicHere, dicBest] = [dicMod.here, dicMod.files.find((dicFile) => dicFile.id === dicMod.best)];
    const blnNewer = dicHere !== null && dicBest !== undefined && dicBest.id !== dicHere.file;
    const blnFits = dicMod.missing.every((dicOne) => dicOne.fits) && dicMod.files.some((dicFile) => !dicFile.no);
    const strNeeds = dicMod.missing.map((dicOne) => dicOne.name).join(", ");

    /** Has the app do all of it. */
    const install = async (dicFile) => {
      const strDo = dicHere ? "Update" : "Install";
      if (restarts() && !(await mayRestart(`${strDo} ${dicMod.name}?`, strDo))) return;
      await post("/api/mods/get", { source: strSource, id: strId, file: dicFile.id });
      await follow(elmState);
    };
    /** Takes the file that somebody got from the website. */
    const bring = async (lstFiles) => {
      if (restarts() && !(await mayRestart(`Install ${dicMod.name}?`, "Install"))) return;
      await upload(elmSending, lstFiles.slice(0, 1), (strName) => `/api/mods/upload?${new URLSearchParams({ name: strName, source: strSource, id: strId })}`, () => follow(elmState));
    };

    const lstButtons = [];
    const lstWords = [];
    if (!blnFits) lstWords.push(strNeeds && !dicMod.missing.every((dicOne) => dicOne.fits) ? `It needs ${strNeeds}, which only works with the Windows version of the server.` : dicMod.files.find((dicFile) => dicFile.no)?.no || "There is nothing to install.");
    else if (dicHere === null || blnNewer) {
      const strVersion = dicBest?.version ?? "";
      if (dicBest?.direct) lstButtons.push(button(!dicHere ? "Install" : strVersion ? `Update to ${strVersion}` : "Update", () => install(dicBest), "primary"));
      else {
        const elmGet = away(`Get it on ${dicMod.site}`, dicBest?.page || dicMod.files[0].page || dicMod.page, "primary");
        // On the computer of the server, the app finds the download by itself.
        if (dicMod.nearby) elmGet.addEventListener("click", () => post("/api/mods/wait", { source: strSource, id: strId, file: dicBest?.id ?? "" }).then(() => follow(elmState), (objError) => say(objError.message, true)));
        lstButtons.push(elmGet, ...picker(elmTop, "Choose the file", ".zip,.7z,.rar,.pak", bring, ""));
        lstWords.push(dicMod.nearby ? "Download it there. It installs by itself." : "Download it there, then choose the file here. The rest happens by itself.");
      }
      if (strNeeds) lstWords.push(`${strNeeds} comes along, because it needs that.`);
      if (restarts()) lstWords.push("The server restarts once.");
    }
    if (strProblem) elmState.append(make("div", { class: "mod-trouble" }, icon("circle-alert"), make("span", {}, strProblem)));
    elmTop.append(
      cover(strSource, strId, dicMod.picture),
      make("div", { class: "words" }, make("h1", { translate: "no" }, dicMod.name), dicMod.author ? make("p", { class: "soft" }, `by ${dicMod.author}`) : null, make("p", { class: `pill ${dicMod.good ? "good" : dicMod.bad ? "warning" : ""}` }, dicMod.fit)),
      make("div", { class: "mod-doing" }, lstButtons.length ? make("div", { class: "controls" }, ...lstButtons) : null, lstWords.length ? make("p", { class: "soft" }, ...lstWords.flatMap((strOne, intAt) => [intAt ? " " : null, make("span", {}, strOne)])) : null, elmState, elmSending),
    );
    return { elmState, elmTop };
  }

  /** What is on the server of it, and the way to take it out again. */
  function there(elmState) {
    const dicHere = dicMod.here;
    if (dicHere === null) return null;
    const change = async (blnOn) => say((await post("/api/mods/switch", { id: dicHere.id, on: blnOn })).said);
    const restart = async () => {
      if (!(await mayRestart("Restart the server?", "Restart"))) return;
      say((await post("/api/act", { action: "restart", with: {} })).said);
      dicHere.loads = false;
      await read();
    };
    const uninstall = async () => {
      const strFiles = "Its files are deleted from the server.";
      if (!(await sure(`Uninstall ${dicMod.name}?`, dicMod.running ? "Its files are deleted from the server. The server restarts once." : strFiles, "Uninstall", true))) return;
      say((await post("/api/mods/remove", { id: dicHere.id })).said);
      await follow(elmState);
    };
    return card(
      "",
      "",
      line("On your server", dicHere.version ? `Version ${dicHere.version}` : "", dicHere.switch ? toggle(dicHere.on, dicMod.name, change) : null, dicHere.id ? button("Uninstall", uninstall) : null),
      dicHere.loads ? line("It loads at the next restart.", "", objSite.may("power") ? button("Restart now", restart) : null) : null,
    );
  }

  /** The files that are not the one behind the large button. */
  function others(elmState) {
    const lstOther = dicMod.files.filter((dicFile) => dicFile.id !== dicMod.best && dicFile.id !== dicMod.here?.file);
    if (!lstOther.length) return null;
    const lstLines = lstOther.map((dicFile) => {
      const strFacts = [dicFile.group, dicFile.version, dicFile.size ? size(dicFile.size) : "", dicFile.at ? date(dicFile.at) : ""].filter(Boolean).join(", ");
      const install = async () => {
        if (restarts() && !(await mayRestart(`Install ${dicFile.name}?`, "Install"))) return;
        await post("/api/mods/get", { source: strSource, id: strId, file: dicFile.id });
        await follow(elmState);
      };
      return line(dicFile.name, dicFile.no || strFacts, dicFile.no ? null : dicFile.direct ? button("Install", install) : away("Open page", dicFile.page));
    });
    return make("details", { class: "card fold" }, make("summary", {}, make("h2", {}, "Other files"), icon("chevron-right")), ...lstLines);
  }

  /** Reads everything again and draws it. */
  async function read(strProblem = "") {
    clearTimeout(intAgain);
    dicMod = await get(`/api/mods/page?${strAsk}`);
    if (blnGone) return;
    const dicBest = dicMod.files.find((dicFile) => dicFile.id === dicMod.best) ?? dicMod.files[0];
    const lstFacts = [
      ["Version", dicBest?.version || dicMod.version],
      ["Size", dicBest?.size ? size(dicBest.size) : ""],
      ["Updated", dicMod.updated || dicBest?.at ? ago(dicMod.updated || dicBest.at) : ""],
      ["Downloads", dicMod.downloads ? number(dicMod.downloads) : ""],
      ["Likes", dicMod.likes ? number(dicMod.likes) : ""],
    ].filter(([, strValue]) => strValue);
    const { elmState, elmTop } = doing(strProblem);
    elmAll.replaceChildren(
      ...[
        elmTop,
        there(elmState),
        lstFacts.length ? make("dl", { class: "card mod-facts" }, ...lstFacts.map(([strName, strValue]) => make("div", {}, make("dt", { class: "soft" }, strName), make("dd", {}, strValue)))) : null,
        dicMod.text || dicMod.summary ? about(dicMod.text || dicMod.summary, dicMod.name) : null,
        dicMod.needs.length ? card("Requirements", "", ...dicMod.needs.map((dicOne) => line(dicOne.name, dicOne.note, dicOne.page ? away("Open page", dicOne.page) : null))) : null,
        others(elmState),
        dicMod.byhand.length ? byHand(dicMod.byhand) : null,
        dicMod.page ? make("p", { class: "mod-foot" }, away(`Open on ${dicMod.site}`, dicMod.page, "plain")) : null,
      ].filter(Boolean),
    );
    const dicNow = await get(`/api/mods/progress?${strAsk}`).catch(() => ({}));
    if (dicNow.busy && !blnGone) await follow(elmState);
  }

  try {
    await read();
  } catch (objError) {
    if (objError.quiet) throw objError;
    elmAll.replaceChildren(make("div", { class: "card" }, empty("puzzle", "This page could not open", objError.message, button("Try again", () => read()))));
  }
  return () => {
    blnGone = true;
    clearTimeout(intAgain);
    fncDeaf();
  };
}
