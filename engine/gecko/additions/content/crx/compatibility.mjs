/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Which of Chrome's extension permissions and APIs work in this browser. The
 * same as features/crx-bridge/compatibility.py, with the same two files:
 * gecko_api.json has every name that Firefox's own schemas contain, and
 * rules.json says what the user loses where something is missing.
 */

/** From best to worst. */
export const SUPPORT = ["native", "caveat", "shimmable", "unsupported"];

export class Compatibility {
  constructor(gecko, rules) {
    this.gecko = gecko;
    this.rules = rules;
    this.apis = new Map(Object.entries(gecko.apis));
    this.known = new Map(
      rules.apis.flatMap(({ names, support, effect, plan = "" }) =>
        names.map(name => [name, { support, effect, plan }])
      )
    );
    // "identity.email" is a part of the API "identity", but
    // "devtools.recorder" is an API of its own.
    this.namespaces = new Set([
      ...this.apis.keys(),
      ...[...this.known.keys()].filter(
        name => !this.apis.has(name.split(".")[0])
      ),
    ]);
  }

  /** Split "devtools.panels.create" into ["devtools.panels", "create"]. */
  split(name) {
    const parts = name.split(".");
    for (let size = Math.min(parts.length, 2); size > 0; size--) {
      const namespace = parts.slice(0, size).join(".");
      if (this.namespaces.has(namespace)) {
        return [namespace, parts.slice(size).join(".")];
      }
    }
    return [null, name];
  }

  /**
   * Whether the browser has this function, event or value. Only its first
   * level is checked: "storage.local", not "storage.local.get".
   */
  exists(name, manifestVersion) {
    const [namespace, rest] = this.split(name);
    const api = this.apis.get(namespace);
    if (
      !api ||
      manifestVersion < api.manifest[0] ||
      manifestVersion > api.manifest[1]
    ) {
      return false;
    }
    const member = rest.split(".")[0];
    return (
      !member ||
      api.members.includes(member) ||
      api[`mv${manifestVersion}_only`].includes(member)
    );
  }

  /**
   * The same for everything that contains an API as well: "privacy" for
   * "privacy.services".
   */
  #isThere(name, manifestVersion) {
    const [, member] = this.split(name);
    if (this.known.has(name) && member.includes(".")) {
      // rules.json goes deeper than Firefox's list only to name what is
      // missing.
      return false;
    }
    return (
      this.exists(name, manifestVersion) ||
      [...this.apis.keys()].some(api => api.startsWith(`${name}.`))
    );
  }

  /**
   * Whether a script that looks for this function finds out that the browser
   * doesn't have it. Without the object around it, the look itself fails.
   */
  findsOut(check, manifestVersion) {
    const parent = check.split(".").slice(0, -1).join(".");
    return (
      !this.#isThere(check, manifestVersion) &&
      (!parent || this.#isThere(parent, manifestVersion))
    );
  }

  /** The rule for a name, or for the longest part of it that has one. */
  #rule(name) {
    const parts = name.split(".");
    for (let size = parts.length; size > 0; size--) {
      const entry = parts.slice(0, size).join(".");
      if (this.known.has(entry)) {
        return entry;
      }
    }
    return null;
  }

  /** The name under which a permission or an API is reported. */
  entryName(name) {
    return this.#rule(name) ?? name;
  }

  /** Assess a permission or an API: "tabs", "identity.getAuthToken". */
  assess(name, manifestVersion) {
    if (this.known.has(name)) {
      return this.known.get(name);
    }
    if (
      this.gecko.permissions.includes(name) ||
      this.gecko.optional_permissions.includes(name) ||
      this.exists(name, manifestVersion)
    ) {
      return { support: "native", effect: "", plan: "" };
    }
    return (
      this.known.get(this.#rule(name)) ?? {
        support: "unsupported",
        effect: `This browser has no ${name}. The parts of the extension that need it fail.`,
        plan: "",
      }
    );
  }
}
