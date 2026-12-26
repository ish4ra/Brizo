/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Saves what the Media Grabber has found. Everything becomes an ordinary
 * download of the browser, with its progress, pause and retry, its list, and
 * the marks that macOS and Windows put on files from the web. The browser loads
 * single files by itself. Streams and the videos of pages come from the program
 * in MediaHost.sys.mjs.
 *
 * Nothing with DRM is saved: every file is checked after it has arrived, and
 * removed if it is protected.
 */

import {
  DownloadError,
  DownloadSaver,
} from "resource://gre/modules/DownloadCore.sys.mjs";
import { Protected, checkFile } from "./Drm.sys.mjs";
import { HostError, MediaHost } from "./MediaHost.sys.mjs";
import { MediaError, attempt, loadText } from "./MediaShared.sys.mjs";
import {
  address,
  extensionOf,
  isManifest,
  kindOfExtension,
} from "./Streams.sys.mjs";

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  DownloadLastDir: "resource://gre/modules/DownloadLastDir.sys.mjs",
  DownloadPaths: "resource://gre/modules/DownloadPaths.sys.mjs",
  Downloads: "resource://gre/modules/Downloads.sys.mjs",
  FileUtils: "resource://gre/modules/FileUtils.sys.mjs",
  setTimeout: "resource://gre/modules/Timer.sys.mjs",
});

const ASK_EVERY = 500; // milliseconds
const MAX_ROUNDS = 3; // playlists that a stream may still need

/** Everything that can go wrong, as an error with a text for the user. */
export function toMediaError(error) {
  if (error instanceof Protected || error?.code == "protected") {
    return new MediaError("media-error-protected");
  }
  if (error instanceof MediaError) {
    return error;
  }
  if (error instanceof HostError) {
    return new MediaError("media-error-message", { message: error.message });
  }
  console.error(error);
  return new MediaError("media-error-failed");
}

// --- Where the file goes ---------------------------------------------------

/** The ending comes from the kind, so a video can't turn into a program. */
function endingFor({ kind, name, mimeType }) {
  const mime = Cc["@mozilla.org/mime;1"].getService(Ci.nsIMIMEService);
  const usual = attempt(() => mime.getPrimaryExtension(mimeType, ""), "");
  return (
    [extensionOf(name), usual].find(end => kindOfExtension(end) == kind) ??
    "bin"
  );
}

/**
 * The path for a new file, or null if the user has changed their mind. Follows
 * the browser's settings for downloads.
 */
async function choosePath(window, name, ending, isPrivate) {
  const cleaned = lazy.DownloadPaths.sanitize(
    name.slice(0, 200).replace(new RegExp(`\\.${ending}$`, "i"), "")
  );
  const leaf = `${cleaned || "download"}.${ending}`;
  const folder = await lazy.Downloads.getPreferredDownloadsDirectory();
  await IOUtils.makeDirectory(folder);
  if (Services.prefs.getBoolPref("browser.download.useDownloadDir", true)) {
    return PathUtils.join(folder, leaf);
  }
  const last = new lazy.DownloadLastDir(null, isPrivate);
  const picker = Cc["@mozilla.org/filepicker;1"].createInstance(
    Ci.nsIFilePicker
  );
  picker.init(window.browsingContext, null, Ci.nsIFilePicker.modeSave);
  picker.displayDirectory =
    (await last.getFileAsync(null)) ?? new lazy.FileUtils.File(folder);
  picker.defaultString = leaf;
  picker.defaultExtension = ending;
  picker.appendFilters(Ci.nsIFilePicker.filterAll);
  const answer = await new Promise(resolve => picker.open(resolve));
  if (answer == Ci.nsIFilePicker.returnCancel) {
    return null;
  }
  last.setFile(null, picker.file.parent);
  return picker.file.path;
}

// --- Files that the browser loads by itself --------------------------------

async function checkSavedFile(path) {
  const { size } = await IOUtils.stat(path);
  const read = (offset, maxBytes) => IOUtils.read(path, { offset, maxBytes });
  const start = new TextDecoder().decode(await read(0, 512));
  if (/^\s*<(?:!doctype html|html)\b/i.test(start)) {
    throw new MediaError("media-error-web-page");
  }
  await checkFile(read, size);
}

