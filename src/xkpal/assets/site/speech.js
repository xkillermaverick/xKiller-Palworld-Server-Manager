/* The site in other languages.
 *
 * It works like core/language.py and reads the same files: the English sentence is looked up at the moment it is shown.
 * Everybody chooses a language for themselves. It is remembered in the browser, and nobody else sees it.
 */

const KEPT = "language";
/** The languages, as the people who speak them write them. */
export const NAMES = {
  en: "English",
  de: "Deutsch",
  es: "Español (España)",
  "es-419": "Español (Latinoamérica)",
  fr: "Français",
  id: "Bahasa Indonesia",
  it: "Italiano",
  ja: "日本語",
  ko: "한국어",
  pl: "Polski",
  "pt-BR": "Português (Brasil)",
  ru: "Русский",
  th: "ไทย",
  tr: "Türkçe",
  vi: "Tiếng Việt",
  "zh-Hans": "简体中文",
  "zh-Hant": "繁體中文",
};
const GAP = /\{([a-z][a-z0-9_]*)\}/g;
const JOINTS = /(\n+|(?<=[.:?])\s+| {2,}| · )/;
const LONGEST = 900;
// Some languages write these two signs in another way. The file of the language says how.
const ENDS = { ".": "@stop", ":": "@colon" };
// What may stand in a gap with this name. Everything else may be any text.
const FITS = { duration: "\\d.*?", when: "[^.]*?" };

let strCode = "en";
let dicTexts = {};
let dicPatterns = {};
const objSeen = new Map();

/** The language that comes closest to one of the browser's, such as de-AT or zh-TW. */
function fitting(strAsked) {
  const [strFirst, ...lstMore] = strAsked.split("-");
  const strMore = lstMore.join("-").toUpperCase();
  if (strFirst === "zh") return /HANT|TW|HK|MO/.test(strMore) ? "zh-Hant" : "zh-Hans";
  if (strFirst === "es") return !strMore || strMore === "ES" ? "es" : "es-419";
  if (strFirst === "pt") return "pt-BR";
  return strFirst in NAMES ? strFirst : null;
}

/** What this person chose, or nothing when the browser decides. */
export const chosen = () => localStorage.getItem(KEPT) || "";

/** The language of the site for this person. */
export const current = () => strCode;

/** Remembers a choice. The page has to be loaded again after it. */
export function choose(strNew) {
  if (strNew) localStorage.setItem(KEPT, strNew);
  else localStorage.removeItem(KEPT);
}

/** Reads the words. Without them the site is in English, so this never stops anybody. */
export async function learn() {
  strCode = chosen() in NAMES ? chosen() : navigator.languages.map(fitting).find(Boolean) || "en";
  document.documentElement.lang = strCode;
  if (strCode === "en") return;
  try {
    const objAnswer = await fetch(`/languages/${strCode}.json`);
    if (objAnswer.ok) use(await objAnswer.json());
  } catch {
    // The connection may be bad. The next time the page is opened it is tried again.
  }
}

