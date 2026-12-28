/* Text with a little formatting: **bold**, *slanted*, [words](link), # headings, > quotes, and lists.
 *
 * It is made piece by piece, never as HTML, so whatever somebody types can only ever be text.
 */

import { make } from "/site/dom.js";

const INSIDE = /(\*\*[^*\n]+\*\*|\*[^*\n]+\*|`[^`\n]+`|\[[^\]\n]+\]\([^)\s]+\)|https?:\/\/[^\s<>()]+[^\s<>().,;:!?])/g;

/** One element with a text that is shown just as it is. */
export function put(strTag, dicLook, ...lstInside) {
  const elmNew = make(strTag, dicLook);
  elmNew.append(...lstInside.filter((varOne) => varOne !== null && varOne !== undefined && varOne !== ""));
  return elmNew;
}

/** The pieces of one line. `follow` makes a link lead somewhere. */
function pieces(strLine, follow) {
  return strLine.split(INSIDE).map((strPart, intAt) => {
    if (intAt % 2 === 0) return strPart;
    if (strPart.startsWith("**")) return put("strong", {}, strPart.slice(2, -2));
    if (strPart.startsWith("*")) return put("em", {}, strPart.slice(1, -1));
    if (strPart.startsWith("`")) return put("code", {}, strPart.slice(1, -1));
    const [, strWords, strLink] = strPart.match(/^\[([^\]]+)\]\(([^)]+)\)$/) || [null, strPart, strPart];
    return follow(put("a", {}, strWords), strLink);
  });
}

/** Turns a text into paragraphs, headings, quotes and lists. */
export function format(strText, follow) {
  const lstDone = [];
  for (const strPart of strText.split(/\n{2,}/)) {
    let elmList = null;
    let elmWords = null;
    for (const strLine of strPart.split("\n")) {
      const [, strMark, strRest] = strLine.match(/^\s*(#{1,3}|[-*•]|\d{1,3}[.)]|>)\s+(.*)$/) || [null, "", strLine];
      if (/^([-*•]|\d)/.test(strMark)) {
        const strTag = /^\d/.test(strMark) ? "ol" : "ul";
        if (elmList?.localName !== strTag) lstDone.push((elmList = put(strTag, {})));
        elmList.append(put("li", {}, ...pieces(strRest, follow)));
        elmWords = null;
        continue;
      }
      elmList = null;
      if (strMark) {
        lstDone.push(put(strMark === ">" ? "blockquote" : `h${Math.min(4, strMark.length + 1)}`, {}, ...pieces(strRest, follow)));
        elmWords = null;
      } else if (elmWords) {
        elmWords.append(make("br"), ...pieces(strLine, follow));
      } else if (strLine.trim()) {
        lstDone.push((elmWords = put("p", {}, ...pieces(strLine, follow))));
      }
    }
  }
  return lstDone;
}
