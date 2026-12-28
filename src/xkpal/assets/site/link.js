/* Talks to the server: questions, uploads and the news it sends by itself. */

import { button, field, make, open } from "/site/dom.js";
import { shown } from "/site/speech.js";

/** Something the server refused, with its own words. `quiet` means the person already knows. */
export class Refused extends Error {
  constructor(strText, intStatus = 0, blnQuiet = false) {
    super(strText);
    this.status = intStatus;
    this.quiet = blnQuiet;
  }
}

// The server that was chosen, when it is not the one this website runs on, and what is asked of it.
const dicChosen = { server: "", passes: new Set() };

/** Chooses the server that everything about a server is asked of. Nothing means the one this website runs on. */
export function use(strServer, lstPasses) {
  dicChosen.server = strServer;
  dicChosen.passes = new Set(lstPasses);
}

/** The address for a question. What is about accounts and the website always stays here. */
function where(strPath) {
  return dicChosen.server && dicChosen.passes.has(strPath.split("?")[0]) ? `/at/${encodeURIComponent(dicChosen.server)}${strPath}` : strPath;
}

let fncSignedOut = () => {};

/** What to do when the sign-in has ended. */
export const whenSignedOut = (fncWhat) => (fncSignedOut = fncWhat);

/** Asks the server for something. When it wants the password again, that is asked for and the question is repeated. */
export async function ask(strWay, strPath, dicWhat = null) {
  const dicAsk = { method: strWay, headers: {}, credentials: "same-origin", cache: "no-store" };
  if (strWay !== "GET") {
    dicAsk.headers = { "Content-Type": "application/json", "X-Palworld-Site": "1" };
    dicAsk.body = JSON.stringify(dicWhat || {});
  }
  let objAnswer;
  try {
    objAnswer = await fetch(where(strPath), dicAsk);
  } catch {
    throw new Refused("The site does not answer.");
  }
  const varSaid = await objAnswer.json().catch(() => ({}));
  if (objAnswer.ok) return varSaid;
  if (objAnswer.status === 401 && varSaid.prove) {
    if (!(await proveAgain())) throw new Refused("", 401, true);
    return ask(strWay, strPath, dicWhat);
  }
  if (objAnswer.status === 401) {
    fncSignedOut();
    throw new Refused("", 401, true);
  }
  throw new Refused(varSaid.problem || `The site answered with ${objAnswer.status}.`, objAnswer.status);
}

export const get = (strPath) => ask("GET", strPath);
export const post = (strPath, dicWhat) => ask("POST", strPath, dicWhat);

/** Asks for the password once more, before something important. */
function proveAgain() {
  return open("Confirm your password", (close) => {
    const { elmInput, elmAll } = field("Password", { type: "password", autocomplete: "current-password" });
    const elmWrong = make("p", { class: "wrong", role: "alert" });
    const elmForm = make("form", { method: "dialog" }, elmAll, elmWrong);
    elmForm.append(make("div", { class: "foot" }, button("Cancel", () => close(false)), make("button", { type: "submit", class: "button primary" }, "Continue")));
    elmForm.addEventListener("submit", async (objEvent) => {
      objEvent.preventDefault();
      try {
        await post("/api/prove", { password: elmInput.value });
        close(true);
      } catch (objError) {
        elmWrong.textContent = shown(objError.message);
        elmInput.select();
      }
    });
    return [elmForm];
  });
}

/** Sends a file. `fncMoved` hears how much of it arrived. */
export function send(strPath, filWhat, fncMoved, objStop = null) {
  return new Promise((fncDone, fncFailed) => {
    // fetch cannot say how far an upload is, so this one uses the older way.
    const objLink = new XMLHttpRequest();
    objLink.open("PUT", where(strPath));
    objLink.setRequestHeader("X-Palworld-Site", "1");
    objLink.setRequestHeader("Content-Type", "application/octet-stream");
    objLink.upload.addEventListener("progress", (objEvent) => fncMoved(objEvent.loaded, objEvent.total || filWhat.size));
    objLink.addEventListener("load", () => {
      let dicSaid = {};
      try {
        dicSaid = JSON.parse(objLink.responseText);
      } catch {
        /* The words below say enough. */
      }
      if (objLink.status === 200) fncDone(dicSaid);
      else fncFailed(new Refused(dicSaid.problem || `The upload was refused with ${objLink.status}.`, objLink.status));
    });
    objLink.addEventListener("error", () => fncFailed(new Refused("The upload was cut off.")));
    objLink.addEventListener("abort", () => fncFailed(new Refused("", 0, true)));
    objStop?.addEventListener("abort", () => objLink.abort());
    objLink.send(filWhat);
  });
}

/** Saves a file of the server on this computer or phone. */
export function save(strPath) {
  const elmLink = make("a", { href: where(strPath), download: "" });
  document.body.append(elmLink);
  elmLink.click();
  elmLink.remove();
}

/** The news of the server. Pages say what they want to hear, and get the last of it at once. */
export class News {
  constructor() {
    this.dicEars = {};
    this.dicLast = {};
    this.objSource = null;
    this.blnLog = false;
    this.intAgain = 0;
  }

  /** Hears one kind of news. Gives a function that ends it. */
  on(strKind, fncHear) {
    (this.dicEars[strKind] ??= new Set()).add(fncHear);
    if (strKind in this.dicLast) fncHear(this.dicLast[strKind]);
    return () => this.dicEars[strKind].delete(fncHear);
  }

  tell(strKind, varWhat) {
    if (strKind === "state" || strKind === "players" || strKind === "link") this.dicLast[strKind] = varWhat;
    for (const fncHear of this.dicEars[strKind] || []) fncHear(varWhat);
  }

  /** Opens the connection. With `blnLog` the lines of the server's log come along. */
  open(blnLog = this.blnLog) {
    this.close();
    this.blnLog = blnLog;
    this.objSource = new EventSource(where(`/api/live${blnLog ? "?log=1" : ""}`));
    this.objSource.addEventListener("open", () => this.tell("link", true));
    for (const strKind of ["state", "players", "event", "log", "log-new", "transfers"]) {
      this.objSource.addEventListener(strKind, (objEvent) => this.tell(strKind, JSON.parse(objEvent.data)));
    }
    this.objSource.addEventListener("error", () => {
      this.tell("link", false);
      // The browser tries again by itself, unless the server said no. Then this finds out why.
      if (this.objSource?.readyState === EventSource.CLOSED) {
        clearTimeout(this.intAgain);
        this.intAgain = setTimeout(async () => {
          await get("/api/me").then(() => this.open(), () => {});
          if (this.objSource?.readyState === EventSource.CLOSED) this.objSource.dispatchEvent(new Event("error"));
        }, 5000);
      }
    });
  }

  /** Begins anew with another server. Nothing of the one before may show up on its pages. */
  turn() {
    this.dicLast = {};
    this.open(false);
  }

  close() {
    clearTimeout(this.intAgain);
    this.objSource?.close();
    this.objSource = null;
  }
}