/** Checks a file after it has arrived, and removes it if it can't stay. */
function addCheck(download) {
  const { saver, source } = download;
  const { execute } = saver;
  let refusedWith = 0;
  source.allowHttpStatus = (_, status) => {
    refusedWith = status < 300 ? 0 : status;
    return !refusedWith;
  };
  saver.execute = async function (setBytes, setProperties) {
    download.problem = null;
    try {
      await execute.call(this, setBytes, setProperties);
      await checkSavedFile(download.target.path);
    } catch (error) {
      if (refusedWith) {
        error = new MediaError("media-error-refused", { status: refusedWith });
      }
      if (error instanceof Protected || error instanceof MediaError) {
        setProperties({ hasPartialData: false });
        await saver.removeData(true);
        download.problem = toMediaError(error);
      }
      throw error;
    }
    // From now on, the browser may remember it like any other download.
    delete source.allowHttpStatus;
  };
}

// --- Files that the program in MediaHost.sys.mjs saves -----------------------

class HelperSaver extends DownloadSaver {
  #enqueue;
  #id = null; // of the download in the program
  #isCanceled = false;
  #path = null; // of the finished file

  /** `enqueue()` starts the download in the program and returns its answer. */
  constructor(enqueue) {
    super();
    this.#enqueue = enqueue;
  }

  async execute(setBytes, setProperties) {
    const { download } = this;
    this.#isCanceled = false;
    download.problem = null;
    MediaHost.retain(this);
    try {
      await this.#start();
      const name = await this.#follow(setBytes);
      const folder = PathUtils.parent(download.target.path);
      this.#path = PathUtils.join(folder, name);
      download.target.path = this.#path;
      setProperties({ hasPartialData: false });
      this.addToHistory();
      MediaHost.release(this);
    } catch (error) {
      if (!this.#isCanceled) {
        download.problem = toMediaError(error);
        setProperties({ hasPartialData: false });
      }
      throw error;
    }
  }

  /** Begins the download, or goes on with one that was stopped. */
  async #start() {
    if (this.#id) {
      try {
        await MediaHost.ask("resume", { download: this.#id });
        return;
      } catch (error) {
        if (error.code != "not_found") {
          throw error;
        }
      }
    }
    this.#id = (await this.#enqueue()).id;
  }

  /** Returns the name of the finished file. */
  async #follow(setBytes) {
    while (true) {
      if (this.#isCanceled) {
        await this.#stop();
        throw new DownloadError({ message: "The user has stopped it." });
      }
      const { downloads } = await MediaHost.ask("status", {
        download: this.#id,
      });
      const { state, done, total, fraction, files, error } = downloads[0];
      this.download.step = state; // for the panel
      if (state == "completed") {
        return files[0];
      }
      if (state == "failed") {
        throw new HostError({ message: error });
      }
      // Nobody knows the size of a stream in pieces, but it can be estimated.
      const size =
        total ?? (fraction > 0.01 ? Math.round(done / fraction) : -1);
      setBytes(done ?? 0, size, true);
      await new Promise(resolve => lazy.setTimeout(resolve, ASK_EVERY));
    }
  }

