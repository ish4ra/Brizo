/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * The panel of the Media Grabber: what the current page offers, with a choice of
 * qualities, and the downloads that were started here.
 */

import { isBetter } from "./Manifests.sys.mjs";
import { MediaError } from "./MediaShared.sys.mjs";
import { isManifest } from "./Streams.sys.mjs";

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  DownloadUtils: "resource://gre/modules/DownloadUtils.sys.mjs",
  FileUtils: "resource://gre/modules/FileUtils.sys.mjs",
  MediaDetector:
    "moz-src:///browser/components/additions/media/MediaDetector.sys.mjs",
  MediaDownloads:
    "moz-src:///browser/components/additions/media/MediaDownloads.sys.mjs",
  MediaHost: "moz-src:///browser/components/additions/media/MediaHost.sys.mjs",
  PrivateBrowsingUtils: "resource://gre/modules/PrivateBrowsingUtils.sys.mjs",
  toMediaError:
    "moz-src:///browser/components/additions/media/MediaDownloads.sys.mjs",
});

const ICONS = "chrome://browser/content/additions/icons/";
const SKIN = "chrome://global/skin/icons/";
const SIGNS = {
  hls: "video",
  dash: "video",
  video: "video",
  audio: "sound",
  archive: "package",
  image: "image",
};
const ORDER = [...Object.keys(SIGNS), "protected"];
const REFRESH_EVERY = 500; // milliseconds, while a download runs
const MAX_IMAGES = 100;
const SOUND_ONLY = "sound-only";

const panels = new WeakMap(); // view -> Panel
const pageVideos = new WeakMap(); // window of a page -> what yt-dlp has found

/** Seconds as 1:23 or 1:02:03. */
function formatDuration(seconds) {
  const parts = [Math.floor(seconds / 60) % 60, Math.floor(seconds) % 60];
  const hours = Math.floor(seconds / 3600);
  const texts = parts.map(part => String(part).padStart(2, "0"));
  return hours ? [hours, ...texts].join(":") : `${parts[0]}:${texts[1]}`;
}

const formatSize = bytes =>
  lazy.DownloadUtils.convertByteUnits(bytes).join(" ");

/** The name of a language in the language of the browser. */
function nameOfLanguage(code) {
  try {
    return Services.intl.getLocaleDisplayNames(undefined, [code])[0] || code;
  } catch {
    return code;
  }
}

/** The best track for every height or every language: Map(key -> track). */
function bestOfEach(tracks, keyOf, isBetterThan) {
  const winners = new Map();
  for (const track of tracks) {
    const key = keyOf(track);
    if (!winners.has(key) || isBetterThan(track, winners.get(key))) {
      winners.set(key, track);
    }
  }
  return winners;
}

/** One entry for every height, the best first. */
const qualitiesOf = (tracks, isBetterThan) =>
  [...bestOfEach(tracks, ({ height }) => height, isBetterThan).values()].sort(
    (a, b) => b.height - a.height
  );

const languageOf = sound =>
  sound?.language ? nameOfLanguage(sound.language) : (sound?.name ?? "");

/** What the user can choose for a stream: [{value, label | l10n}]. */
function choicesForStream({ tracks }) {
  const videos = tracks.filter(({ kind }) => kind == "video");
  const sounds = tracks.filter(({ kind }) => kind == "audio");
  const qualities = qualitiesOf(
    videos.filter(({ height }) => height),
    isBetter
  ).map(({ id, height }) => ({ value: id, label: `${height}p` }));
  if (qualities.length && sounds.length) {
    qualities.push({ value: SOUND_ONLY, l10n: "media-choice-sound" });
  }
  let languages = [...bestOfEach(sounds, languageOf, isBetter)]
    .filter(([label]) => label)
    .map(([label, { id }]) => ({ value: id, label }));
  if (videos.length && languages.length) {
    // Every quality has a sound that belongs to it. It comes first. If it is in
    // the same files as the pictures, nobody says its language.
    const own = languageOf(sounds.find(({ id }) => id == videos[0].sound));
    languages = [
      own
        ? { value: "", label: own }
        : { value: "", l10n: "media-choice-default-sound" },
      ...languages.filter(({ label }) => label != own),
    ];
  }
  return { qualities, languages };
}

