/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Finds browser functions in an extension's scripts. This is a text search, not
 * an analysis of the program. The same as features/crx-bridge/code_scan.py.
 */

const CHAIN =
  /(?<![\w$-])(?:chrome|browser)((?:\s*\??\.\s*[A-Za-z_$][\w$]*){1,4})(\s*(?:\?\.)?\()?/g;

export class Scanner {
  #compatibility;
  #missing;

  constructor(compatibility) {
    this.#compatibility = compatibility;
    // Functions that are known to be missing are also found behind another
    // name for `chrome`.
    const names = [...compatibility.apis].flatMap(([api, { unsupported }]) =>
      unsupported.map(
        member => `${api.replace(".", "\\.")}\\s*\\.\\s*${member}`
      )
    );
    this.#missing = new RegExp(`\\.\\s*(${names.sort().join("|")})\\b`, "g");
  }

  /** The browser functions that a script mentions, sorted. */
  apiCalls(text) {
    const { known } = this.#compatibility;
    const names = new Set();
    for (const match of text.matchAll(this.#missing)) {
      names.add(match[1].replace(/\s/g, ""));
    }
    for (const match of text.matchAll(CHAIN)) {
      const chain = match[1].replace(/[\s?]/g, "").slice(1);
      const [namespace, member] = this.#compatibility.split(chain);
      if (!namespace) {
        // "chrome.google.com" in an address isn't an API, but
        // "chrome.brandNew.call()" is. Other programs use the name "browser"
        // for all kinds of things.
        const parts = chain.split(".");
        if (match[0].startsWith("chrome") && match[2] && parts.length >= 2) {
          names.add(parts.slice(0, 2).join("."));
        }
      } else if (known.has(`${namespace}.${member}`)) {
        names.add(`${namespace}.${member}`);
      } else if (member) {
        names.add(`${namespace}.${member.split(".")[0]}`);
      }
    }
    return [...names].sort();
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
    const before = text.slice(Math.max(0, call.index - 200), call.index);
    const line = before.lastIndexOf("\n");
    if (line >= 0 && /^\s*(?:\/\/|\*)/.test(before.slice(line + 1))) {
      continue; // The line is a comment.
    }
    let position = call.index + call[0].length;
    for (;;) {
      ARGUMENT.lastIndex = position;
      const argument = ARGUMENT.exec(text);
      if (!argument) {
        break;
      }
      position = ARGUMENT.lastIndex;
      yield argument[1] || argument[2] || argument[3] || "";
    }
    END.lastIndex = position;
    if (!END.test(text)) {
      yield null;
    }
  }
}

export const WORKER_EVENTS =
  /(?<![\w$.])(?:(?:self|globalThis)\s*\.\s*)?(?:addEventListener\s*\(\s*["'](?:install|activate|fetch|push|sync|notificationclick)["']|on(?:install|activate|fetch|push)\s*=|skipWaiting\s*\(|clients\s*\.\s*claim\s*\()/;
export const WORKER_FUNCTIONS =
  /(?<![\w$.])(?:(?:self|globalThis)\s*\.\s*)?(?:clients\s*\.\s*(?:matchAll|openWindow)|registration\s*\.\s*(?:showNotification|pushManager))\b/;
