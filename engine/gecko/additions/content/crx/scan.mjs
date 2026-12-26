/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Finds browser functions in an extension's scripts. This is a text search, not
 * an analysis of the program. The same as features/crx-bridge/code_scan.py.
 */

// Every object has these.
const COMMON = [
  "constructor",
  "hasOwnProperty",
  "isPrototypeOf",
  "propertyIsEnumerable",
  "toLocaleString",
  "toString",
  "valueOf",
];

/** Whether this place is in a comment that began with the line. */
function isInComment(text, position) {
  const before = text.slice(Math.max(0, position - 200), position);
  const start = before.lastIndexOf("\n") + 1;
  const line = before.slice(start);
  const [comment, slashes] = line.match(/^\s*(?:(\/\/)|\/?\*)/) ?? [];
  return !!start && !!comment && (!!slashes || !line.includes("*/"));
}

// There is no white space after a dot: "It needs chrome.storage. The rest ..."
// is a sentence. "chrome.storage.${area}" has no name either.
const CHAIN =
  /(?<![\w$-])(?:chrome|browser)((?:\s*\??\.(?!\$\{)[A-Za-z_$][\w$]*){1,4})(\s*(?:\?\.)?\()?/g;

// "chrome.tabs.Tab" stands for a type, in a comment. But
// "chrome.runtime.PlatformOs.MAC" is a value.
const TYPE = /^[A-Z]\w*[a-z]\w*$/;

// How scripts look for a function before they use it
const TEST_AFTER = /\s*(?:\)\s*)*(?:&&|\|\||\?(?!\.)|[!=]=)/y;
const TEST_BEFORE =
  /(?:!|\btypeof\s+|(?:&&|\|\||\b(?:if|Boolean)\s*\()\s*)[\w$.?]*$/;
const USE_AFTER = /\s*(?:\?\.)?[(\[]|\s*\??\./y;
const TEST_IN =
  /["']([A-Za-z_$][\w$]*)["']\s+in\s+(?:[\w$]+\.)?(?:chrome|browser)\b((?:\s*\??\.[A-Za-z_$][\w$]*){0,3})/g;
const TEST_OWN = /\s*\(\s*["']([A-Za-z_$][\w$]*)["']/y;

const matchAt = (pattern, text, position) => {
  pattern.lastIndex = position;
  return pattern.exec(text);
};

/** The names that a script looks for at this place, where it says `chain`. */
function* testsAt(text, start, end, chain) {
  for (const { index } of chain.matchAll(/\?\./g)) {
    if (index) {
      yield chain.slice(0, index); // "chrome.offscreen?.createDocument()"
    }
  }
  const own = chain.endsWith(".hasOwnProperty") && matchAt(TEST_OWN, text, end);
  if (own) {
    yield chain.slice(0, chain.lastIndexOf(".") + 1) + own[1];
  } else if (
    text.startsWith("?.", end) ||
    matchAt(TEST_AFTER, text, end) ||
    (TEST_BEFORE.test(text.slice(Math.max(0, start - 40), start)) &&
      !matchAt(USE_AFTER, text, end))
  ) {
    yield chain;
  }
}

export class Scanner {
  #compatibility;
  #missing;

  constructor(compatibility) {
    this.#compatibility = compatibility;
    // Functions that are known to be missing are also found behind another
    // name for `chrome`.
    const names = [...compatibility.apis].flatMap(([api, { unsupported }]) =>
      unsupported.map(
        member => `${api.replace(".", "\\.")}\\s*\\??\\.${member}`
      )
    );
    this.#missing = new RegExp(`\\.(${names.sort().join("|")})\\b`, "g");
  }

  /**
   * The browser functions that a script mentions, and those that it looks for
   * before it uses them. Both sorted:
   * [["devtools.panels.create", "offscreen.createDocument"], ["offscreen"]]
   */
  scan(script) {
    const text = `\n${script}`;
    const names = new Set();
    const checks = [];
    for (const match of text.matchAll(this.#missing)) {
      const { index } = match;
      if (!isInComment(text, index)) {
        const chain = match[1].replace(/\s/g, "");
        names.add(chain.replaceAll("?", ""));
        const end = index + match[0].length;
        checks.push(...testsAt(text, index, end, chain));
      }
    }
    for (const { 1: name, 2: object, index } of text.matchAll(TEST_IN)) {
      if (!isInComment(text, index)) {
        checks.push(`${object.replace(/\s/g, "")}.${name}`);
      }
    }
    for (const match of text.matchAll(CHAIN)) {
      const { index } = match;
      if (isInComment(text, index)) {
        continue;
      }
      const chain = match[1].replace(/\s/g, "");
      const end = index + match[0].length - (match[2]?.length ?? 0);
      checks.push(...testsAt(text, index, end, chain));
      const name = this.#nameOf(chain.replaceAll("?", "").slice(1), {
        isChrome: match[0].startsWith("chrome"),
        isCall: !!match[2],
      });
      if (name) {
        names.add(name);
      }
    }
    const unique = new Set(
      checks.map(check => check.replaceAll("?", "").replace(/^\./, ""))
    );
    return [[...names].sort(), [...unique].sort()];
  }

  /** The name to report for "tabs.query.bind", or null for something else. */
  #nameOf(chain, { isChrome, isCall }) {
    const { known } = this.#compatibility;
    const [namespace, member] = this.#compatibility.split(chain);
    const parts = member.split(".");
    // Other programs use the name "browser" for all kinds of things.
    if (!namespace) {
      // "chrome.google.com" in an address isn't an API, but
      // "chrome.brandNew.call()" is.
      return isChrome &&
        isCall &&
        parts.length >= 2 &&
        !COMMON.includes(parts[1])
        ? parts.slice(0, 2).join(".")
        : null;
    }
    if (known.has(`${namespace}.${member}`)) {
      return `${namespace}.${member}`;
    }
    const name = `${namespace}.${parts[0]}`;
    if (
      !member ||
      COMMON.includes(parts[0]) ||
      (parts.length == 1 && TYPE.test(member))
    ) {
      return null;
    }
    return isChrome ||
      known.has(namespace) ||
      this.#compatibility.exists(name, 2) ||
      this.#compatibility.exists(name, 3)
      ? name
      : null;
  }
}

const IMPORT_SCRIPTS = /\bimportScripts\s*\(/g;
const ARGUMENT =
  /\s*(?:"([^"\\\n]*)"|'([^'\\\n]*)'|`([^`\\$]*)`)\s*(?:,|(?=\)))/y;
const END = /\s*\)/y;

/**
 * The files in a script's importScripts() calls. null stands for files that are
 * only known at run time.
 */
export function* importedNames(script) {
  const text = `\n${script}`;
  for (const call of text.matchAll(IMPORT_SCRIPTS)) {
    if (isInComment(text, call.index)) {
      continue;
    }
    let position = call.index + call[0].length;
    let argument;
    while ((argument = matchAt(ARGUMENT, text, position))) {
      position = ARGUMENT.lastIndex;
      yield argument[1] || argument[2] || argument[3] || "";
    }
    if (!matchAt(END, text, position)) {
      yield null;
    }
  }
}

export const WORKER_EVENTS =
  /(?<![\w$.])(?:(?:self|globalThis)\s*\.\s*)?(?:addEventListener\s*\(\s*["'](?:install|activate|fetch|push|sync|notificationclick)["']|on(?:install|activate|fetch|push)\s*=|skipWaiting\s*\(|clients\s*\.\s*claim\s*\()/;
export const WORKER_FUNCTIONS =
  /(?<![\w$.])(?:(?:self|globalThis)\s*\.\s*)?(?:clients\s*\.\s*(?:matchAll|openWindow)|registration\s*\.\s*(?:showNotification|pushManager))\b/;
