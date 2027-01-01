/* The page maker: a page of its own, with the website in the middle and a panel beside it. */

import { HOME, button, choice, icon, make, picture, say, sure } from "/site/dom.js";
import { get, whenSignedOut } from "/site/link.js";
import { learn, shown } from "/site/speech.js";
import { Canvas } from "/site/maker/canvas.js";
import { Draft } from "/site/maker/draft.js";
import { Panel } from "/site/maker/panel.js";

const STATES = { waiting: "Editing…", saving: "Saving…", saved: "Saved", failed: "Not saved", "": "" };

/** Puts the parts of the page maker together. */
async function start() {
  whenSignedOut(() => location.replace("/control"));
  await learn();
  const objDraft = new Draft(await get("/api/design"));
  document.title = shown("Website");

  const elmStage = make("div", { class: "stage" });
  const elmPanel = make("aside", { class: "panel", "aria-label": "Settings" });
  const elmTop = make("header", { class: "maker-top" });
  document.body.className = "maker";
  document.body.replaceChildren(elmTop, make("div", { class: "desk" }, make("main", { class: "ground" }, elmStage), elmPanel));

  const objCanvas = new Canvas(elmStage, objDraft);
  await objCanvas.start();
  const objPanel = new Panel(elmPanel, objDraft, objCanvas);

  /* The bar at the top */

  const elmPages = make("div", { class: "at-page" });
  const elmState = make("span", { class: "saved-state soft", role: "status" });
  const elmUndo = picture("undo-2", "Undo", () => objDraft.undo());
  const elmRedo = picture("redo-2", "Redo", () => objDraft.redo());
  let strLook = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  const lights = () => {
    // A website that is always dark or always light has nothing to switch.
    const { mode: strMode } = objDraft.design.look;
    elmLight.hidden = strMode !== "system";
    objCanvas.light(strMode === "system" ? strLook : strMode);
    elmLight.replaceChildren(icon(strLook === "dark" ? "sun" : "sun-moon"));
  };
  const elmLight = picture("sun-moon", "Light or dark", () => {
    strLook = strLook === "dark" ? "light" : "dark";
    lights();
  });
  const screens = [["computer", "monitor", "Computer"], ["phone", "smartphone", "Phone"]].map(([strSize, strIcon, strWords]) => {
    const elmScreen = picture(strIcon, strWords, () => {
      elmStage.dataset.size = strSize;
      for (const elmOne of screens) elmOne.setAttribute("aria-pressed", String(elmOne === elmScreen));
      requestAnimationFrame(() => objCanvas.mark());
    });
    elmScreen.setAttribute("aria-pressed", String(strSize === "computer"));
    return elmScreen;
  });
  elmStage.dataset.size = "computer";
  const elmPublish = button("Publish", async () => {
    say(await objDraft.publish());
  }, "primary");
  const elmBack = make("a", { class: "picture", href: "/control#website", title: "Back", "aria-label": "Back" }, icon("x"));
  const elmSee = make("a", { class: "picture", target: "_blank", rel: "noopener", title: "Open website", "aria-label": "Open website" }, icon("eye"));
  elmTop.append(make("div", { class: "side-by" }, elmBack, elmPages, elmUndo, elmRedo), make("div", { class: "side-by screens" }, ...screens, elmLight), make("div", { class: "side-by" }, elmState, elmSee, elmPublish));

  const top = () => {
    const own = (strText) => (objDraft.design.own ? strText : shown(strText));
    elmPages.replaceChildren(choice(objDraft.design.pages.map((dicOne) => [dicOne.slug, own(dicOne.title)]), objDraft.page.slug, "Page", (strSlug) => objDraft.open(strSlug)));
    elmSee.href = objDraft.page.slug ? `/page/${objDraft.page.slug}` : HOME;
  };
  const state = () => {
    elmUndo.disabled = !objDraft.back.length;
    elmRedo.disabled = !objDraft.ahead.length;
    elmPublish.disabled = !objDraft.changed;
    elmState.textContent = shown(STATES[objDraft.state]);
    elmState.classList.toggle("wrong", objDraft.state === "failed");
  };

  /* What has to be drawn again after a change */

  const hears = {
    block(strId) {
      objCanvas.redraw(strId);
      // Its live values may be others now.
      if (objDraft.elements[objDraft.block?.kind]?.group !== "Content" || ["discord", "video"].includes(objDraft.block?.kind)) objCanvas.soon();
    },
    typed() {
      if (objPanel.tab === "element") objPanel.again();
    },
    look() {
      lights();
      objCanvas.draw();
      objCanvas.soon(120);
    },
    frame() {
      objCanvas.draw();
      top();
    },
    design() {
      lights();
      objCanvas.draw();
      objCanvas.soon();
      top();
    },
    page() {
      objCanvas.roll.scrollTop = 0;
      objCanvas.draw();
      objCanvas.soon(0);
      top();
      if (objPanel.tab !== "add") objPanel.open("page");
    },
    all() {
      hears.design();
      objPanel.again();
    },
    choice(strFrom) {
      objCanvas.mark();
      if (objDraft.block) objPanel.open("element");
      else if (objPanel.tab === "element") objPanel.open("add");
      if (strFrom === "add") objCanvas.show();
    },
    text(strField) {
      objPanel.open("element");
      const elmBox = elmPanel.querySelector(`[data-box="${CSS.escape(strField)}"]`);
      const elmFold = elmBox?.closest("details");
      if (elmFold) elmFold.open = true;
      elmBox?.focus();
    },
    problem() {
      say(objDraft.problem, true);
    },
  };
  objDraft.on((strWhat, varMore) => {
    hears[strWhat]?.(varMore);
    state();
  });

  /* Keys */

  document.addEventListener("keydown", (objEvent) => {
    const elmAt = objEvent.composedPath()[0];
    if (elmAt.matches?.("input:not([type=checkbox], [type=range]), textarea, select, [contenteditable]") || document.querySelector("dialog[open]")) return;
    const blnMain = objEvent.ctrlKey || objEvent.metaKey;
    const strKey = objEvent.key.toLowerCase();
    const dicKeys = {
      z: blnMain && (() => (objEvent.shiftKey ? objDraft.redo() : objDraft.undo())),
      y: blnMain && (() => objDraft.redo()),
      d: blnMain && objDraft.block && (() => objDraft.copy()),
      s: blnMain && (() => objDraft.save()),
      delete: objDraft.block && (() => objDraft.remove()),
      backspace: objDraft.block && (() => objDraft.remove()),
      escape: () => objDraft.choose(""),
      arrowup: objEvent.altKey && (() => objDraft.nudge(-1)),
      arrowdown: objEvent.altKey && (() => objDraft.nudge(1)),
      enter: elmAt.classList?.contains("block") && (() => objDraft.choose(elmAt.dataset.id, "canvas")),
    };
    if (!dicKeys[strKey]) return;
    objEvent.preventDefault();
    dicKeys[strKey]();
  });
  addEventListener("beforeunload", (objEvent) => {
    if (["waiting", "failed"].includes(objDraft.state)) objEvent.preventDefault();
  });
  elmBack.addEventListener("click", async (objEvent) => {
    if (objDraft.state !== "waiting" && objDraft.state !== "failed") return;
    objEvent.preventDefault();
    const blnSaved = await objDraft.save().then(() => true, () => false);
    if (blnSaved || (await sure("Leave without saving?", "The last changes are lost.", "Leave", true))) {
      objDraft.state = "";
      location.assign(elmBack.href);
    }
  });
  addEventListener("resize", () => objCanvas.mark());

  lights();
  top();
  state();
}

start().catch((objError) => {
  if (!objError.quiet) document.body.replaceChildren(make("p", { class: "none" }, objError.message));
});
