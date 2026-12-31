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
// A space that never breaks belongs to a date, see moment in words.js.
const JOINTS = /(\n+|(?<=[.:?])[^\S\u00a0]+| {2,}| · | → )/;
const BEHIND = /^\{([a-z][a-z0-9_]*)\} ?([^\sa-z{][^{]*[.。])$/;
const LONGEST = 900;
// What stands between a word and which of its meanings is meant.
const MEANING = "¦";
// How many sentences are tried as one text, counted with what stands between them.
const TOGETHER = 11;
// Some languages write these two signs in another way. The file of the language says how.
const ENDS = { ".": "@stop", ":": "@colon" };
// What may stand in a gap with this name. Everything else may be any text.
// The browser writes a moment its own way, such as 31.12.2026. Only a full stop before a new sentence ends it.
const FITS = { duration: "\\d.*?", count: "\\d(?:(?!, ).)*?", when: "(?:[^.]|\\.(?! [A-Z]|$))*?" };

// Korean words such as "is" have two forms: one after a consonant, one after a vowel. See _with_ending in core/language.py.
const ENDING = /([\p{L}\p{N}]?[\p{L}\p{N}]|%)(["'”’」)\]]*)(을\(를\)|이\(가\)|은\(는\)|과\(와\)|와\(과\)|\(으\)로|\(이\)(?=[라나]))/gu;
const FORMS = { "을(를)": ["을", "를"], "이(가)": ["이", "가"], "은(는)": ["은", "는"], "과(와)": ["과", "와"], "와(과)": ["과", "와"], "(으)로": ["으로", "로"], "(이)": ["이", ""] };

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

/** A text without the spaces around it. */
const bare = (strText) => strText.replace(/^ +| +$/g, "");

/** Sorts the texts: plain ones by themselves, and those with gaps by a word that occurs in them. */
function use(dicRead) {
  // The code may add a sentence to another one, with the space between them. It is also found without that space.
  const dicBare = Object.fromEntries(Object.entries(dicRead).map(([strEnglish, strShown]) => [bare(strEnglish), bare(strShown)]));
  // The same goes for a sentence behind a gap that holds another whole sentence.
  for (const [strEnglish, strShown] of Object.entries(dicRead)) {
    const [mchBehind, mchNew] = [strEnglish.match(BEHIND), strShown.match(BEHIND)];
    if (mchBehind && mchNew && mchBehind[1] === mchNew[1]) dicBare[mchBehind[2]] ??= mchNew[2];
  }
  dicTexts = { ...dicBare, ...dicRead };
  dicPatterns = {};
  for (const [strEnglish, strShown] of Object.entries(dicTexts)) {
    if (!strEnglish.match(GAP)) continue;
    const lstWords = strEnglish.replace(GAP, "\0").match(/(?<![\0A-Za-z'])[A-Za-z']+(?![\0A-Za-z'])/g) || [];
    const strWord = lstWords.reduce((strBest, strOne) => (strOne.length > strBest.length ? strOne : strBest), "");
    // "{sent} of {all}" would also fit a whole list with such words in its first part, so a list is no part of it.
    const strAny = strWord.length > 2 ? ".*?" : "(?:(?!, ).)*?";
    const lstParts = strEnglish.split(GAP);
    const setNames = new Set();
    const strRule = lstParts
      .map((strPart, intAt) => {
        if (intAt % 2 === 0) return strPart.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
        if (setNames.has(strPart)) return `\\k<${strPart}>`;
        setNames.add(strPart);
        // "{duration} left" is about time, and "{name} left" about a player: only a length begins with a number.
        // A moment has no full stop in it, so two sentences with a moment in each are never taken for one.
        return `(?<${strPart}>${FITS[strPart.replace(/\d+$/, "")] ?? strAny})`;
      })
      .join("");
    // A gap for a length fits less than any other gap, so that sentence is tried before its twin.
    const intFixed = lstParts.filter((_strPart, intAt) => intAt % 2 === 0).join(" ").length + (strEnglish.includes("{duration}") ? 1 : 0);
    const dicKind = { blnSeveral: JOINTS.test(strEnglish), blnLines: strEnglish.includes("\n") };
    (dicPatterns[strWord] ||= []).push({ rgxEnglish: new RegExp(`^${strRule}$`, "s"), strShown, intFixed, ...dicKind });
  }
}

/** A text the way this person reads it. "Dark¦element" is the word "Dark" with one of its meanings, and nobody sees the bar. */
export function shown(varText) {
  if (typeof varText === "string" && varText.includes(MEANING)) return dicTexts[varText] ?? varText.split(MEANING)[0];
  if (typeof varText !== "string" || !varText || strCode === "en") return varText;
  if (!objSeen.has(varText)) {
    if (objSeen.size > 4000) objSeen.clear();
    const strFound = find(varText);
    objSeen.set(varText, strCode === "ko" ? strFound.replace(ENDING, ending) : strFound);
  }
  return objSeen.get(varText);
}

/** Chooses the Korean form that fits the word before it, or leaves both when it is not clear how that is spoken. */
function ending(strWhole, strBefore, strQuotes, strBoth) {
  const strLast = strBefore.at(-1);
  let blnConsonant;
  let blnL;
  if (strLast >= "가" && strLast <= "힣") {
    const intSound = (strLast.charCodeAt(0) - 0xac00) % 28;
    [blnConsonant, blnL] = [intSound > 0, intSound === 8];
  } else if (/[A-Za-z0-9%]/.test(strLast)) {
    blnL = /[178lL]$/.test(strBefore) || /^[A-Z]?R$/.test(strBefore);
    blnConsonant = blnL || /([036mnMN]|ng|[aeiouc][bckpt])$/.test(strBefore);
  } else return strWhole;
  const [strAfter, strOther] = FORMS[strBoth];
  return strBefore + strQuotes + (!blnConsonant || (blnL && strBoth === "(으)로") ? strOther : strAfter);
}

/** Looks for the whole text first, then for its sentences, then for what stands between commas. */
function find(strText) {
  const lstParts = strText.split(JOINTS);
  // "Start {name}" would also fit two lines that begin with this word, so a title counts for one piece only.
  const strWhole = one(strText, lstParts.length > 1);
  if (strWhole !== null) return strWhole;
  const setDone = joinKnown(lstParts);
  let blnFound = setDone.size > 0;
  for (let intAt = 0; intAt < lstParts.length; intAt += 2) {
    const strNew = lstParts[intAt] && !setDone.has(intAt) && (one(lstParts[intAt]) ?? listed(lstParts[intAt]));
    if (!strNew) continue;
    lstParts[intAt] = strNew;
    blnFound = true;
    if (lstParts[intAt + 1] === " ") lstParts[intAt + 1] = dicTexts["@space"] ?? " ";
  }
  if (!blnFound) return one(strText) ?? strText;
  // A name is not translated, but the colon or the full stop after it is still one of this language.
  for (let intAt = 0; intAt < lstParts.length - 1; intAt += 2) {
    const strPart = lstParts[intAt];
    const strEnd = dicTexts[ENDS[strPart.slice(-1)]];
    if (strEnd === undefined || lstParts[intAt + 1] !== " " || (!strPart.endsWith(":") && strPart.includes(" "))) continue;
    lstParts[intAt] = strPart.slice(0, -1) + strEnd;
    lstParts[intAt + 1] = dicTexts["@space"] ?? " ";
  }
  return lstParts.join("");
}

/** Puts sentences that stand in the file together back into one part, already translated. Says which parts those are. */
function joinKnown(lstParts) {
  const setDone = new Set();
  for (let intAt = 0; intAt < lstParts.length; intAt += 2) {
    for (let intEnd = Math.min(lstParts.length, intAt + TOGETHER); intEnd > intAt + 2; intEnd -= 2) {
      const strNew = one(lstParts.slice(intAt, intEnd).join(""), true);
      if (strNew === null) continue;
      lstParts.splice(intAt, intEnd - intAt, strNew);
      setDone.add(intAt);
      if (lstParts[intAt + 1] === " ") lstParts[intAt + 1] = dicTexts["@space"] ?? " ";
      break;
    }
  }
  return setDone;
}

/** Several things with commas between them, when at least one of them is known. */
function listed(strText) {
  const lstParts = strText.split(", ");
  const lstNew = lstParts.map((strPart) => one(strPart));
  return lstParts.length > 1 && lstNew.some((varNew) => varNew !== null) ? lstNew.map((varNew, intAt) => varNew ?? lstParts[intAt]).join(dicTexts["@comma"] ?? ", ") : null;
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
  return lstFound.map((mchOne) => lstForms["dhms".indexOf(mchOne[2][0])].replace("{n}", mchOne[1])).join("@space" in dicTexts && !lstForms[1].includes(" ") ? "" : " ");
}

/** The unit behind a number, with the gap that belongs there: 30 minutes, but 30分 and 30분. */
export function unit(strUnit) {
  const strShown = shown(strUnit);
  return /^(ja|ko|zh)/.test(strCode) && /[^\x00-\x7f]/.test(strShown) ? strShown : ` ${strShown}`;
}
