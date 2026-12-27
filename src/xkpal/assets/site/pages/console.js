/* What the server writes down, and a line to type commands. */

import { button, make, say } from "/site/dom.js";
import { post } from "/site/link.js";

const MOST = 2000; // Lines that stay on the page.

export async function show(elmPage, objSite) {
  const elmLog = make("div", { class: "log", role: "log", tabindex: "0", "aria-label": "Log of the server" });
  const elmType = make("input", { class: "field", placeholder: "Type a server command, such as Info", "aria-label": "Server command", maxlength: 1000, autocapitalize: "none", spellcheck: "false" });
  const lstTyped = [];
  let intBack = 0;

  /** Adds lines at the end. Somebody who scrolled up to read stays where they are. */
  function add(lstLines, strLook = "") {
    const blnEnd = elmLog.scrollHeight - elmLog.scrollTop - elmLog.clientHeight < 40;
    for (const strLine of lstLines) elmLog.append(make("div", { class: strLook || (/error|fatal|exception/i.test(strLine) ? "bad" : ""), translate: "no" }, strLine));
    while (elmLog.childElementCount > MOST) elmLog.firstChild.remove();
    if (blnEnd) elmLog.scrollTop = elmLog.scrollHeight;
  }

  const elmSend = button("Send", async () => {
    const strText = elmType.value.trim();
    if (!strText) return;
    lstTyped.push(strText);
    intBack = 0;
    add([`> ${strText}`], "typed");
    elmType.value = "";
    try {
      add((await post("/api/act", { action: "command", with: { text: strText } })).said.split("\n"));
    } catch (objError) {
      if (!objError.quiet) add([objError.message], "bad");
    }
  });
  elmType.addEventListener("keydown", (objEvent) => {
    if (objEvent.key === "Enter" && !objEvent.isComposing) elmSend.click();
    // The arrows bring back what was typed before.
    if (objEvent.key === "ArrowUp" || objEvent.key === "ArrowDown") {
      objEvent.preventDefault();
      intBack = Math.max(0, Math.min(lstTyped.length, intBack + (objEvent.key === "ArrowUp" ? 1 : -1)));
      elmType.value = intBack ? lstTyped[lstTyped.length - intBack] : "";
    }
  });
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Console")), elmLog, make("div", { class: "said-by" }, elmType, elmSend));
  const lstLeave = [
    objSite.news.on("log", (lstLines) => add(lstLines)),
    objSite.news.on("log-new", () => {
      elmLog.replaceChildren();
      add(["The server began a new log."], "typed");
    }),
    // After a cut connection the server sends the end of the log again.
    objSite.news.on("link", (blnThere) => blnThere && elmLog.replaceChildren()),
  ];
  objSite.news.open(true);
  return () => {
    for (const fncLeave of lstLeave) fncLeave();
    objSite.news.open(false);
  };
}
