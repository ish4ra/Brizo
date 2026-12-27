/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * The connection to the program in the folder media-grabber, next to the
 * browser. For people who have installed yt-dlp, it asks yt-dlp for the video
 * of a page. It needs Python for that, and FFmpeg and aria2c as well. Nobody has
 * to install anything: the browser saves media without this program.
 *
 * The program starts when it is needed for the first time, and ends when it has
 * nothing to do. It speaks the protocol of native messaging.
 */

import { AppConstants } from "resource://gre/modules/AppConstants.sys.mjs";
import { MediaError, attempt } from "./MediaShared.sys.mjs";

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  AsyncShutdown: "resource://gre/modules/AsyncShutdown.sys.mjs",
  Subprocess: "resource://gre/modules/Subprocess.sys.mjs",
  clearTimeout: "resource://gre/modules/Timer.sys.mjs",
  setTimeout: "resource://gre/modules/Timer.sys.mjs",
});

const TOOLS = ["yt-dlp", "ffmpeg", "aria2c"];
const IS_WINDOWS = AppConstants.platform == "win";
const SEPARATOR = IS_WINDOWS ? ";" : ":";
const OLDEST_PYTHON = 12; // Python 3.12
const NEWEST_PYTHON = 20;
const MAX_ANSWER = 1024 ** 2;
const ANSWER_SECONDS = 10; // for a version number
const IDLE_SECONDS = 60;
const CLOSE_SECONDS = 3;

const wait = seconds =>
  new Promise(resolve => lazy.setTimeout(resolve, seconds * 1000));

/** The path of a file, or null if it doesn't exist. */
async function fileIn(folder, name) {
  const path = attempt(() => PathUtils.join(folder, name), null);
  return path && (await IOUtils.exists(path).catch(() => false)) ? path : null;
}

/** The folders of Python itself in a folder on Windows, the newest first. */
async function pythonFolders(parent) {
  const children = await IOUtils.getChildren(parent, {
    ignoreAbsent: true,
  }).catch(() => []);
  return children
    .filter(path => /^Python3\d+$/i.test(PathUtils.filename(path)))
    .sort((a, b) => b.localeCompare(a, "en", { numeric: true }));
}

/**
 * The folders for programs that Windows has noted, for this user and for all.
 * Installers such as winget add theirs there. The browser only knows the list
 * from its own start.
 */
function registeredFolders() {
  const { nsIWindowsRegKey } = Ci;
  const places = [
    [nsIWindowsRegKey.ROOT_KEY_CURRENT_USER, "Environment"],
    [
      nsIWindowsRegKey.ROOT_KEY_LOCAL_MACHINE,
      "SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Environment",
    ],
  ];
  return places.flatMap(([root, path]) => {
    const key =
      Cc["@mozilla.org/windows-registry-key;1"].createInstance(
        nsIWindowsRegKey
      );
    try {
      key.open(root, path, nsIWindowsRegKey.ACCESS_READ);
      return key.readStringValue("Path").split(SEPARATOR);
    } catch {
      return []; // there is none for this user
    } finally {
      key.close();
    }
  });
}

/**
 * The folders in which programs can be. A browser that starts with a click
 * doesn't know the folders that the user has added for the terminal.
 */
async function programFolders() {
  const folders = Services.env.get("PATH").split(SEPARATOR);
  const inside = (parent, ...names) =>
    parent ? [PathUtils.join(parent, ...names)] : [];
  const home = Services.dirsvc.get("Home", Ci.nsIFile).path;
  if (IS_WINDOWS) {
    const local = Services.env.get("LOCALAPPDATA");
    const programs = Services.env.get("ProgramFiles");
    folders.push(
      ...registeredFolders(),
      ...inside(local, "Microsoft", "WinGet", "Links"),
      ...inside(local, "Python", "bin"),
      ...(local
        ? await pythonFolders(PathUtils.join(local, "Programs", "Python"))
        : []),
      ...(programs ? await pythonFolders(programs) : []),
      ...inside(home, "scoop", "shims"),
      ...inside(Services.env.get("ProgramData"), "chocolatey", "bin")
    );
  } else {
    folders.push(
      "/opt/homebrew/bin",
      "/usr/local/bin",
      "/opt/local/bin",
      "/Library/Frameworks/Python.framework/Versions/Current/bin",
      "/home/linuxbrew/.linuxbrew/bin",
      ...inside(home, ".local", "bin")
    );
  }
  return [...new Set(folders)].filter(
    // Windows' own folder has empty programs in it that only open its shop.
    path => PathUtils.isAbsolute(path) && !/\\WindowsApps\\?$/i.test(path)
  );
}

/** The first of the programs that exists. */
async function findProgram(folders, name) {
  for (const folder of folders) {
    const path = await fileIn(folder, IS_WINDOWS ? `${name}.exe` : name);
    if (path) {
      return path;
    }
  }
  return null;
}

async function* pythonPrograms(folders) {
  const names = ["python3"];
  for (let version = OLDEST_PYTHON; version <= NEWEST_PYTHON; version++) {
    names.unshift(`python3.${version}`);
  }
  for (const folder of folders) {
    // There, macOS has a program that only offers to install Apple's tools.
    if (AppConstants.platform == "macosx" && folder == "/usr/bin") {
      continue;
    }
    for (const name of IS_WINDOWS ? ["python.exe"] : names) {
      const path = await fileIn(folder, name);
      if (path) {
        yield path;
      }
    }
  }
}

