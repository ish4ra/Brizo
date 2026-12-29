/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Saves what the Media Grabber has found. Everything becomes an ordinary
 * download of the browser, with its progress, pause and retry, its list, and
 * the marks that macOS and Windows put on files from the web. The browser does
 * all of it by itself, in the session of the page:
 *   - It loads a single file like any other download.
 *   - StreamJob.sys.mjs makes one file from a stream, or from separate files.
 *   - PlaybackJob.sys.mjs does it if a player loads its video in its own way.
 * If yt-dlp is installed, the program in MediaHost.sys.mjs can use it as well.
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
import { itemsOf } from "./Items.sys.mjs";
import { adjustChannel, loadText } from "./MediaLoader.sys.mjs";
import { MediaError, attempt } from "./MediaShared.sys.mjs";
import { PlaybackJob } from "./PlaybackJob.sys.mjs";
import { StreamJob } from "./StreamJob.sys.mjs";
import {
  address,
  extensionOf,
  isManifest,
  kindOfExtension,
} from "./Streams.sys.mjs";

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  AsyncShutdown: "resource://gre/modules/AsyncShutdown.sys.mjs",
  DownloadLastDir: "resource://gre/modules/DownloadLastDir.sys.mjs",
  DownloadPaths: "resource://gre/modules/DownloadPaths.sys.mjs",
  Downloads: "resource://gre/modules/Downloads.sys.mjs",
  FileUtils: "resource://gre/modules/FileUtils.sys.mjs",
  setTimeout: "resource://gre/modules/Timer.sys.mjs",
});

const ASK_EVERY = 500; // milliseconds
const BEST_HEIGHT = 1080; // that every player on every system can show
const HEIGHT_FOR_SOUND = 480; // With less, some players also take worse sound.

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

/** The same, but no other download can get the same name afterwards. */
async function reservePath(window, name, ending, isPrivate) {
  const path = await choosePath(window, name, ending, isPrivate);
  if (
    !path ||
    !Services.prefs.getBoolPref("browser.download.useDownloadDir", true)
  ) {
    return path;
  }
  const file = new lazy.FileUtils.File(path);
  return lazy.DownloadPaths.createNiceUniqueFile(file).path;
}

// --- Unfinished files --------------------------------------------------------

/** Nobody could go on with them after the browser has been closed. */
const unfinished = new Set(); // downloads

function remember(download) {
  if (!unfinished.size) {
    lazy.AsyncShutdown.profileBeforeChange.addBlocker(
      "Media Grabber: remove unfinished files",
      removeUnfinished
    );
  }
  unfinished.add(download);
}

function forget(download) {
  if (unfinished.delete(download) && !unfinished.size) {
    lazy.AsyncShutdown.profileBeforeChange.removeBlocker(removeUnfinished);
  }
}

async function removeUnfinished() {
  const downloads = [...unfinished];
  unfinished.clear(); // So that forget() doesn't let the browser end too early.
  for (const download of downloads) {
    await download.finalize();
    // The browser itself keeps the files of downloads that its end has stopped.
    await download.saver.removeData();
  }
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
  const { execute, removeData } = saver;
  let refusedWith = 0;
  source.allowHttpStatus = (_, status) => {
    refusedWith = status < 300 ? 0 : status;
    return !refusedWith;
  };
  saver.execute = async function (setBytes, setProperties) {
    download.problem = null;
    remember(download);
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
    forget(download);
    // From now on, the browser may remember it like any other download.
    source.allowHttpStatus = source.adjustChannel = null;
  };
  saver.removeData = async function (...options) {
    forget(download);
    await removeData.apply(this, options);
  };
}

// --- Files that the browser makes from many parts ----------------------------

/** Runs a job from StreamJob.sys.mjs or PlaybackJob.sys.mjs as a download. */
class JobSaver extends DownloadSaver {
  #job;
  #part;
  #stop = null;
  #isComplete = false;

  /** The job writes to the file `part`. */
  constructor(part, job) {
    super();
    this.#part = part;
    this.#job = job;
  }