/** Sorts the texts: plain ones by themselves, and those with gaps by a word that occurs in them. */
function use(dicRead) {
  dicTexts = dicRead;
  dicPatterns = {};
  for (const [strEnglish, strShown] of Object.entries(dicRead)) {
    if (!strEnglish.match(GAP)) continue;
    const lstParts = strEnglish.split(GAP);
    const setNames = new Set();
    const strRule = lstParts
      .map((strPart, intAt) => {
        if (intAt % 2 === 0) return strPart.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
        if (setNames.has(strPart)) return `\\k<${strPart}>`;
        setNames.add(strPart);
        // "{duration} left" is about time, and "{name} left" about a player: only a length begins with a number.
        // A moment has no full stop in it, so two sentences with a moment in each are never taken for one.
        return `(?<${strPart}>${FITS[strPart.replace(/\d+$/, "")] ?? ".*?"})`;
      })
      .join("");
    const lstWords = strEnglish.replace(GAP, "\0").match(/(?<![\0A-Za-z'])[A-Za-z']+(?![\0A-Za-z'])/g) || [];
    const strWord = lstWords.reduce((strBest, strOne) => (strOne.length > strBest.length ? strOne : strBest), "");
    // A gap for a length fits less than any other gap, so that sentence is tried before its twin.
    const intFixed = lstParts.filter((_strPart, intAt) => intAt % 2 === 0).join(" ").length + (strEnglish.includes("{duration}") ? 1 : 0);
    const dicKind = { blnSeveral: JOINTS.test(strEnglish), blnLines: strEnglish.includes("\n") };
    (dicPatterns[strWord] ||= []).push({ rgxEnglish: new RegExp(`^${strRule}$`, "s"), strShown, intFixed, ...dicKind });
  }
}

/** A text the way this person reads it. */
export function shown(varText) {
  if (typeof varText !== "string" || !varText || strCode === "en") return varText;
  if (!objSeen.has(varText)) {
    if (objSeen.size > 4000) objSeen.clear();
    objSeen.set(varText, find(varText));
  }
  return objSeen.get(varText);
}

/** Looks for the whole text first, then for its sentences, then for what stands between commas. */
function find(strText) {
  const lstParts = strText.split(JOINTS);
  // "Start {name}" would also fit two lines that begin with this word, so a title counts for one piece only.
  const strWhole = one(strText, lstParts.length > 1);
  if (strWhole !== null) return strWhole;
  let blnFound = false;
  for (let intAt = 0; intAt < lstParts.length; intAt += 2) {
    const strNew = lstParts[intAt] && (one(lstParts[intAt]) ?? listed(lstParts[intAt]));
    if (!strNew) continue;
    lstParts[intAt] = strNew;
    blnFound = true;
    if (lstParts[intAt + 1] === " ") lstParts[intAt + 1] = dicTexts["@space"] ?? " ";
  }
  return blnFound ? lstParts.join("") : (one(strText) ?? strText);
}

/** Several things with commas between them, when at least one of them is known. */
function listed(strText) {
  const lstParts = strText.split(", ");
  const lstNew = lstParts.map((strPart) => one(strPart));
  return lstParts.length > 1 && lstNew.some((varNew) => varNew !== null) ? lstNew.map((varNew, intAt) => varNew ?? lstParts[intAt]).join(", ") : null;
}

/** One sentence, or null. Its end and its first letter may differ from the known one. */
function one(strText, blnPieces = false) {
  const strEnd = strText.slice(-1);
  const blnEnds = ".:?".includes(strEnd);
  // A text that stands in the file without its full stop goes before a sentence with gaps that would fit too.
  const blnPlain = blnEnds && !Object.hasOwn(dicTexts, strText) && Object.hasOwn(dicTexts, strText.slice(0, -1));
  const strWhole = blnPlain ? null : known(strText, blnPieces);
  if (strWhole !== null) return strWhole;
  if (blnEnds) {
    const strFound = known(strText.slice(0, -1), blnPieces);
    if (strFound !== null) return strFound + (dicTexts[ENDS[strEnd]] ?? strEnd);
  }
  const strLarge = strText[0].toUpperCase() + strText.slice(1);
  if (strLarge !== strText && strLarge in dicTexts) return strCode === "de" ? dicTexts[strLarge] : dicTexts[strLarge][0].toLowerCase() + dicTexts[strLarge].slice(1);
  return null;
}

/** A sentence that stands in the file, with or without gaps, or a length of time.
 *  A text of several pieces is only the whole of something that has several pieces itself. */
function known(strText, blnPieces = false) {
  if (Object.hasOwn(dicTexts, strText)) return dicTexts[strText];
  const strLength = lasting(strText);
  if (strLength !== null) return strLength;
  if (strText.length > LONGEST) return null;
  const lstFitting = [...new Set(strText.match(/[A-Za-z']+/g) || [])]
    .flatMap((strWord) => (Object.hasOwn(dicPatterns, strWord) ? dicPatterns[strWord] : []))
    .filter(({ blnSeveral, blnLines }) => !blnPieces || (blnSeveral && (blnLines || !strText.includes("\n"))));
  for (const { rgxEnglish, strShown } of lstFitting.sort((objOne, objOther) => objOther.intFixed - objOne.intFixed)) {
    const mchFound = strText.match(rgxEnglish);
    if (mchFound) return strShown.replace(GAP, (strGap, strName) => (strName in mchFound.groups ? inside(mchFound.groups[strName]) : strGap));
  }
  return null;
}

/** What stood in a gap. A single word with a capital is somebody's name and stays as it is. */
function inside(strValue) {
  const blnName = !strValue.includes(" ") && strValue !== strValue.toLowerCase();
  return blnName ? strValue : shown(strValue);
}

/** A length of time, such as 2 hours 5 minutes or 3 h 20 min. */
function lasting(strText) {
  const lstForms = (dicTexts["@lengths"] || "").split("|");
  const lstFound = [...strText.matchAll(/(\d+) ?(days?|hours?|minutes?|seconds?|min|[dhms])(?: |$)/g)];
  if (lstForms.length !== 4 || !lstFound.length || lstFound.map((mchOne) => mchOne[0]).join("") !== strText) return null;
  return lstFound.map((mchOne) => lstForms["dhms".indexOf(mchOne[2][0])].replace("{n}", mchOne[1])).join(" ");
}