/** Whether this Python starts, and is new enough. */
async function isSuitable(python) {
  try {
    const process = await lazy.Subprocess.call({
      command: python,
      arguments: [
        "-I",
        "-c",
        `import sys; print(sys.version_info >= (3, ${OLDEST_PYTHON}))`,
      ],
    });
    const timer = lazy.setTimeout(() => process.kill(0), ANSWER_SECONDS * 1000);
    const answer = await process.stdout.readString();
    await process.wait();
    lazy.clearTimeout(timer);
    return answer.trim() == "True";
  } catch {
    return false;
  }
}

async function look() {
  const folders = await programFolders();
  const state = { python: null, tools: {}, path: folders.join(SEPARATOR) };
  for (const name of TOOLS) {
    state.tools[name] = await findProgram(folders, name);
  }
  for await (const python of pythonPrograms(folders)) {
    if (await isSuitable(python)) {
      state.python = python;
      break;
    }
  }
  const has = (...names) =>
    !!state.python && names.every(name => state.tools[name]);
  state.savesStreams = has("aria2c", "ffmpeg");
  state.savesPages = has("yt-dlp", "ffmpeg");
  return state;
}

/** An answer of the program that says why something isn't possible. */
export class HostError extends Error {
  constructor({ code, message, urls }) {
    super(message);
    this.name = "HostError";
    this.code = code;
    this.urls = urls ?? [];
  }
}

class Connection {
  #process;
  #questions = new Map(); // number -> {resolve, reject}
  #lastNumber = 0;
  #onEnd;
  isOpen = true;

  static async open(onEnd) {
    const { python, path } = await MediaHost.check();
    if (!python) {
      throw new MediaError("media-error-no-python");
    }
    const folder = Services.dirsvc.get("GreD", Ci.nsIFile).path;
    return new Connection(
      await lazy.Subprocess.call({
        command: python,
        // Without the user's own settings for Python, and without writing its
        // cache next to the browser.
        arguments: ["-I", "-B", PathUtils.join(folder, "media-grabber")],
        environment: { PATH: path },
        environmentAppend: true,
        stderr: "pipe",
      }),
      onEnd
    );
  }

  constructor(process, onEnd) {
    this.#process = process;
    this.#onEnd = onEnd;
    this.#read().catch(() => {});
    this.#readLog().catch(() => {});
  }

  get isBusy() {
    return !!this.#questions.size;
  }

  async #read() {
    const { stdout } = this.#process;
    try {
      while (true) {
        const size = await stdout.readUint32();
        if (size > MAX_ANSWER) {
          throw new Error("The answer of the helper is too long.");
        }
        const { id, result, error } = await stdout.readJSON(size);
        const question = this.#questions.get(id);
        this.#questions.delete(id);
        error
          ? question?.reject(new HostError(error))
          : question?.resolve(result);
      }
    } finally {
      this.#end();
      this.#process.kill(CLOSE_SECONDS * 1000);
    }
  }

  #end() {
    if (this.isOpen) {
      this.isOpen = false;
      for (const { reject } of this.#questions.values()) {
        reject(new MediaError("media-error-helper-ended"));
      }
      this.#questions.clear();
      this.#onEnd();
    }
  }

  async #readLog() {
    let text;
    while ((text = await this.#process.stderr.readString())) {
      Services.console.logStringMessage(`Media Grabber: ${text.trim()}`);
    }
  }

  ask(method, params) {
    const id = ++this.#lastNumber;
    const { promise, resolve, reject } = Promise.withResolvers();
    this.#questions.set(id, { resolve, reject });
    const text = JSON.stringify({ id, method, params });
    const data = new TextEncoder().encode(text).buffer;
    const { stdin } = this.#process;
    for (const part of [Uint32Array.of(data.byteLength).buffer, data]) {
      stdin.write(part).catch(reject);
    }
    return promise;
  }

  /** The program stops its tools and removes what isn't finished. */
  async close() {
    this.#end();
    this.#process.stdin.close().catch(() => {});
    await Promise.race([this.#process.wait(), wait(CLOSE_SECONDS)]);
    await this.#process.kill(0);
  }
}

export const MediaHost = {
  _state: null, // a promise with the installed programs
  _connection: null, // a promise
  _users: new Set(),
  _timer: null,

  /** Which programs are installed. `again`: the user may have installed something. */
  check({ again = false } = {}) {
    if (again || !this._state) {
      this._state = look();
    }
    return this._state;
  },

  /** While somebody uses the program, it keeps running. */
  retain(user) {
    this._users.add(user);
  },

  release(user) {
    this._users.delete(user);
    this._closeWhenIdle();
  },

  /** Ask for one of the methods in native_host.py. */
  async ask(method, params = {}) {
    this._connection ??= this._open();
    const connection = await this._connection;
    try {
      return await connection.ask(method, params);
    } finally {
      this._closeWhenIdle();
    }
  },

  /** The same if the program runs already. Nobody waits for the answer. */
  async tell(method, params = {}) {
    try {
      await (await this._connection)?.ask(method, params);
    } catch {
      // It has ended, and its downloads with it.
    }
  },

  async _open() {
    const { appShutdownConfirmed } = lazy.AsyncShutdown;
    const quit = () => this.close();
    const forget = () => {
      this._connection = null;
      appShutdownConfirmed.removeBlocker(quit);
    };
    appShutdownConfirmed.addBlocker("Media Grabber: end the helper", quit);
    try {
      return await Connection.open(forget);
    } catch (error) {
      forget();
      throw error;
    }
  },

  _closeWhenIdle() {
    lazy.clearTimeout(this._timer);
    this._timer = lazy.setTimeout(async () => {
      const connection = await this._connection;
      if (!this._users.size && !connection?.isBusy) {
        this.close();
      }
    }, IDLE_SECONDS * 1000);
  },

  async close() {
    lazy.clearTimeout(this._timer);
    await (await this._connection?.catch(() => null))?.close();
  },
};
