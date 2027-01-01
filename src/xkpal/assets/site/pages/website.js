/* The website for visitors: if it is on, where it is, and the way to the page maker. */

import { HOME, button, card, icon, line, make, toggle } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { mood, sky } from "/site/sky.js";
import { ago, count } from "/site/words.js";

const SCREEN = 1280; // The preview is drawn as wide as a computer and then made smaller.

/** The website as a small picture that is always up to date. */
function preview(dicAll, objSite) {
  const elmFrame = make("div", { class: "website-preview" });
  if (!dicAll.on) {
    elmFrame.append(sky(mood({}), 0, objSite.me.landscape, objSite.me.moves));
    return elmFrame;
  }
  const elmInside = make("iframe", { src: HOME, title: "Preview", tabindex: "-1", "aria-hidden": "true" });
  elmFrame.append(elmInside, make("a", { href: HOME, target: "_blank", rel: "noopener", "aria-label": "Open website" }));
  new ResizeObserver(() => (elmInside.style.scale = String(elmFrame.clientWidth / SCREEN))).observe(elmFrame);
  return elmFrame;
}

export async function show(elmPage, objSite) {
  const elmBody = make("div", { class: "page" });

  async function read() {
    const dicAll = await get("/api/design/about");
    const change = async (blnOn) => {
      await post("/api/design/switch", { on: blnOn });
      await read();
    };
    const publish = async () => {
      await post("/api/design/publish");
      await read();
    };
    const strAt = dicAll.at ? ago(dicAll.at) : "Not yet";
    elmBody.replaceChildren(
      card(
        "",
        "",
        preview(dicAll, objSite),
        line("Show website", dicAll.on ? "" : "Visitors see the sign-in page.", toggle(dicAll.on, "Show website", change)),
        line("Address", "", make("a", { href: dicAll.address, target: "_blank", rel: "noopener", translate: "no" }, dicAll.address)),
        line("Published", count(dicAll.pages, "page"), make("span", { class: "soft" }, strAt)),
        ...(dicAll.changed ? [line("Draft", "Only you see these changes.", button("Publish", publish))] : []),
      ),
    );
  }

  const elmEdit = make("a", { class: "button primary", href: "/control/maker" }, icon("pencil"), make("span", {}, "Edit"));
  elmPage.append(make("div", { class: "top" }, make("h1", {}, "Website"), elmEdit), elmBody);
  await read();
}
