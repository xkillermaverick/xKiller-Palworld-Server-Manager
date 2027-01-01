/* What opens behind the mark: the other servers, every page on a phone, and the links of whoever runs this. */

import { HOME, button, field, icon, make, open, say } from "/site/dom.js";
import { get, post } from "/site/link.js";
import { shown } from "/site/speech.js";

const SIDE = 256; // The logo is made this wide and high, so a photo from a phone does not travel whole.
const LONGEST = 200_000; // What fits into one question, with room for the rest.

/** One line of the menu. It is a link, or does something. */
function line(strIcon, strWords, varDoes, dicMore = {}) {
  const lstInside = [icon(strIcon), make("span", { class: "label", translate: dicMore.own ? "no" : undefined }, strWords), dicMore.now ? icon("check") : null];
  if (typeof varDoes === "string") return make("a", { class: "choice", href: varDoes, target: "_blank", rel: "noopener" }, ...lstInside);
  const elmLine = make("button", { type: "button", class: "choice", "aria-current": dicMore.now ? "true" : undefined }, ...lstInside);
  elmLine.addEventListener("click", varDoes);
  return elmLine;
}

/** Opens the menu. `dicWith` has the title, the chosen server, the pages, and how to turn to another server. */
export async function menu(elmFrom, objSite, { title: strTitle, server: dicServer, pages: lstPages, turnTo }) {
  const dicMe = objSite.me;
  elmFrom.setAttribute("aria-expanded", "true");
  const fncNext = await open(strTitle, (close) => {
    for (const elmPage of lstPages) elmPage.addEventListener("click", () => close());
    const lstServers = dicMe.servers.length > 1 ? dicMe.servers.map((dicOne) => line("server", dicOne.name, () => close(() => turnTo(dicOne.id)), { own: true, now: dicOne.id === dicServer.id })) : [];
    const blnHome = dicMe.home && !dicMe.links.some((dicOne) => dicOne.name === "Website");
    const lstLinks = [blnHome ? line("globe", "Open website", HOME) : null, ...dicMe.links.map((dicOne) => line(dicOne.icon, dicOne.name, dicOne.link))].filter(Boolean);
    const lstMine = dicMe.brand ? [line("gem", "Logo and name", () => close(() => change(objSite)))] : [];
    const lstGroups = [lstServers.length ? [make("h3", {}, "Servers"), ...lstServers] : [], lstLinks, lstMine].filter((lstOne) => lstOne.length);
    return [make("div", { class: "pages" }, ...lstPages), ...lstGroups.flatMap((lstOne, intAt) => (intAt ? [make("hr"), ...lstOne] : lstOne))];
  }, "menu");
  elmFrom.removeAttribute("aria-expanded");
  await fncNext?.();
}

/** Makes a square PNG of any picture, as the text that travels. What is not square stands in the middle. */
async function square(filPicture) {
  const bmpPicture = await createImageBitmap(filPicture).catch(() => null);
  if (!bmpPicture) throw new Error("The picture is not one this app can use.");
  for (let intSide = SIDE; intSide >= 64; intSide /= 2) {
    const elmCanvas = make("canvas", { width: intSide, height: intSide });
    const dblScale = Math.min(intSide / bmpPicture.width, intSide / bmpPicture.height);
    const [dblWide, dblHigh] = [bmpPicture.width * dblScale, bmpPicture.height * dblScale];
    const objPencil = elmCanvas.getContext("2d");
    objPencil.imageSmoothingQuality = "high";
    objPencil.drawImage(bmpPicture, (intSide - dblWide) / 2, (intSide - dblHigh) / 2, dblWide, dblHigh);
    const strData = elmCanvas.toDataURL("image/png");
    if (strData.length < LONGEST) return strData;
  }
  throw new Error("The picture is not one this app can use.");
}

/** Changes the logo, the name and the links at the top left. The app and the loading screens follow with a license. */
async function change(objSite) {
  const dicNow = await get("/api/brand");
  let strLogo = null; // null keeps the logo, "" takes it away.
  const enter = async () => (await (await import("/site/pages/license.js")).enter()) && change(objSite);
  const varDone = await open("Logo and name", (close) => {
    const elmSeen = make("img", { src: dicNow.logo && dicNow.on ? "/images/mark.png" : "", alt: "", hidden: !(dicNow.logo && dicNow.on) });
    const elmFile = make("input", { type: "file", accept: "image/png,image/jpeg,image/webp", hidden: true });
    const btnNone = button("Remove", () => {
      strLogo = "";
      elmSeen.hidden = btnNone.hidden = true;
    });
    btnNone.hidden = !dicNow.logo;
    elmFile.addEventListener("change", async () => {
      if (!elmFile.files.length) return;
      try {
        strLogo = await square(elmFile.files[0]);
        elmSeen.src = strLogo;
        elmSeen.hidden = btnNone.hidden = false;
      } catch (objError) {
        say(objError.message, true);
      }
      elmFile.value = "";
    });
    const dicFields = {
      name: field("Name", { maxlength: 40, value: dicNow.name }),
      website: field("Website", { maxlength: 300, value: dicNow.website, inputmode: "url", placeholder: "example.com" }),
      discord: field("Discord", { maxlength: 300, value: dicNow.discord, inputmode: "url", placeholder: "discord.gg/…" }),
      help: field("Help", { maxlength: 300, value: dicNow.help, placeholder: "help@example.com" }, "A web address or an email address."),
    };
    if (dicNow.may) dicFields.loading = field("Text while it loads", { maxlength: 40, value: dicNow.loading, placeholder: dicNow.name || "Wolf Hosting" }, "On every loading screen, with your logo.");
    const elmMore = dicNow.may ? null : make("p", { class: "soft" }, make("span", {}, "The loading screens and the app itself say xKiller Clan. A commercial license changes that."), " ", button("Enter product key", () => close(enter), "plain"));
    const elmWrong = make("p", { class: "wrong", role: "alert" });
    const elmForm = make(
      "form",
      { method: "dialog", novalidate: true },
      make("div", { class: "logo" }, elmSeen, button("Choose a picture", () => elmFile.click()), btnNone, elmFile),
      ...Object.values(dicFields).map((objOne) => objOne.elmAll),
      elmMore,
      elmWrong,
      make(
        "div",
        { class: "foot" },
        dicNow.on ? button("Turn off", async () => close((await post("/api/brand/off"), true)), "apart") : null,
        button("Cancel", () => close(false)),
        make("button", { type: "submit", class: "button primary" }, "Save"),
      ),
    );
    elmForm.addEventListener("submit", async (objEvent) => {
      objEvent.preventDefault();
      const dicNew = Object.fromEntries(Object.entries(dicFields).map(([strName, objOne]) => [strName, objOne.elmInput.value]));
      if (strLogo !== null) dicNew.logo = strLogo.split(",").pop();
      try {
        await post("/api/brand", dicNew);
        close(true);
      } catch (objError) {
        elmWrong.textContent = shown(objError.message);
      }
    });
    return [elmForm];
  });
  if (typeof varDone === "function") await varDone();
  // The name and the logo stand on the sign-in page, in the browser's tab and on every other page.
  else if (varDone) location.reload();
}
