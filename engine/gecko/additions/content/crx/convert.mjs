/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Converts a Chrome extension for this browser and says honestly what won't
 * work. The rules are those of features/crx-bridge/manifest_converter.py, where
 * they are explained. A test compares both.
 */

import { SUPPORT } from "./compatibility.mjs";
import { PackageError, pack, writeArchive } from "./package.mjs";
import {
  Scanner,
  WORKER_EVENTS,
  WORKER_FUNCTIONS,
  importedNames,
} from "./scan.mjs";

const CAVEAT = "caveat";
const SHIM = "shimmable";
const NONE = "unsupported";
const FACTORS = { [CAVEAT]: 0.95, [SHIM]: 0.7, [NONE]: 0.5 };
const FACTOR_IF_CHECKED = 0.7;

const BRIDGE_FOLDER = "_crx_bridge";

const isObject = value =>
  !!value && typeof value == "object" && !Array.isArray(value);
const isEmpty = value =>
  !value || (typeof value == "object" && !Object.keys(value).length);
const unique = values => [...new Set(values)];
const topicOf = name => name.split(".")[0];
/** Names from a package can be "__proto__", so no object is built by hand. */
const mapObject = (object, map) =>
  Object.fromEntries(
    Object.entries(object)
      .map(([name, value]) => [name, map(value, name)])
      .filter(([, value]) => value !== undefined)
  );

function refuse(message) {
  throw new PackageError(message);
}

const refuseForm = key =>
  refuse(
    `The setting "${key}" in the extension's manifest.json has the wrong form.`
  );

function expectObject(value, key) {
  return isObject(value) ? value : refuseForm(key);
}

function expectList(value, key) {
  return Array.isArray(value) ? value : refuseForm(key);
}

function expectString(value, key) {
  return typeof value == "string" ? value : refuseForm(key);
}

const strings = (value, key) =>
  expectList(value, key).filter(text => typeof text == "string");

/** The add-on ID of a converted extension. It depends only on Chrome's ID. */
const geckoId = extensionId => `${extensionId}@crx-bridge`;