/** The same for the video that yt-dlp has found on a page. */
function choicesForVideo({ formats }) {
  const isPlain = ({ video_codec }) => /^(?:avc|h264)/.test(video_codec ?? "");
  const videos = qualitiesOf(
    formats.filter(
      ({ height, video_codec: codec }) => height && codec != "none"
    ),
    // Every player can play H.264.
    (a, b) => (isPlain(a) == isPlain(b) ? a.bitrate > b.bitrate : isPlain(a))
  );
  return {
    qualities: [
      { value: "", l10n: "media-choice-best" },
      ...videos.map(({ id, height }) => ({ value: id, label: `${height}p` })),
      { value: SOUND_ONLY, l10n: "media-choice-sound" },
    ],
    languages: [],
  };
}

/** An entry of the panel: a sign, a name, details, a choice, and buttons. */
class Row {
  constructor(panel, sign, name) {
    this.panel = panel;
    this.icon = panel.make("img", "media-sign", { src: sign, alt: "" });
    this.name = panel.make("div", "media-name");
    this.name.textContent = this.name.title = name;
    this.details = panel.make("div", "media-details");
    this.text = panel.make("div");
    this.text.append(this.name, this.details);
    this.buttons = panel.make("div", "media-buttons");
    this.choices = panel.make("div", "media-choices");
    this.note = panel.make("div", "media-note", { role: "alert" });
    this.element = panel.make("div", "media-row", { role: "group" });
    this.element.setAttribute("aria-label", name);
    this.element.append(
      this.icon,
      this.text,
      this.buttons,
      this.choices,
      this.note
    );
  }

  /** Every detail is a text, or [id of a text, arguments]. */
  setDetails(...details) {
    const key = JSON.stringify(details);
    if (key == this.shownDetails) {
      return;
    }
    this.shownDetails = key;
    this.details.replaceChildren(
      ...details.filter(Boolean).map(detail => {
        const part = this.panel.make("span");
        if (typeof detail == "string") {
          part.textContent = detail;
        } else {
          this.panel.document.l10n.setAttributes(part, ...detail);
        }
        return part;
      })
    );
  }

  addButton(id, icon, onClick) {
    const button = this.panel.makeButton(id, icon, onClick);
    this.buttons.append(button);
    return button;
  }

  /** Returns the list, or null if there is nothing to choose. */
  addChoice(id, options) {
    if (options.length < 2) {
      return null;
    }
    const { document } = this.panel;
    const list = document.createXULElement("menulist");
    // With data-l10n-id it would lose the label of the selected item.
    document.l10n.formatValue(id).then(text => {
      list.setAttribute("aria-label", text);
      list.setAttribute("tooltiptext", text);
    });
    const popup = document.createXULElement("menupopup");
    for (const { value, label, l10n } of options) {
      const item = document.createXULElement("menuitem");
      item.setAttribute("value", value);
      if (l10n) {
        document.l10n.setAttributes(item, l10n);
      } else {
        item.setAttribute("label", label);
      }
      popup.append(item);
    }
    list.append(popup);
    this.choices.append(list); // It selects the first item.
    return list;
  }

  setNote(error) {
    this.note.replaceChildren();
    if (!error) {
      return;
    }
    const text = this.panel.make("span");
    this.panel.document.l10n.setAttributes(text, error.id, error.args);
    this.note.append(text);
    if (error.needsSetup) {
      this.note.append(
        this.panel.makeButton("media-set-up", null, () =>
          this.panel.openSettings()
        )
      );
    }
  }

  /** Run something that can fail, and show why it did. */
  async attempt(button, action) {
    this.setNote(null);
    button.disabled = true;
    try {
      await action();
    } catch (error) {
      this.setNote(lazy.toMediaError(error));
    }
    button.disabled = false;
  }
}

class Panel {
  #streamRows = new Map(); // id of the stream -> Row
  #downloadRows = new Map(); // Download -> Row
  #page = null;
  #timer = null;

  constructor(view) {
    this.view = view;
    this.window = view.documentGlobal;
    this.document = view.ownerDocument;
    this.isPrivate = lazy.PrivateBrowsingUtils.isWindowPrivate(this.window);
    this.#build();
  }

  // --- Parts ----------------------------------------------------------------