  async execute(setBytes, setProperties) {
    const { download } = this;
    download.problem = null;
    this.#stop = new AbortController();
    remember(download);
    try {
      await this.#job.run(this.#stop.signal, (done, all) =>
        setBytes(done, all, true)
      );
      await checkSavedFile(this.#part);
      await IOUtils.move(this.#part, download.target.path);
      this.#isComplete = true;
      await this.#forget();
      setProperties({ hasPartialData: false });
      this.addToHistory();
    } catch (error) {
      if (this.#stop.signal.aborted) {
        throw new DownloadError({ message: "The user has stopped it." });
      }
      download.problem = toMediaError(error);
      if (error instanceof Protected) {
        setProperties({ hasPartialData: false });
        await this.#forget();
      }
      throw error;
    }
  }

  async #forget() {
    forget(this.download);
    await this.#job.close(this.#isComplete);
  }

  /** Not at once: the browser fails if the work ends while it still asks. */
  cancel() {
    const stop = this.#stop;
    Services.tm.dispatchToMainThread(() => stop?.abort());
  }

  async removeData(canRemoveFinalTarget = false) {
    await this.#forget();
    if (canRemoveFinalTarget || !this.#isComplete) {
      const { path } = this.download.target;
      await IOUtils.remove(path, { ignoreAbsent: true });
    }
  }

  /** What has arrived is of no use when the browser has been closed. */
  toSerializable() {
    return null;
  }
}

/**
 * A manifest or playlist as {url, text}, after it was checked for DRM. The
 * addresses in it build on `url`.
 */
async function contentOf(page, stream, url) {
  if (stream.unchecked(url).includes(url)) {
    const { mimeType, source } = stream;
    const answer = await loadText(url, source);
    page.add({ ...answer, askedFor: url, contentType: mimeType, source });
  }
  if (stream.protectedBy) {
    throw new Protected(stream.protectedBy);
  }
  // A server can also send something that is no manifest.
  const content = stream.contents.get(address(url));
  if (!content || content.problem) {
    throw new MediaError(
      `media-error-manifest-${content?.problem ?? "damaged"}`
    );
  }
  return { url: content.url, text: content.text };
}

/**
 * What StreamJob.sys.mjs needs for a choice from Items.sys.mjs. `language` is a
 * track with the sound that somebody wants instead of the usual one.
 */
async function wantedFor(page, { sources, isSound }, language) {
  const [{ stream }] = sources;
  if (isManifest(stream.kind) && !stream.manifest) {
    // Nobody knew the qualities until now.
    await contentOf(page, stream, stream.url);
    const { choices } = itemsOf({ streams: [stream] })[0];
    const found = choices.find(choice => !!choice.isSound == !!isSound);
    if (isSound && !found) {
      throw new MediaError("media-error-no-audio");
    }
    ({ sources } = found ?? choices[0]);
  }
  if (language) {
    sources = [
      ...(isSound ? [] : [{ ...sources[0], kinds: ["video"] }]),
      { stream, track: language, kinds: ["audio"] },
    ];
  }
  const wanted = [];
  for (const { stream: from, track, kinds } of sources) {
    const { kind, source, duration } = from;
    const url = track?.playlist || from.url;
    wanted.push({
      kinds,
      source,
      ...(isManifest(kind)
        ? { type: kind, ...(await contentOf(page, from, url)) }
        : { type: "file", url }),
      id: track?.id,
      size: track && duration && (track.bandwidth * duration) / 8,
    });
  }
  return wanted;
}

