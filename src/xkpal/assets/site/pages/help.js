/* Something is wrong: what the app finds and repairs by itself, and the questions for the owner. */

import { button, card, empty, field, icon, make, say, sure } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { lasting, number, size, when } from "/site/words.js";

export async function show(elmPage) {
  const [elmFound, elmAsk, elmList] = [make("div", {}), make("div", {}), make("div", { class: "page" })];
  const dicTyped = {}; // What was typed into an answer, so that reading again does not lose it.

  /** One thing that is wrong, with its button. */
  function wrong(dicOne) {
    const press = async () => {
      if (dicOne.ask && !(await sure(`${dicOne.button}?`, dicOne.ask, dicOne.button, true))) return;
      say((await post("/api/help/fix", { id: dicOne.id })).said);
      setTimeout(look, 4000);
    };
    return make(
      "div",
      { class: "line trouble" },
      icon("circle-alert"),
      make("div", { class: "words" }, make("span", {}, dicOne.title), dicOne.text ? make("small", { class: "soft" }, dicOne.text) : null, ...dicOne.steps.map((strStep) => make("small", {}, strStep))),
      dicOne.action ? make("div", { class: "controls" }, button(dicOne.button, press)) : null,
    );
  }

  /** Looks at the server. */
  async function look() {
    const lstFound = await get("/api/help/look");
    if (!elmPage.isConnected) return;
    const elmGood = empty("circle-check", "Nothing is wrong with the server", "If you cannot join, update Palworld and start it again.");
    elmFound.replaceChildren(card("What the app found", "", ...(lstFound.length ? lstFound.map(wrong) : [elmGood]), make("div", { class: "foot" }, button("Look again", look))));
  }

  /** The box for a new question. */
  function drawAsk() {
    const { elmInput, elmAll } = field("What is wrong?", { rows: 4, maxlength: 4000 });
    const send = async () => {
      await post("/api/help/ask", { words: elmInput.value });
      say("Sent.");
      drawAsk();
      await read();
    };
    elmAsk.replaceChildren(card("Still not solved?", "What the app found goes along.", elmAll, make("div", { class: "foot" }, button("Ask for help", send, "primary"))));
  }

  /** How the server was at that moment. */
  function numbers(dicFacts, dblAt) {
    return [
      dicFacts.version,
      dicFacts.since ? `Running for ${lasting(dblAt - dicFacts.since)}` : "Not running",
      dicFacts.most ? `${number(dicFacts.players)} of ${number(dicFacts.most)} players` : "",
      dicFacts.frames ? `${number(dicFacts.frames)} FPS` : "",
      dicFacts.memory ? size(dicFacts.memory) : "",
    ].filter(Boolean).join(", ");
  }

  /** One question with its answers. */
  function question(dicOne, blnStaff) {
    const { elmInput, elmAll } = field("Answer", { rows: 2, maxlength: 4000 });
    elmInput.value = dicTyped[dicOne.id] || "";
    elmInput.addEventListener("input", () => (dicTyped[dicOne.id] = elmInput.value));
    const answer = async () => {
      await post("/api/help/say", { id: dicOne.id, words: elmInput.value });
      delete dicTyped[dicOne.id];
      await read();
    };
    const close = async () => {
      await post("/api/help/close", { id: dicOne.id });
      await read();
    };
    const strState = dicOne.closed ? "Closed" : dicOne.waiting ? "Waiting for an answer" : "Answered";
    const elmFacts = make("details", { class: "noted" }, make("summary", {}, "What the app found"), make("p", { class: "soft" }, numbers(dicOne.facts, dicOne.at)), ...dicOne.found.map(([strTitle, strText]) => make("p", {}, make("span", {}, strTitle), strText ? make("small", { class: "soft" }, strText) : null)));
    const lstSaid = dicOne.said.map((dicSaid) => make("div", { class: `said-in ${dicSaid.ours === blnStaff ? "mine" : ""}` }, make("small", { class: "soft" }, make("span", { translate: "no" }, dicSaid.by), " ", when(dicSaid.at)), make("p", { translate: "no" }, dicSaid.text)));
    const elmAll2 = make(
      "details",
      { class: "card question" },
      make("summary", {}, make("span", { class: "words" }, make("strong", { translate: "no" }, blnStaff ? dicOne.name : dicOne.said[0].text.slice(0, 80)), make("small", { class: "soft" }, when(dicOne.at))), make("span", { class: `pill ${dicOne.closed ? "" : dicOne.waiting ? "warning" : "good"}` }, strState)),
      elmFacts,
      ...lstSaid,
      elmAll,
      make("div", { class: "foot" }, dicOne.closed ? null : button("Close", close), button("Send", answer, "primary")),
    );
    elmAll2.open = setOpen.has(dicOne.id);
    elmAll2.addEventListener("toggle", () => (elmAll2.open ? setOpen.add(dicOne.id) : setOpen.delete(dicOne.id)));
    return elmAll2;
  }
  const setOpen = new Set();

  /** Reads the questions. */
  async function read() {
    const { staff: blnStaff, questions: lstAll } = await get("/api/help");
    elmAsk.hidden = blnStaff;
    const elmNone = blnStaff ? card("Questions", "", empty("circle-check", "Nobody asked for help")) : null;
    elmList.replaceChildren(...(lstAll.length ? [make("h2", {}, blnStaff ? "Questions" : "Your questions"), ...lstAll.map((dicOne) => question(dicOne, blnStaff))] : [elmNone].filter(Boolean)));
  }

  drawAsk();
  elmPage.append(make("h1", {}, "Help"), elmFound, elmAsk, elmList);
  await Promise.all([look(), read()]);
}
