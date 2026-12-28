// Reads the control panel's own language code without a browser, and answers what it makes of every text it is given.
// tests/test_language.py starts it with the site's file, a language and its texts, and compares the answers.
import { readFileSync } from "node:fs";

const [, , strCode] = process.argv;
const { site, texts, questions } = JSON.parse(readFileSync(0, "utf8"));
globalThis.localStorage = { getItem: () => strCode, setItem() {}, removeItem() {} };
globalThis.document = { documentElement: {} };
globalThis.fetch = async () => ({ ok: true, json: async () => texts });
const { learn, shown } = await import(`data:text/javascript,${encodeURIComponent(site)}`);
await learn();
process.stdout.write(JSON.stringify(questions.map(shown)));