  make(tag, className, attributes = {}) {
    const element = this.document.createElement(tag);
    if (className) {
      element.className = className;
    }
    for (const [name, value] of Object.entries(attributes)) {
      element.setAttribute(name, value);
    }
    return element;
  }

  makeButton(id, icon, onClick) {
    const button = this.make("moz-button", "", { size: "small" });
    if (icon) {
      button.setAttribute("type", "ghost");
      button.setAttribute("iconsrc", icon);
    }
    this.document.l10n.setAttributes(button, id);
    button.addEventListener("click", () => onClick(button));
    return button;
  }

  #makeText(tag, className, id) {
    const element = this.make(tag, className);
    this.document.l10n.setAttributes(element, id);
    return element;
  }

  #build() {
    const header = this.document.createXULElement("hbox");
    header.className = "panel-header panel-header-with-info-button";
    const heading = this.make("h1");
    heading.append(this.#makeText("span", "", "media-title"));
    const settings = this.makeButton(
      "media-settings",
      `${SKIN}settings.svg`,
      () => this.openSettings()
    );
    settings.classList.add("panel-info-button");
    header.append(heading, settings);

    this.empty = this.make("div", "media-empty");
    this.empty.append(
      this.make("img", "", { src: `${ICONS}media.svg`, alt: "" }),
      this.#makeText("p", "", "media-empty"),
      this.#makeText("p", "", "media-empty-hint")
    );
    this.streams = this.make("div");
    this.images = this.make("details", "media-images");
    this.imagesTitle = this.make("summary");
    this.imageList = this.make("div");
    this.images.append(this.imagesTitle, this.imageList);
    this.search = this.make("div");
    this.downloadsTitle = this.#makeText("h2", "", "media-downloads");
    this.downloads = this.make("div");

    const body = this.document.createXULElement("vbox");
    body.className = "panel-subview-body";
    body.append(
      this.empty,
      this.streams,
      this.images,
      this.search,
      this.downloadsTitle,
      this.downloads
    );
    this.view.setAttribute("mainview-with-header", "true");
    this.view.setAttribute("closemenu", "none"); // when a button is clicked
    this.view.append(
      header,
      this.document.createXULElement("toolbarseparator"),
      body,
      this.#makeText("p", "media-rights", "media-rights")
    );
  }

  openSettings() {
    this.window.openPreferences("paneGrabber");
    this.view.closest("panel")?.hidePopup();
  }

  // --- The page ---------------------------------------------------------------

  show() {
    this.isShown = true;
    this.refresh();
  }

  hide() {
    this.isShown = false;
    this.window.clearTimeout(this.#timer);
  }

  refresh() {
    if (!this.isShown) {
      return;
    }
    const browser = this.window.gBrowser.selectedBrowser;
    const tab = browser.browsingContext;
    const page = tab.currentWindowGlobal;
    if (page != this.#page) {
      this.#page = page;
      this.#streamRows.clear();
      this.streams.replaceChildren();
      this.imageList.replaceChildren();
      this.#showSearch(browser.currentURI, browser.contentTitle);
    }
    const streams = lazy.MediaDetector.get(tab);
    this.#showStreams(streams, browser.contentTitle);
    this.#showDownloads();
  }

  #showStreams(page, title) {
    const all = page?.streams ?? [];
    const images = all.filter(({ kind }) => kind == "image");
    const others = all.filter(({ kind }) => kind != "image");
    this.empty.hidden = !!others.length;
    this.images.hidden = !images.length;
    this.document.l10n.setAttributes(this.imagesTitle, "media-images", {
      count: images.length,
    });
    const shown = new Set();
    for (const stream of [...others, ...images.slice(0, MAX_IMAGES)]) {
      shown.add(stream.id);
      let row = this.#streamRows.get(stream.id);
      if (!row) {
        row = this.#makeStreamRow(page, stream, title);
        this.#streamRows.set(stream.id, row);
        this.#insert(row, stream.kind);
      }
      this.#updateStreamRow(row, stream);
    }
    for (const [id, row] of this.#streamRows) {
      if (!shown.has(id)) {
        row.element.remove();
        this.#streamRows.delete(id);
      }
    }
  }

  /** Videos first. A new entry never changes the order of the others. */
  #insert(row, kind) {
    row.order = ORDER.indexOf(kind);
    const list = kind == "image" ? this.imageList : this.streams;
    const rows = [...this.#streamRows.values()];
    const next = [...list.children].find(
      element => rows.find(other => other.element == element).order > row.order
    );
    list.insertBefore(row.element, next ?? null);
  }

  #makeStreamRow(page, stream, title) {
    const isStream = isManifest(stream.kind);
    const name = isStream ? title || stream.name : stream.name || title;
    const row = new Row(this, `${ICONS}${SIGNS[stream.kind]}.svg`, name);
    row.element.title = stream.url;
    row.save = row.addButton("media-save", null, button =>
      row.attempt(button, async () => {
        if (isStream) {
          await this.#checkHelper(
            "savesStreams",
            "media-error-no-stream-tools"
          );
        }
        const quality = row.quality?.value ?? "";
        const isSound = quality == SOUND_ONLY;
        await lazy.MediaDownloads.save(this.window, page, stream, {
          name,
          video: isSound ? "" : quality,
          audio: row.language?.value ?? "",
          audioOnly: isSound,
        });
        this.#showDownloads();
      })
    );
    return row;
  }

  #updateStreamRow(row, stream) {
    const { kind, name, size, duration, protectedBy, problem, isLive } = stream;
    if (protectedBy) {
      if (!row.isProtected) {
        row.isProtected = row.save.hidden = true;
        row.choices.replaceChildren();
        row.icon.src = `${SKIN}security.svg`;
        row.setDetails(["media-protected", { system: protectedBy }]);
        this.#insert(row, "protected");
      }
      return;
    }
    row.save.hidden = !!problem || isLive;
    row.setDetails(
      [`media-kind-${kind}`],
      duration && formatDuration(duration),
      isManifest(kind) ? name : size && formatSize(size),
      isLive && ["media-live"],
      problem && [`media-error-manifest-${problem}`]
    );
    if (stream.tracks.length && !row.hasChoices) {
      row.hasChoices = true;
      const { qualities, languages } = choicesForStream(stream);
      row.quality = row.addChoice("media-quality", qualities);
      row.language = row.addChoice("media-language", languages);
    }
  }

  /** Streams and the videos of pages need programs that the user installs. */
  async #checkHelper(ability, id) {
    let state = await lazy.MediaHost.check();
    if (!state[ability]) {
      state = await lazy.MediaHost.check({ again: true });
    }
    if (!state[ability]) {
      const error = new MediaError(id);
      error.needsSetup = true;
      throw error;
    }
  }

  // --- The video that yt-dlp finds --------------------------------------------

  #showSearch(uri, title) {
    this.search.replaceChildren();
    if (!uri.schemeIs("http") && !uri.schemeIs("https")) {
      return;
    }
    const page = this.#page;
    const found = pageVideos.get(page);
    if (found) {
      this.search.append(this.#makeVideoRow(uri.spec, found).element);
      return;
    }
    const row = new Row(this, `${SKIN}search-glass.svg`, title);
    this.document.l10n.setAttributes(row.name, "media-search-title");
    row.setDetails(["media-search-details"]);
    row.addButton("media-search", null, button =>
      row.attempt(button, async () => {
        if (lazy.MediaDetector.get(page.browsingContext)?.protectedBy) {
          throw new MediaError("media-error-protected");
        }
        await this.#checkHelper("savesPages", "media-error-no-page-tools");
        row.setDetails(["media-searching"]);
        row.element.classList.add("busy");
        try {
          pageVideos.set(page, await lazy.MediaDownloads.lookAt(uri.spec));
        } finally {
          row.setDetails(["media-search-details"]);
          row.element.classList.remove("busy");
        }
        if (this.#page == page) {
          this.#showSearch(uri, title);
        }
      })
    );
    this.search.append(row.element);
  }

  #makeVideoRow(url, video) {
    const row = new Row(this, `${ICONS}video.svg`, video.title || url);
    row.setDetails(
      ["media-kind-page"],
      video.duration && formatDuration(video.duration),
      video.is_live && ["media-live"]
    );
    if (!video.is_live) {
      row.quality = row.addChoice(
        "media-quality",
        choicesForVideo(video).qualities
      );
      row.addButton("media-save", null, button =>
        row.attempt(button, async () => {
          const quality = row.quality.value;
          const isSound = quality == SOUND_ONLY;
          const page = { url, name: video.title, isPrivate: this.isPrivate };
          await lazy.MediaDownloads.savePage(this.window, page, {
            format: isSound ? "" : quality,
            audioOnly: isSound,
          });
          this.#showDownloads();
        })
      );
    }
    return row;
  }

  // --- Downloads --------------------------------------------------------------

  #showDownloads() {
    this.window.clearTimeout(this.#timer);
    const downloads = lazy.MediaDownloads.list(this.isPrivate);
    this.downloadsTitle.hidden = !downloads.length;
    for (const [download, row] of this.#downloadRows) {
      if (!downloads.includes(download)) {
        row.element.remove();
        this.#downloadRows.delete(download);
      }
    }
    for (const download of downloads.toReversed()) {
      let row = this.#downloadRows.get(download);
      if (!row) {
        row = this.#makeDownloadRow(download);
        this.#downloadRows.set(download, row);
        this.downloads.prepend(row.element);
      }
      this.#updateDownloadRow(row, download);
    }
    if (this.isShown && downloads.some(({ stopped }) => !stopped)) {
      this.#timer = this.window.setTimeout(
        () => this.#showDownloads(),
        REFRESH_EVERY
      );
    }
  }

  #makeDownloadRow(download) {
    const row = new Row(this, `${SKIN}shaft-arrow-down.svg`, "");
    row.progress = this.make("progress", "media-progress", { max: 100 });
    row.name.after(row.progress);
    const then = action => async () => {
      await action();
      this.#showDownloads();
    };
    row.pause = row.addButton(
      "media-pause",
      `${ICONS}pause.svg`,
      then(() => download.cancel())
    );
    const start = then(async () => {
      download.start().catch(() => {}); // The entry shows what went wrong.
    });
    row.resume = row.addButton("media-resume", `${ICONS}play.svg`, start);
    row.retry = row.addButton("media-retry", `${SKIN}reload.svg`, start);
    row.folder = row.addButton("media-show-file", `${SKIN}folder.svg`, () =>
      new lazy.FileUtils.File(download.target.path).reveal()
    );
    row.remove = row.addButton(
      "media-cancel",
      `${SKIN}close.svg`,
      then(() => lazy.MediaDownloads.remove(download))
    );
    return row;
  }

  #updateDownloadRow(row, download) {
    const { stopped, succeeded, error, target, step } = download;
    const name = PathUtils.filename(target.path);
    row.name.textContent = row.name.title = name;
    row.element.setAttribute("aria-label", name);
    const isPaused = stopped && !succeeded && !error;
    row.pause.hidden = stopped || step == "merging";
    row.resume.hidden = !isPaused;
    row.retry.hidden = !error;
    row.folder.hidden = !succeeded;
    row.progress.hidden = succeeded || !!error;
    row.progress.classList.toggle("paused", isPaused);
    if (download.hasProgress) {
      row.progress.value = download.progress;
    } else {
      row.progress.removeAttribute("value");
    }
    this.document.l10n.setAttributes(
      row.remove,
      succeeded || error ? "media-remove" : "media-cancel"
    );
    if (error) {
      const { id, args } =
        download.problem ?? new MediaError("media-error-failed");
      row.setDetails([id, args]);
    } else if (succeeded) {
      row.setDetails(["media-saved"], formatSize(target.size));
    } else if (isPaused) {
      row.setDetails(["media-paused"]);
    } else if (step == "queued" || step == "merging") {
      row.setDetails([`media-step-${step}`]);
    } else {
      const [text, seconds] = lazy.DownloadUtils.getDownloadStatus(
        download.currentBytes,
        download.hasProgress ? download.totalBytes : -1,
        download.speed,
        row.secondsLeft
      );
      row.secondsLeft = seconds;
      row.setDetails(text);
    }
  }
}

export const MediaPanel = {
  show(view) {
    let panel = panels.get(view);
    if (!panel) {
      panel = new Panel(view);
      panels.set(view, panel);
    }
    panel.show();
  },

  hide(view) {
    panels.get(view)?.hide();
  },

  /** Something has changed on the page in the current tab of the window. */
  refresh(view) {
    panels.get(view)?.refresh();
  },
};