/** Read manifest.json. Like Chrome, allow comments. */
export function parseManifest(data) {
  let manifest = null;
  try {
    const text = new TextDecoder("utf-8", { fatal: true }).decode(data);
    manifest = JSON.parse(
      text.replace(
        /("[^"\\]*(?:\\.[^"\\]*)*")|\/\/[^\n]*|\/\*.*?\*\//gs,
        (_, string = "") =>
          // JSON.parse() refuses control characters in strings. Chrome doesn't.
          string.replace(/\\.|[\0-\x1f]/gs, letter =>
            letter.length > 1
              ? letter
              : `\\u${letter.charCodeAt().toString(16).padStart(4, "0")}`
          )
      )
    );
  } catch {
    // Not UTF-8 or not JSON.
  }
  return isObject(manifest)
    ? manifest
    : refuse("The extension's manifest.json can't be read.");
}

/**
 * The texts of the default language, by their names in lower case. `read` gives
 * the content of a file, or null if there is no such file.
 */
async function readMessages(manifest, read) {
  let messages = {};
  const data = await read(`_locales/${manifest.default_locale}/messages.json`);
  try {
    messages = data ? parseManifest(data) : {};
  } catch (error) {
    if (!(error instanceof PackageError)) {
      throw error;
    }
  }
  return new Map(
    Object.entries(messages)
      .filter(([, entry]) => typeof entry?.message == "string")
      .map(([name, { message }]) => [name.toLowerCase(), message])
  );
}

/** Replace "__MSG_name__" with that entry of the default language. */
const localize = (text, messages) =>
  text.replace(
    /__MSG_([A-Za-z0-9_@]+?)__/g,
    (match, name) => messages.get(name.toLowerCase()) ?? match
  );

/** The name and the version of an extension, or null if it isn't one. */
export async function describe(read) {
  const data = await read("manifest.json");
  const manifest = data ? parseManifest(data) : {};
  const { name, version, app, theme } = manifest;
  if (typeof name != "string" || typeof version != "string" || app || theme) {
    return null;
  }
  return { name: localize(name, await readMessages(manifest, read)), version };
}

const PATTERN =
  /^(\*|https?|wss?|ftp):\/\/(\*|(?:\*\.)?[^*/:[\]]+|\[[0-9A-Fa-f:.]+\])(:(?:\*|[0-9]+))?(\/[^\n]*)$/;
const SHORTCUT =
  /^(?:Media(?:NextTrack|PlayPause|PrevTrack|Stop)|(?:(?:Alt|Command|Ctrl|MacCtrl|Shift)\s*\+\s*){0,2}(?:F[1-9]|F1[0-2]|[A-Z0-9]|Comma|Period|Home|End|PageUp|PageDown|Space|Insert|Delete|Up|Down|Left|Right))$/;
const SYSTEMS = ["default", "mac", "linux", "windows"];

/** A match pattern as this browser wants it, or null. It knows no ports. */
function convertPattern(pattern) {
  if (pattern == "<all_urls>" || pattern.startsWith("file:///")) {
    return pattern;
  }
  const match = pattern.match(PATTERN);
  return match && `${match[1]}://${match[2]}${match[4]}`;
}

const isPattern = permission =>
  permission.includes("://") || permission == "<all_urls>";

/** The rules of ShortcutUtils.validate() for manifests. */
function isValidShortcut(value) {
  const shortcut = value.trim();
  if (!SHORTCUT.test(shortcut)) {
    return false;
  }
  const modifiers = shortcut.split("+").map(part => part.trim());
  const key = modifiers.pop();
  // Firefox treats Command and Ctrl as one.
  const kinds = modifiers.map(name => (name == "Command" ? "Ctrl" : name));
  if (unique(kinds).length < kinds.length) {
    return false;
  }
  return (
    /^(?:F\d+|Media\w+)$/.test(key) ||
    (!!modifiers.length && modifiers.join() != "Shift")
  );
}

/** "a/./b/../c" -> "a/c" */
function normalizePath(path) {
  const parts = [];
  for (const part of path.split("/")) {
    if (part == ".." && parts.length && parts.at(-1) != "..") {
      parts.pop();
    } else if (part && part != ".") {
      parts.push(part);
    }
  }
  return parts.join("/") || ".";
}

/** JSON in plain ASCII. It means the same in every encoding. */
const asciiJson = text =>
  JSON.stringify(text).replace(
    /[\x7f-\uffff]/g,
    letter => `\\u${letter.charCodeAt().toString(16).padStart(4, "0")}`
  );

const importScriptsShim = (files, worker) => `\
// Added by the CRX bridge. The extension's service worker runs as a page here, and pages have no
// importScripts(). These files are already loaded, before the worker itself.
{
  const loaded = new Set([${files.map(file => asciiJson(`/${file}`)).join(", ")}]);
  globalThis.importScripts = (...names) => {
    for (const name of names) {
      const {pathname} = new URL(name, location.origin + ${asciiJson(`/${worker}`)});
      if (!loaded.has(decodeURIComponent(pathname))) {
        throw new Error(\`importScripts: \${name} was not known when this extension was converted\`);
      }
    }
  };
}
`;

/**
 * Converts one extension. `files` has names(), has(name) and read(name), like
 * the Archive in package.mjs.
 */
export class Converter {
  #compatibility;
  #scanner;

  constructor(compatibility) {
    this.#compatibility = compatibility;
    this.#scanner = new Scanner(compatibility);
  }

  async convert(extensionId, files) {
    if (!files.has("manifest.json")) {
      refuse("The package contains no manifest.json.");
    }
    const manifest = parseManifest(await files.read("manifest.json"));
    return this.convertManifest(manifest, extensionId, files);
  }

  convertManifest(manifest, extensionId, files) {
    if (![2, 3].includes(manifest.manifest_version)) {
      refuse("Only extensions with manifest version 2 or 3 can be converted.");
    }
    for (const [key, kind] of [
      ["app", "a Chrome App"],
      ["theme", "a theme"],
      ["export", "a shared module"],
    ]) {
      if (Object.hasOwn(manifest, key)) {
        refuse(`This package is ${kind}, not an extension.`);
      }
    }
    if (
      ![manifest.name, manifest.version].every(
        value => value && typeof value == "string"
      )
    ) {
      refuse("The extension's manifest.json has no name or no version.");
    }
    return new Conversion(
      manifest,
      extensionId,
      files,
      this.#compatibility,
      this.#scanner
    ).run();
  }
}

class Conversion {
  findings = new Map();
  native = new Set();
  checks = new Set(); // missing functions that the extension looks for itself
  addedFiles = new Map();
  lostPatterns = [];
  widerPatterns = [];
  hadWorker = false;

  constructor(manifest, extensionId, files, compatibility, scanner) {
    this.manifest = manifest;
    this.version = manifest.manifest_version;
    this.extensionId = extensionId;
    this.files = files;
    this.compatibility = compatibility;
    this.gecko = compatibility.gecko;
    this.scanner = scanner;
    const { same, meaningless, lost } = compatibility.rules.manifest;
    this.same = new Set(same);
    this.keys = new Map(Object.entries(this.gecko.manifest_keys));
    this.meaningless = new Set([...meaningless, ...this.keys.keys()]);
    this.lost = new Map(
      lost.flatMap(({ names, like, ...rule }) =>
        names.map(name => [name, like ? compatibility.known.get(like) : rule])
      )
    );
  }

  async run() {
    this.messages = await readMessages(this.manifest, name =>
      this.files.has(name) ? this.files.read(name) : null
    );
    const result = new Map();
    for (const [key, value] of Object.entries(this.manifest)) {
      const [oldest, newest] = this.keys.get(key) ?? [2, 3];
      if (this.version < oldest || this.version > newest) {
        continue; // "action" in version 2, for example. Chrome ignores it too.
      }
      if (Object.hasOwn(CONVERTERS, key)) {
        const converted = await CONVERTERS[key].call(this, value);
        if (!isEmpty(converted)) {
          result.set(key, converted);
        }
      } else if (this.same.has(key)) {
        result.set(key, value);
      } else if (!this.meaningless.has(key)) {
        this.judge(
          key,
          this.lost.get(key) ?? {
            support: CAVEAT,
            effect: `The browser ignores the setting "${key}".`,
          }
        );
      }
    }
    await this.scanCode();
    const parts = [this.permissions(), this.sidebar(result.get("icons"))];
    for (const [key, value] of parts.flatMap(Object.entries)) {
      result.set(key, value);
    }
    const addonId = geckoId(this.extensionId);
    result.set("browser_specific_settings", { gecko: { id: addonId } });
    this.reportPatterns();
    this.checkPlainHttp(result);

    const rank = ({ support }) => SUPPORT.indexOf(support);
    const findings = [...this.findings.values()].sort(
      (a, b) => rank(b) - rank(a)
    );
    const { score, verdict } = this.rate(findings);
    const topics = findings.map(({ name }) => topicOf(name));
    return {
      extensionId: this.extensionId,
      addonId,
      name: localize(this.manifest.name, this.messages),
      version: this.manifest.version,
      manifestVersion: this.version,
      firefoxEdition: this.declaredFirefoxId(),
      score,
      verdict,
      findings,
      native: [...this.native].filter(name => !topics.includes(name)).sort(),
      manifest: Object.fromEntries(result),
      addedFiles: this.addedFiles,
    };
  }

  /** 0 to 100. Every affected topic counts once, with its worst finding. */
  rate(findings) {
    const worst = new Map();
    for (const { name, support, isChecked } of findings) {
      const topic = topicOf(name);
      const factor =
        support == NONE && isChecked ? FACTOR_IF_CHECKED : FACTORS[support];
      worst.set(topic, Math.min(worst.get(topic) ?? 1, factor));
    }
    const share = [...worst.values()].reduce(
      (product, factor) => product * factor,
      1
    );
    const score = Math.floor(100 * share + 0.5);
    let verdict = "works";
    if (findings.some(({ support }) => support != CAVEAT)) {
      verdict = score >= 30 ? "partly" : "fails";
    }
    return { score, verdict };
  }

  // Helpers

  find(name, support, effect, plan = "", file = null, isChecked = false) {
    const key = `${topicOf(name)}\n${effect}`;
    if (!this.findings.has(key)) {
      const finding = { name, support, effect, plan, files: [], isChecked };
      this.findings.set(key, finding);
    }
    const { files } = this.findings.get(key);
    if (file && !files.includes(file)) {
      files.push(file);
    }
  }

  /** Write down what is known about a permission or an API. */
  judge(name, { support, effect, plan }, file, isChecked) {
    if (support == "native") {
      this.native.add(topicOf(name));
    } else {
      this.find(name, support, effect, plan, file, isChecked);
    }
  }

  /**
   * The same for something that the extension uses. Many extensions look
   * whether the browser has it, so only a part is missing, and the rest should
   * still work.
   */
  judgeUse(name, file) {
    const entry = this.compatibility.entryName(name);
    let assessment = this.compatibility.assess(name, this.version);
    const { support, effect } = assessment;
    const isChecked =
      [SHIM, NONE].includes(support) &&
      name
        .split(".")
        .some((_, last, parts) =>
          this.checks.has(parts.slice(0, last + 1).join("."))
        );
    if (isChecked && this.compatibility.known.has(entry)) {
      assessment = {
        support: support == SHIM ? CAVEAT : NONE,
        effect: `${effect} The extension checks for this itself, so the rest should still work.`,
      };
    } else if (isChecked) {
      assessment = {
        support: CAVEAT,
        effect: `This browser has no ${name}, but the extension checks that itself.`,
      };
    }
    this.judge(entry, assessment, file, isChecked);
  }

  /** An object without the entries that the browser doesn't know. */
  known(value, key, kind = key) {
    const allowed = this.gecko.manifest_objects[kind];
    return mapObject(expectObject(value, key), (entry, name) =>
      allowed.includes(name) ? entry : undefined
    );
  }

  patterns(values, key, isExcluded = false) {
    const result = [];
    for (const pattern of strings(values, key)) {
      const converted = convertPattern(pattern);
      if (converted === null) {
        // Nothing is lost if a page can't be reached that was excluded anyway.
        if (!isExcluded) {
          this.lostPatterns.push(pattern);
        }
        continue;
      }
      if (converted != pattern) {
        this.widerPatterns.push(pattern);
      }
      result.push(converted);
    }
    return unique(result);
  }

  async text(file) {
    return this.files.has(file)
      ? new TextDecoder("utf-8", { ignoreBOM: true }).decode(
          await this.files.read(file)
        )
      : "";
  }

  /** An ID that the developer uses for Firefox. */
  declaredFirefoxId() {
    for (const key of ["browser_specific_settings", "applications"]) {
      const id = this.manifest[key]?.gecko?.id;
      if (typeof id == "string") {
        return id;
      }
    }
    return null;
  }

  button(value, key, kind = key) {
    const button = this.known(value, key, kind);
    if ("default_icon" in button) {
      button.default_icon = this.icon(button.default_icon);
    }
    const filled = mapObject(button, entry =>
      isEmpty(entry) ? undefined : entry
    );
    // An empty button is still a button.
    return isEmpty(filled) ? { default_title: this.manifest.name } : filled;
  }

  icon(value) {
    if (isObject(value)) {
      return mapObject(value, (path, size) =>
        /^[1-9][0-9]*$/.test(size) && typeof path == "string" && path.trim()
          ? path
          : undefined
      );
    }
    return typeof value == "string" ? value : null;
  }

  /** The browser opens the page of the side panel in its sidebar. */
  sidebar(icons) {
    const panel = this.manifest.side_panel;
    const path = isObject(panel) ? panel.default_path : null;
    if (!path || typeof path != "string") {
      return {};
    }
    return {
      sidebar_action: {
        default_panel: path,
        default_title: this.manifest.name,
        open_at_install: false,
        ...(icons ? { default_icon: icons } : {}),
      },
    };
  }

  // Permissions

  permissions() {
    const { gecko, version, manifest } = this;
    const { permissions = [], optional_permissions: optional = [] } = manifest;
    const result = { permissions: [], optional_permissions: [] };
    for (const name of strings(permissions, "permissions")) {
      if (isPattern(name)) {
        // In version 3, Chrome ignores addresses in this list.
        if (version == 2) {
          result.permissions.push(...this.patterns([name], "permissions"));
        }
        continue;
      }
      if (gecko.permissions.includes(name)) {
        result.permissions.push(name);
      } else if (
        gecko.optional_only_permissions.includes(name) &&
        version == 3
      ) {
        result.optional_permissions.push(name);
        this.find(
          name,
          CAVEAT,
          "User scripts only run after you allow them on the extension's page in the add-ons manager."
        );
        continue;
      }
      this.assessPermission(name);
    }
    for (const name of strings(optional, "optional_permissions")) {
      if (isPattern(name)) {
        if (version == 2) {
          result.optional_permissions.push(
            ...this.patterns([name], "optional_permissions")
          );
        }
        continue;
      }
      if (gecko.optional_permissions.includes(name)) {
        result.optional_permissions.push(name);
      } else if (gecko.permissions_without_prompt.includes(name)) {
        // The browser can't grant it later, and wouldn't ask about it either.
        result.permissions.push(name);
        this.find(
          "permissions",
          CAVEAT,
          "The extension may fail when it asks for a permission that the browser already gave it at installation."
        );
      } else if (gecko.permissions.includes(name)) {
        this.find(
          name,
          NONE,
          "The browser can't give the extension this permission later. The parts that need it fail."
        );
      }
      this.assessPermission(name);
    }
    if (version == 3) {
      for (const key of ["host_permissions", "optional_host_permissions"]) {
        const { [key]: patterns = [] } = manifest;
        result[key] = this.patterns(patterns, key);
      }
    }
    return mapObject(result, names =>
      names.length ? unique(names) : undefined
    );
  }

  assessPermission(name) {
    // If the code shows which part of an API it needs, that part has been
    // judged already.
    const isJudged = [...this.findings.values()].some(
      finding => topicOf(finding.name) == name
    );
    if (name == "identity" && isJudged) {
      return;
    }
    if (name == "sidePanel" && !isJudged && !isEmpty(this.sidebar())) {
      this.find(name, CAVEAT, "The extension's side panel opens as a sidebar.");
      return;
    }
    const { support } = this.compatibility.assess(name, this.version);
    const entry = this.compatibility.entryName(name);
    if (this.compatibility.known.has(entry) || support == "native") {
      this.judgeUse(name);
    } else {
      // Chrome ignores misspelled and outdated permissions. If it's a real
      // one, the code shows its use.
      this.find(
        "permissions",
        CAVEAT,
        `The browser ignores the permission "${name}".`
      );
    }
  }

  reportPatterns() {
    if (this.lostPatterns.length) {
      this.find(
        "host_permissions",
        CAVEAT,
        "The browser doesn't know these addresses, so the extension can't work there: " +
          unique(this.lostPatterns).join(", ")
      );
    }
    if (this.widerPatterns.length) {
      this.find(
        "ports",
        CAVEAT,
        "The browser can't limit access to one port. The extension may use every port at these addresses: " +
          unique(this.widerPatterns).join(", ")
      );
    }
  }

  checkPlainHttp(result) {
    if (
      this.version != 3 ||
      result.get("content_security_policy")?.extension_pages
    ) {
      return;
    }
    const hosts = (result.get("host_permissions") ?? []).filter(pattern =>
      /^(?:http|ws):\/\/(?!localhost\/|127\.|\[::1\])/.test(pattern)
    );
    if (hosts.length) {
      this.find(
        "http",
        CAVEAT,
        "The browser loads http:// addresses as https:// for this extension. It can't reach devices without https: " +
          hosts.join(", ")
      );
    }
  }

  // Scripts

  async scanCode() {
    const { compatibility, version } = this;
    const used = [];
    for (const file of this.files.names()) {
      if (!/\.m?js$/i.test(file)) {
        continue;
      }
      const text = await this.text(file);
      const [names, checks] = this.scanner.scan(text);
      used.push(...names.map(name => [name, file]));
      for (const check of checks) {
        if (compatibility.findsOut(check, version)) {
          this.checks.add(check);
        }
      }
      if (
        /["']extraHeaders["']/.test(text) &&
        text.includes("webRequest") &&
        // This is how an extension asks whether the browser knows the option.
        !text.includes("EXTRA_HEADERS")
      ) {
        this.find(
          "webRequest.extraHeaders",
          SHIM,
          "Changes to network headers may fail, because the browser refuses an option that only Chrome knows.",
          'leave out "extraHeaders" in webRequest listeners',
          file
        );
      }
      if (text.includes("chrome-extension://")) {
        this.find(
          "chrome-extension",
          CAVEAT,
          "The extension contains addresses of its own files that are only valid in Chrome.",
          "",
          file
        );
      }
      if (this.hadWorker && WORKER_EVENTS.test(text)) {
        this.find(
          "background",
          CAVEAT,
          "Code that Chrome runs when it installs or starts the extension's service worker doesn't run.",
          "",
          file
        );
      }
      if (this.hadWorker && WORKER_FUNCTIONS.test(text)) {
        this.find(
          "background",
          SHIM,
          "Some functions that only service workers have are missing in the extension's background.",
          "clients.matchAll() -> runtime.getContexts(); clients.openWindow() -> tabs.create(); " +
            "registration.showNotification() -> notifications.create()",
          file
        );
      }
    }
    for (const [name, file] of used) {
      // What exists only for the other manifest version is missing in Chrome,
      // too.
      if (
        compatibility.exists(name, version) ||
        !compatibility.exists(name, 5 - version)
      ) {
        this.judgeUse(name, file);
      }
    }
  }

  /**
   * The scripts of a page that does the work of a service worker, in the right
   * order. Pages have no importScripts(). The files that the worker loads with
   * it are put in front of it instead.
   */
  async scriptsOfWorker(worker) {
    const scripts = [];
    const visited = new Set([worker]);
    const open = [[worker, this.imports(worker, worker)]];
    while (open.length) {
      const [file, imports] = open.at(-1);
      const { value: target } = await imports.next();
      if (!target) {
        scripts.push(file); // Everything that it loads is in front of it.
        open.pop();
      } else if (!visited.has(target)) {
        visited.add(target);
        open.push([target, this.imports(target, worker)]);
      }
    }
    if (scripts.length == 1) {
      return scripts;
    }
    this.find(
      "importScripts",
      CAVEAT,
      "The scripts that the extension's background loads run before it instead of in between.",
      "",
      worker
    );
    const shim = `${BRIDGE_FOLDER}/import-scripts.js`;
    this.addedFiles.set(shim, importScriptsShim(scripts.slice(0, -1), worker));
    return [shim, ...scripts];
  }

  /** The files that `file` loads with importScripts(). */
  async *imports(file, worker) {
    // Names are relative to the worker, not to the file that contains the call.
    const base = `https://crx/${worker.split("/").map(encodeURIComponent).join("/")}`;
    for (const name of importedNames(await this.text(file))) {
      let target = null;
      try {
        const url = new URL(name || base, base);
        target = url.host == "crx" && decodeURIComponent(url.pathname).slice(1);
      } catch {
        // Not a valid address.
      }
      if (name && target && this.files.has(target)) {
        yield target;
      } else {
        this.find(
          "importScripts",
          NONE,
          "The extension's background loads more scripts while it runs, which fails.",
          "",
          file
        );
      }
    }
  }
}

/** permissions() handles all four keys together, and sidebar() the panel. */
const later = () => null;

/**
 * What becomes of each key in the manifest. Every function returns the new
 * value, and an empty one removes the key.
 */
const CONVERTERS = {
  permissions: later,
  optional_permissions: later,
  host_permissions: later,
  optional_host_permissions: later,
  side_panel: later,

  async background(value) {
    const background = this.known(value, "background");
    const { service_worker: file, scripts, page } = background;
    delete background.service_worker;
    delete background.preferred_environment;
    if (!isEmpty(file) && isEmpty(scripts) && isEmpty(page)) {
      const worker = normalizePath(
        expectString(file, "background").replace(/^\/+/, "")
      );
      // Modules load other files with "import", which works in pages as well.
      background.scripts =
        background.type == "module"
          ? [worker]
          : await this.scriptsOfWorker(worker);
      this.find(
        "background",
        CAVEAT,
        "The extension's background runs as a page instead of a service worker."
      );
      this.hadWorker = true;
    }
    return background;
  },

  content_scripts(value) {
    const scripts = [];
    for (const entry of expectList(value, "content_scripts")) {
      const key = "content_scripts";
      const {
        matches = [],
        exclude_matches: excludes = [],
        ...script
      } = this.known(entry, key);
      script.matches = this.patterns(matches, key);
      const excluded = this.patterns(excludes, key, true);
      if (excluded.length) {
        script.exclude_matches = excluded;
      }
      if (script.matches.length) {
        scripts.push(script);
      }
    }
    return scripts;
  },

  web_accessible_resources(value) {
    const key = "web_accessible_resources";
    if (this.version == 2) {
      return strings(value, key);
    }
    const result = [];
    for (const item of expectList(value, key)) {
      const {
        resources: names = [],
        matches: patterns = [],
        extension_ids: extensions = [],
      } = expectObject(item, key);
      const resources = { resources: strings(names, key) };
      const matches = this.patterns(patterns, key);
      const ids = strings(extensions, key)
        .filter(name => /^(?:\*|[a-p]{32})$/.test(name))
        .map(name => (name == "*" ? name : geckoId(name)));
      if (matches.length) {
        resources.matches = matches;
      }
      if (ids.length) {
        resources.extension_ids = ids;
      }
      // Firefox refuses the whole extension if both are missing.
      if (matches.length || ids.length) {
        result.push(resources);
      }
    }
    return result;
  },

  action(value) {
    return this.button(value, "action");
  },

  browser_action(value) {
    return this.button(value, "browser_action", "action");
  },

  page_action(value) {
    return this.button(value, "page_action");
  },

  icons(value) {
    return this.icon(value);
  },

  options_ui(value) {
    const options = this.known(value, "options_ui");
    delete options.chrome_style;
    return "page" in options ? options : null;
  },

  commands(value) {
    return mapObject(expectObject(value, "commands"), item => {
      const {
        description,
        suggested_key: wanted = {},
        global: isGlobal,
      } = expectObject(item, "commands");
      const command = typeof description == "string" ? { description } : {};
      const keys =
        typeof wanted == "string"
          ? { default: wanted }
          : expectObject(wanted, "commands");
      const systems = SYSTEMS.filter(system => Object.hasOwn(keys, system));
      const valid = systems.filter(
        system =>
          typeof keys[system] == "string" && isValidShortcut(keys[system])
      );
      if (valid.length) {
        command.suggested_key = Object.fromEntries(
          valid.map(system => [system, keys[system]])
        );
      }
      if (valid.length < systems.length) {
        this.find(
          "commands",
          CAVEAT,
          "The browser doesn't allow some of its keyboard shortcuts. You can choose others in the add-ons manager."
        );
      }
      if (!isEmpty(isGlobal)) {
        this.find(
          "commands",
          CAVEAT,
          "Its keyboard shortcuts only work while the browser is the active window."
        );
      }
      return command;
    });
  },

  sandbox(value) {
    return this.known(value, "sandbox");
  },

  content_security_policy(value) {
    const key = "content_security_policy";
    if (this.version == 2) {
      return expectString(value, key);
    }
    const policies = expectObject(value, key);
    return Object.fromEntries(
      ["extension_pages", "sandbox"]
        .filter(name => typeof policies[name] == "string")
        .map(name => [name, policies[name]])
    );
  },

  declarative_net_request(value) {
    const rules = this.known(value, "declarative_net_request");
    return isEmpty(rules.rule_resources) ? null : rules;
  },

  chrome_url_overrides(value) {
    const key = "chrome_url_overrides";
    if (Object.keys(expectObject(value, key)).some(name => name != "newtab")) {
      this.find(
        key,
        NONE,
        "The extension can't replace the bookmarks or history page."
      );
    }
    return this.known(value, key);
  },

  chrome_settings_overrides(value) {
    const key = "chrome_settings_overrides";
    if (Object.hasOwn(expectObject(value, key), "startup_pages")) {
      this.find(
        key,
        CAVEAT,
        "The extension can't choose the pages that open at start."
      );
    }
    const { search_provider: wanted = {}, ...overrides } = this.known(
      value,
      key
    );
    const provider = this.known(wanted, "search_provider");
    const textOf = name =>
      localize(
        typeof provider[name] == "string"
          ? provider[name]
          : JSON.stringify(provider[name] ?? ""),
        this.messages
      );
    const isAllowed = name =>
      /^(?:https:\/\/|http:\/\/(?:localhost|127\.0\.0\.1|\[::1\])[:/])/.test(
        textOf(name)
      );
    if (!isEmpty(provider.name) && isAllowed("search_url")) {
      if (!isAllowed("suggest_url")) {
        delete provider.suggest_url;
      }
      // Firefox only takes the icon from the package. Chrome loads it from the
      // web.
      if (textOf("favicon_url").includes("://")) {
        delete provider.favicon_url;
      }
      overrides.search_provider = provider;
    } else if (!isEmpty(provider)) {
      this.find(
        key,
        NONE,
        "The extension's search engine can't be added. The browser only accepts engines with a name and an https address."
      );
    }
    return overrides;
  },

  incognito(value) {
    if (value != "split") {
      return value;
    }
    this.find(
      "incognito",
      CAVEAT,
      "The extension doesn't run in private windows."
    );
    return "not_allowed";
  },

  externally_connectable(value) {
    const key = "externally_connectable";
    const { matches, ids } = expectObject(value, key);
    if (!isEmpty(matches)) {
      this.find(key, NONE, "Websites can't talk to the extension directly.");
    } else if (!(Array.isArray(ids) && ids.length == 1 && ids[0] == "*")) {
      this.find(
        key,
        CAVEAT,
        "Every other installed add-on may send messages to the extension. In Chrome it accepts them only from some."
      );
    }
  },

  oauth2() {
    this.judge("identity", this.compatibility.known.get("identity"));
  },

  author(value) {
    return typeof value == "string" ? value : null;
  },
};

/**
 * Pack a converted extension. _metadata is Chrome's own list of file hashes.
 * META-INF would hold a signature of Firefox, which can't be valid for a
 * converted extension.
 */
export async function writeXpi(files, conversion) {
  const encoder = new TextEncoder();
  const manifest = JSON.stringify(conversion.manifest, null, 2);
  const skipped = new RegExp(
    `^(?:(?:_metadata|META-INF|${BRIDGE_FOLDER})/|manifest\\.json$)`,
    "i"
  );
  const names = [...files.names()].filter(name => !skipped.test(name)).sort();
  const parts = [];
  for (const [name, text] of [
    ["manifest.json", manifest],
    ...conversion.addedFiles,
  ]) {
    parts.push([name, await pack(encoder.encode(text))]);
  }
  for (const name of names) {
    parts.push([name, await files.pack(name)]);
  }
  return writeArchive(parts);
}