  async #stop() {
    try {
      await MediaHost.ask("pause", { download: this.#id });
    } catch {
      // It is almost finished, and can't be paused any more.
      await this.removeData();
    }
  }

  cancel() {
    this.#isCanceled = true;
  }

  async removeData(canRemoveFinalTarget = false) {
    const id = this.#id;
    this.#id = null;
    if (id) {
      await MediaHost.tell("cancel", { download: id });
    }
    MediaHost.release(this);
    if (canRemoveFinalTarget && this.#path) {
      await IOUtils.remove(this.#path, { ignoreAbsent: true });
    }
  }

  /** The program can't go on with it when the browser has been closed. */
  toSerializable() {
    return null;
  }
}

/** The helper programs don't use the proxy of the browser. */
async function refuseProxy(url) {
  const service = Cc[
    "@mozilla.org/network/protocol-proxy-service;1"
  ].getService(Ci.nsIProtocolProxyService);
  const proxy = await new Promise(resolve => {
    service.asyncResolve(Services.io.newURI(url), 0, {
      onProxyAvailable: (_request, _uri, info) => resolve(info),
    });
  });
  if (proxy && proxy.type != "direct") {
    throw new MediaError("media-error-proxy");
  }
}

let lastTab = 0;

/** Starts a stream in the program, and loads the playlists that it still needs. */
async function enqueueStream(page, stream, options) {
  const tab = ++lastTab;
  const wanted = [stream.url];
  const { source, mimeType } = stream;
  try {
    for (let round = 0; ; round++) {
      for (const url of stream.unchecked(...wanted)) {
        const text = await loadText(url, source);
        page.add({ url, text, contentType: mimeType, source });
      }
      if (stream.protectedBy) {
        throw new Protected(stream.protectedBy);
      }
      if (stream.problem) {
        throw new MediaError(`media-error-manifest-${stream.problem}`);
      }
      const { streams } = await MediaHost.ask("detect_streams", {
        tab,
        new_page: true,
        responses: wanted.map(url => ({
          url,
          text: stream.contents.get(address(url)).text,
          content_type: mimeType,
          referer: source.referrerInfo?.computedReferrerSpec ?? "",
          user_agent: source.userAgent,
        })),
      });
      const { id } = streams.find(({ url }) => url == stream.url);
      try {
        return await MediaHost.ask("enqueue_download", {
          stream: id,
          ...options,
        });
      } catch (error) {
        if (error.code != "content_needed" || round >= MAX_ROUNDS) {
          throw error;
        }
        wanted.push(...error.urls);
      }
    }
  } finally {
    MediaHost.tell("detect_streams", { tab, new_page: true });
  }
}

// -----------------------------------------------------------------------------

const started = { true: [], false: [] }; // in private windows, and in others

const browserList = isPrivate =>
  lazy.Downloads.getList(lazy.Downloads[isPrivate ? "PRIVATE" : "PUBLIC"]);

async function start(download, isPrivate) {
  const list = await browserList(isPrivate);
  const mine = started[isPrivate];
  mine.unshift(download);
  // The panel shows it already, so the browser needn't open its own list: not
  // now, and not at the end of the first download of all.
  download.openDownloadsListOnStart = false;
  Services.prefs.setBoolPref("browser.download.panel.shown", true);
  await list.addView({
    onDownloadRemoved(removed) {
      if (removed == download) {
        mine.splice(mine.indexOf(download), 1);
        list.removeView(this);
      }
    },
  });
  await list.add(download);
  download.start().catch(() => {}); // The list shows what went wrong.
}

const sourceOf = ({ url, source }) => ({
  url,
  isPrivate: source.isPrivate,
  userContextId: source.userContextId,
  referrerInfo: source.referrerInfo,
  cookieJarSettings: source.cookieJarSettings,
  loadingPrincipal: source.loadingPrincipal,
});

/** A download that the program in MediaHost.sys.mjs runs. */
async function startWithHelper(window, name, source, enqueue) {
  await refuseProxy(source.url);
  const { isPrivate } = source;
  const path = await choosePath(window, name, "mp4", isPrivate);
  if (!path) {
    return;
  }
  const download = await lazy.Downloads.createDownload({
    source,
    target: { path },
  });
  const options = {
    name: PathUtils.filename(path).replace(/\.[^.]+$/, ""),
    folder: PathUtils.parent(path),
  };
  download.saver = new HelperSaver(() => enqueue(options));
  download.saver.download = download;
  await start(download, isPrivate);
}

export const MediaDownloads = {
  /** What was started here and is still in the browser's list, the newest first. */
  list: isPrivate => started[!!isPrivate],

  /** Stop it, and forget it. A finished file stays. */
  async remove(download) {
    const list = await browserList(download.source.isPrivate);
    await list.remove(download);
    await download.finalize(/* aRemovePartialData */ true);
  },

  /** Save one stream of a page. `video` and `audio` are ids of its tracks. */
  async save(window, page, stream, { name, video, audio, audioOnly }) {
    if (stream.protectedBy) {
      throw new Protected(stream.protectedBy);
    }
    const source = sourceOf(stream);
    if (isManifest(stream.kind)) {
      await startWithHelper(window, name, source, options =>
        enqueueStream(page, stream, {
          ...options,
          video: video ?? "",
          audio: audio ?? "",
          audio_only: !!audioOnly,
        })
      );
      return;
    }
    const { isPrivate } = source;
    let path = await choosePath(window, name, endingFor(stream), isPrivate);
    if (!path) {
      return;
    }
    if (Services.prefs.getBoolPref("browser.download.useDownloadDir", true)) {
      // This creates the file, so no other download gets the same name.
      const file = new lazy.FileUtils.File(path);
      ({ path } = lazy.DownloadPaths.createNiceUniqueFile(file));
    }
    const download = await lazy.Downloads.createDownload({
      source,
      target: { path, partFilePath: `${path}.part` },
    });
    download.tryToKeepPartialData = true;
    addCheck(download);
    await start(download, isPrivate);
  },

  /** What yt-dlp finds on a page. */
  async lookAt(url) {
    await refuseProxy(url);
    return MediaHost.ask("probe_formats", { url });
  },

  /** Save the video that yt-dlp has found on a page. */
  async savePage(window, { url, name, isPrivate }, { format, audioOnly }) {
    await startWithHelper(window, name, { url, isPrivate }, options =>
      MediaHost.ask("enqueue_download", {
        ...options,
        url,
        format: format ?? "",
        audio_only: !!audioOnly,
      })
    );
  },
};
