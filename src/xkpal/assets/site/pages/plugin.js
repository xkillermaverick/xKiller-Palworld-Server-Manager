/* A page that somebody else made. It runs in a closed frame and can only ask for what it was given.
 *
 * The frame sends {id, ask, with} and gets {id, answer} or {id, problem} back. The news it may hear comes as {news, what}.
 */

import { card, empty, make } from "/site/dom.js";
import { get, post } from "/site/link.js";

// What a plug-in can ask for, and the right it needs. Everything else is refused here, whoever is signed in.
const QUESTIONS = {
  state: ["view", () => get("/api/state")],
  graph: ["view", () => get("/api/graph")],
  players: ["view", () => get("/api/players")],
  events: ["events", () => get("/api/events")],
  say: ["talk", (dicWith) => act("say", dicWith)],
  save: ["save", () => act("save", {})],
  backup: ["save", () => act("backup", {})],
  start: ["power", () => act("start", {})],
  stop: ["power", (dicWith) => act("stop", dicWith)],
  restart: ["power", (dicWith) => act("restart", dicWith)],
  kick: ["kick", (dicWith) => act("kick", dicWith)],
  command: ["command", (dicWith) => act("command", dicWith)],
};
const NEWS = { state: "view", players: "view", event: "events" };

const act = (strAction, dicWith) => post("/api/act", { action: strAction, with: dicWith });

export async function show(elmPage, objSite, dicPlugin) {
  const may = (strRight) => dicPlugin.rights.includes(strRight);
  const elmFrame = make("iframe", { title: dicPlugin.name, sandbox: "allow-scripts", src: `/plug-ins/${dicPlugin.id}/${dicPlugin.page}`, referrerpolicy: "no-referrer" });
  const tell = (dicWhat) => elmFrame.contentWindow?.postMessage(dicWhat, "*");
  let intRunning = 0;

  /** Answers one question of the frame. */
  async function hear(objEvent) {
    // Only this frame is heard. Anything else that sends messages is ignored.
    if (objEvent.source !== elmFrame.contentWindow || typeof objEvent.data !== "object" || !objEvent.data) return;
    const { id: varId, ask: strAsk, with: dicWith } = objEvent.data;
    const [strRight, fncAnswer] = Object.hasOwn(QUESTIONS, strAsk) ? QUESTIONS[strAsk] : [];
    if (!fncAnswer || !may(strRight)) tell({ id: varId, problem: "This is not allowed." });
    else if (intRunning >= 4) tell({ id: varId, problem: "Too many questions at once." });
    else {
      intRunning += 1;
      try {
        tell({ id: varId, answer: await fncAnswer(dicWith && typeof dicWith === "object" ? { ...dicWith } : {}) });
      } catch (objError) {
        tell({ id: varId, problem: objError.message });
      } finally {
        intRunning -= 1;
      }
    }
  }

  addEventListener("message", hear);
  const lstLeave = Object.entries(NEWS)
    .filter(([, strRight]) => may(strRight))
    .map(([strKind]) => objSite.news.on(strKind, (varWhat) => tell({ news: strKind, what: varWhat })));
  elmPage.append(make("div", { class: "top" }, make("h1", { translate: "no" }, dicPlugin.name)), dicPlugin.rights.length ? elmFrame : card("", "", empty("lock", "This plug-in needs a right you do not have")));
  return () => {
    removeEventListener("message", hear);
    for (const fncLeave of lstLeave) fncLeave();
  };
}