/** The page that plays an element, for PlaybackJob.sys.mjs. */
function pageOf({ frame }) {
  const { documentURI, documentPrincipal: principal, browsingContext } = frame;
  const { privateBrowsingId, userContextId } = principal.originAttributes;
  const { parentWindowContext } = browsingContext;
  let referrerInfo = null;
  if (parentWindowContext) {
    referrerInfo = Cc["@mozilla.org/referrer-info;1"].createInstance(
      Ci.nsIReferrerInfo
    );
    const { STRICT_ORIGIN_WHEN_CROSS_ORIGIN: policy } = Ci.nsIReferrerInfo;
    referrerInfo.init(policy, true, parentWindowContext.documentURI);
  }
  return {
    url: documentURI.spec,
    principal,
    referrerInfo,
    isPrivate: privateBrowsingId > 0,
    userContextId,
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

/** Whether the file is saved as it is, with everything in it. */
const isWhole = ([{ kinds }, sound]) => !sound && kinds.length == 2;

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
  /** What was started here and is still in the browser's list, latest first. */
  list: isPrivate => started[!!isPrivate],

  /** Stop it, and forget it. A finished file stays. */
  async remove(download) {
    const list = await browserList(download.source.isPrivate);
    await list.remove(download);
    await download.finalize(/* aRemovePartialData */ true);
  },

  /**
   * Save one choice of an item from Items.sys.mjs. `page` is the PageStreams
   * that it comes from, and `language` the track with another sound, if there
   * is one. Returns the download, or null if the user has changed their mind.
   */
  async save(window, page, item, choice, { name, language = null }) {
    if (item.protectedBy) {
      throw new Protected(item.protectedBy);
    }
    const { sources, isSound, height } = choice;
    const [first] = sources;
    let download;
    if (!first) {
      download = await this._saveFromPlayer(window, item, choice, name);
    } else if (isManifest(first.stream.kind) || !isWhole(sources)) {
      const wanted = await wantedFor(page, choice, language);
      const source = sourceOf(first.stream);
      const ending = isSound ? "m4a" : "mp4";
      // Without a height, nobody knows whether there are pictures.
      const needs = isSound ? "audio" : height && "video";
      const job = path => new StreamJob(path, wanted, { title: name, needs });
      download = await this._saveWith(window, job, { name, ending, source });
    } else {
      download = await this._saveFile(window, first.stream, name);
    }
    return download;
  },

  /** A file that the browser loads as it is. */
  async _saveFile(window, stream, name) {
    const source = {
      ...sourceOf(stream),
      adjustChannel: async channel => adjustChannel(channel, stream.source),
    };
    const { isPrivate } = source;
    const path = await reservePath(window, name, endingFor(stream), isPrivate);
    if (!path) {
      return null;
    }
    const download = await lazy.Downloads.createDownload({
      source,
      target: { path, partFilePath: `${path}.part` },
    });
    download.tryToKeepPartialData = true;
    addCheck(download);
    await start(download, isPrivate);
    return download;
  },

  /** A file that a job makes. `toJob(path)` returns the job. */
  async _saveWith(window, toJob, { name, ending, source }) {
    const { isPrivate } = source;
    const path = await reservePath(window, name, ending, isPrivate);
    if (!path) {
      return null;
    }
    const partFilePath = `${path}.part`;
    const download = await lazy.Downloads.createDownload({
      source,
      target: { path, partFilePath },
    });
    download.tryToKeepPartialData = true;
    download.saver = new JobSaver(partFilePath, toJob(partFilePath));
    download.saver.download = download;
    await start(download, isPrivate);
    return download;
  },

  /** A video that only its own player can load. */
  async _saveFromPlayer(window, { element, duration }, choice, name) {
    const { isSound } = choice;
    const page = pageOf(element);
    const kinds = isSound ? ["audio"] : ["video", "audio"];
    const canChoose = element.heights.length > 0;
    const usual = isSound && canChoose ? HEIGHT_FOR_SOUND : BEST_HEIGHT;
    const height = choice.height ?? usual;
    const wanted = { page, duration, kinds, height };
    const { url, isPrivate, userContextId } = page;
    return this._saveWith(
      window,
      path => new PlaybackJob(path, wanted, { title: name }),
      {
        name,
        ending: isSound ? "m4a" : "mp4",
        source: { url, isPrivate, userContextId },
      }
    );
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
