/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * The panel of the Media Grabber: a card for every video and every sound of the
 * page, with a button for each quality. One click saves it, and the card shows
 * how far it is.
 */

import { divide } from "./Items.sys.mjs";
import { MediaError, ignore } from "./MediaShared.sys.mjs";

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
  video: `${ICONS}video.svg`,
  audio: `${ICONS}sound.svg`,
  archive: `${ICONS}package.svg`,
  image: `${ICONS}image.svg`,
};
const PICTURE = [96, 54]; // the size of the picture of a video, in pixels
const THUMBNAIL = [84, 63]; // and of an image
const REFRESH_EVERY = 500; // milliseconds, while a download runs
const MAX_CARDS = 60;
const MAX_IMAGES = 100;

const MANY = 5; // buttons in a card. More of them hide behind another one.
const FIRST = 3;

const panels = new WeakMap(); // view -> Panel
const owners = new WeakMap(); // download -> {page, item, label}
const pageVideos = new WeakMap(); // window of a page -> what yt-dlp has found

ChromeUtils.defineLazyGetter(
  lazy,
  "texts",
  () => new Localization(["browser/additions.ftl"], /* aSync */ true)
);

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

/** A download: its progress, what went wrong, and buttons for it. */
class Line {
  constructor(panel, download) {
    this.panel = panel;
    this.download = download;
    this.element = panel.make("div", "media-line", { role: "group" });
    this.name = panel.make("span", "media-line-name");
    this.state = panel.make("span", "media-line-state");
    this.progress = panel.make("progress", "media-progress", { max: 100 });
    const text = panel.make("div", "media-line-text");
    text.append(this.name, this.state);
    this.buttons = panel.make("div", "media-line-buttons");
    this.element.append(text, this.buttons, this.progress);
    const then = action => async () => {
      await action();
      panel.showDownloads();
    };
    const add = (id, icon, action) => {
      const button = panel.makeButton(id, icon, action);
      this.buttons.append(button);
      return button;
    };
    const start = then(() => {
      download.start().catch(() => {}); // The line shows what went wrong.
    });
    this.pause = add(
      "media-pause",
      `${ICONS}pause.svg`,
      then(() => download.cancel())
    );
    this.resume = add("media-resume", `${ICONS}play.svg`, start);
    this.retry = add("media-retry", `${SKIN}reload.svg`, start);
    this.folder = add("media-show-file", `${SKIN}folder.svg`, () =>
      new lazy.FileUtils.File(download.target.path).reveal()
    );
    this.remove = add(
      "media-cancel",
      `${SKIN}close.svg`,
      then(() => lazy.MediaDownloads.remove(download))
    );
  }

  /** `label` is short, for a line that is a part of a card. */
  update(label) {
    const { stopped, succeeded, error, target, step } = this.download;
    const name = label ?? PathUtils.filename(target.path);
    this.name.textContent = this.name.title = name;
    this.element.setAttribute("aria-label", name);
    const isPaused = stopped && !succeeded && !error;
    this.element.classList.toggle("done", succeeded);
    this.element.classList.toggle("failed", !!error);
    this.element.classList.toggle("paused", isPaused);
    this.pause.hidden = stopped || step == "merging";
    this.resume.hidden = !isPaused;
    this.retry.hidden = !error;
    this.folder.hidden = !succeeded;
    this.panel.document.l10n.setAttributes(
      this.remove,
      succeeded || error ? "media-remove" : "media-cancel"
    );
    this.#showProgress();
    this.#showState({ error, succeeded, isPaused, step, target });
  }

  #showProgress() {
    const { succeeded, error, hasProgress, progress } = this.download;
    this.progress.hidden = succeeded || !!error;
    if (hasProgress) {
      this.progress.value = progress;
    } else {
      this.progress.removeAttribute("value");
    }
  }

  #showState({ error, succeeded, isPaused, step, target }) {
    const say = (id, args) =>
      this.panel.document.l10n.setAttributes(this.state, id, args);
    if (error) {
      const { problem } = this.download;
      const { id, args } = problem ?? new MediaError("media-error-failed");
      say(id, args);
    } else if (succeeded) {
      say("media-saved", { size: formatSize(target.size) });
    } else if (isPaused) {
      say("media-paused");
    } else if (step == "queued" || step == "merging") {
      say(`media-step-${step}`);
    } else if (!this.download.currentBytes) {
      say("media-step-starting");
    } else {
      this.state.removeAttribute("data-l10n-id");
      this.state.textContent = this.#describeProgress();
    }
  }

  /** Such as "12 of 145 MB · 40s left" */
  #describeProgress() {
    const { currentBytes, hasProgress, totalBytes, speed } = this.download;
    const { DownloadUtils } = lazy;
    const amount = DownloadUtils.getTransferTotal(
      currentBytes,
      hasProgress ? totalBytes : -1
    );
    if (!hasProgress || !speed) {
      return amount;
    }
    const [time, seconds] = DownloadUtils.getTimeLeft(
      (totalBytes - currentBytes) / speed,
      this.secondsLeft
    );
    this.secondsLeft = seconds;
    return `${amount} · ${time}`;
  }
}

/** Something that the page offers, with buttons that save it. */
class Card {
  #shownChoices = "";
  #shownDetails = "";
  #showsAll = false; // all qualities, and not only the best ones
  #hasPicture = false;
  #isDrawing = false;

  constructor(panel, sign, title) {
    this.panel = panel;
    this.element = panel.make("article", "media-card");
    this.picture = panel.make("div", "media-picture");
    this.sign = panel.make("img", "media-sign", { src: sign, alt: "" });
    this.length = panel.make("span", "media-length");
    this.picture.append(this.sign, this.length);
    this.element.classList.toggle("no-picture", sign != SIGNS.video);
    this.title = panel.make("h2", "media-name");
    this.details = panel.make("div", "media-details");
    const text = panel.make("div", "media-text");
    text.append(this.title, this.details);
    this.choices = panel.make("div", "media-choices");
    this.note = panel.make("div", "media-note", { role: "alert" });
    this.lines = panel.make("div", "media-lines");
    this.element.append(
      this.picture,
      text,
      this.choices,
      this.note,
      this.lines
    );
    this.setTitle(title);
  }

  setTitle(title) {
    if (this.title.textContent != title) {
      this.title.textContent = this.title.title = title;
      this.element.setAttribute("aria-label", title);
    }
  }

  /** Every detail is a text, or [id of a text, arguments]. */
  setDetails(...details) {
    const key = JSON.stringify(details);
    if (key != this.#shownDetails) {
      this.#shownDetails = key;
      this.details.replaceChildren(
        ...details.filter(Boolean).map(detail => {
          const part = this.panel.make("span");
          if (typeof detail == "string") {
            part.textContent = detail;
          } else {
            this.panel.document.l10n.setAttributes(part, ...detail);
            part.classList.toggle("now", detail[0] == "media-playing");
          }
          return part;
        })
      );
    }
  }

  setNote(error) {
    this.note.replaceChildren();
    if (error) {
      const text = this.panel.make("span");
      this.panel.document.l10n.setAttributes(text, error.id, error.args);
      this.note.append(text);
    }
  }

  /** One button for each of [{id, name | l10nId, size, title}]. */
  setChoices(choices, onClick) {
    const key = JSON.stringify(choices);
    if (key == this.#shownChoices) {
      return;
    }
    this.#shownChoices = key;
    const buttons = choices.map(choice => this.#makeChoice(choice, onClick));
    buttons[0]?.classList.add("primary");
    if (choices.length > MANY) {
      const others = buttons.filter(
        (_, i) => i >= FIRST && choices[i].id != "sound"
      );
      others.forEach(button => (button.hidden = !this.#showsAll));
      const more = this.panel.make("button", "media-choice more");
      more.append(
        this.panel.make("img", "", { src: `${SKIN}more.svg`, alt: "" })
      );
      more.hidden = this.#showsAll;
      this.panel.document.l10n.setAttributes(more, "media-more-qualities");
      more.addEventListener("click", () => {
        this.#showsAll = more.hidden = true;
        others.forEach(button => (button.hidden = false));
        others[0].focus();
      });
      buttons.push(more);
    }
    this.choices.replaceChildren(...buttons);
  }

  #makeChoice({ id, name, l10nId, size, title }, onClick) {
    const { panel } = this;
    const { l10n } = panel.document;
    const button = panel.make("button", "media-choice");
    const text = panel.make("span", "media-choice-name");
    if (name) {
      text.textContent = name;
    } else {
      l10n.setAttributes(text, l10nId);
    }
    const sign = id == "sound" ? "sound" : "download";
    button.append(
      panel.make("img", "", { src: `${ICONS}${sign}.svg`, alt: "" }),
      text
    );
    if (size) {
      const second = panel.make("span", "media-choice-size");
      second.textContent = size;
      button.append(second);
    }
    l10n.setAttributes(button, title, { quality: name ?? "" });
    button.addEventListener("click", () => this.#save(button, id, onClick));
    return button;
  }

  async #save(button, id, onClick) {
    this.setNote(null);
    button.disabled = true;
    try {
      await onClick(id);
    } catch (error) {
      this.setNote(lazy.toMediaError(error));
    }
    button.disabled = false;
    this.panel.showDownloads();
  }

  /** A list of languages, [{value, label | l10nId}], the usual one first. */
  setLanguages(options) {
    if (this.languages) {
      return;
    }
    const { document } = this.panel;
    this.languages = document.createXULElement("menulist");
    this.languages.className = "media-languages";
    document.l10n.setAttributes(this.languages, "media-language");
    const popup = document.createXULElement("menupopup");
    for (const { value, label, l10nId } of options) {
      const item = document.createXULElement("menuitem");
      item.setAttribute("value", value);
      if (l10nId) {
        document.l10n.setAttributes(item, l10nId);
      } else {
        item.setAttribute("label", label);
      }
      popup.append(item);
    }
    this.languages.append(popup);
    this.choices.after(this.languages);
  }

  /** Show how the element looks at the moment, if the page can say it. */
  async draw({ frame, key }) {
    if (this.#hasPicture || this.#isDrawing) {
      return;
    }
    this.#isDrawing = true;
    const canvas = await this.panel.draw(
      frame,
      { key: Number(key.split("-")[1]) },
      PICTURE
    );
    this.#isDrawing = false;
    if (canvas) {
      this.#hasPicture = true;
      this.sign.replaceWith(canvas);
    }
  }
}

class Panel {
  #cards = new Map(); // id of the item -> Card
  #images = new Map(); // id of the item -> element
  #lines = new Map(); // Download -> Line
  #page = null; // the window of the page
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

  /** A small button with a sign, or with a text if there is no sign. */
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

  /**
   * A small picture of something in a frame, as a canvas, or null. The process
   * of the page sends pixels, so nothing has to be decoded here.
   */
  async draw(frame, what, [width, height]) {
    const scale = Math.min(Math.ceil(this.window.devicePixelRatio), 3);
    const wanted = { width: width * scale, height: height * scale };
    let answer = null;
    try {
      const actor = frame.getActor("MediaPage");
      answer = await actor.draw({ ...what, ...wanted });
    } catch (error) {
      ignore(error); // The page is gone.
    }
    const size = wanted.width * wanted.height * 4;
    if (answer?.pixels?.length !== size) {
      return null;
    }
    const canvas = this.make("canvas", "", wanted);
    const pixels = new this.window.Uint8ClampedArray(answer.pixels);
    canvas
      .getContext("2d")
      .putImageData(
        new this.window.ImageData(pixels, wanted.width, wanted.height),
        0,
        0
      );
    return canvas;
  }

  /** A list that is closed until somebody wants to see it. */
  #makeFold(list) {
    const fold = this.make("details", "media-fold");
    fold.append(this.make("summary"), list);
    return fold;
  }

  #setCount(fold, id, count) {
    fold.hidden = !count;
    this.document.l10n.setAttributes(fold.firstChild, id, { count });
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
    this.cards = this.make("div", "media-cards");
    this.moreCards = this.make("div", "media-cards");
    this.more = this.#makeFold(this.moreCards);
    this.imageList = this.make("div", "media-image-list");
    this.images = this.#makeFold(this.imageList);
    this.images.addEventListener("toggle", () => this.refresh());
    for (const type of ["mousemove", "focusin"]) {
      // Nothing may move away from somebody who is about to click it.
      this.cards.addEventListener(type, () => (this.isFresh = false));
    }
    this.search = this.make("div", "media-search");
    this.others = this.make("section", "media-others");
    this.otherLines = this.make("div", "media-lines");
    this.others.append(
      this.#makeText("h2", "", "media-downloads"),
      this.otherLines
    );

    const body = this.document.createXULElement("vbox");
    body.className = "panel-subview-body";
    body.append(
      this.empty,
      this.cards,
      this.more,
      this.images,
      this.search,
      this.others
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

  // --- The page -------------------------------------------------------------

  get #tab() {
    return this.window.gBrowser.selectedBrowser;
  }

  show() {
    this.isShown = true;
    this.isFresh = true; // Nobody has pointed at the list yet.
    this.refresh();
    lazy.MediaDetector.lookCloser(this.#tab.browsingContext).then(
      () => this.refresh(),
      console.error
    );
  }

  hide() {
    this.isShown = false;
    this.window.clearTimeout(this.#timer);
  }

  refresh() {
    if (!this.isShown) {
      return;
    }
    const { browsingContext } = this.#tab;
    const page = browsingContext.currentWindowGlobal;
    if (page != this.#page) {
      this.#page = page;
      this.#cards.clear();
      this.#images.clear();
      this.cards.replaceChildren();
      this.moreCards.replaceChildren();
      this.imageList.replaceChildren();
      this.more.open = this.images.open = false;
      this.#showSearch();
    }
    const items = lazy.MediaDetector.itemsOf(browsingContext);
    const images = items.filter(({ kind }) => kind == "image");
    this.#showCards(items.filter(({ kind }) => kind != "image"));
    this.#showImages(images);
    this.showDownloads();
  }

  /** What people call it: its own title, or that of the page. */
  #titleOf(item) {
    const { currentURI, browsingContext } = this.#tab;
    const site = currentURI.schemeIs("file") ? "" : currentURI.displayHost;
    return (
      lazy.MediaDetector.titleOf(browsingContext, item) ||
      lazy.texts.formatValueSync(`media-name-${item.kind}`, {
        site: site.replace(/^www\./, ""),
      })
    );
  }

  #showCards(items) {
    items = items.slice(0, MAX_CARDS);
    this.empty.hidden = !!items.length;
    const { more } = divide(items);
    const owned = lazy.MediaDownloads.list(this.isPrivate)
      .map(download => owners.get(download))
      .filter(owner => owner?.page == this.#page)
      .map(({ item }) => item);
    // First what plays now, and what is large on the screen
    const weight = ({ element, protectedBy }) => {
      const area = element ? element.area + 1 : 0;
      return protectedBy ? -1 : area * (element?.isPlaying ? 1000 : 1);
    };
    const main = items
      .filter(item => !more.includes(item) || owned.includes(item.id))
      .sort((a, b) => weight(b) - weight(a));
    for (const [id, card] of this.#cards) {
      if (!items.some(item => item.id == id)) {
        card.element.remove();
        this.#cards.delete(id);
      }
    }
    this.#fill(this.cards, main);
    this.#fill(
      this.moreCards,
      more.filter(item => !main.includes(item))
    );
    this.#setCount(this.more, "media-more", this.moreCards.childElementCount);
  }

  #fill(list, items) {
    const elements = items.map(item => {
      let card = this.#cards.get(item.id);
      if (!card) {
        card = new Card(this, SIGNS[item.kind], this.#titleOf(item));
        this.#cards.set(item.id, card);
      }
      this.#updateCard(card, item);
      return card.element;
    });
    if (this.isFresh) {
      if (elements.some((element, i) => list.children[i] != element)) {
        list.replaceChildren(...elements);
      }
      return;
    }
    for (const element of elements) {
      // What starts to play comes out of the other list.
      if (
        !element.parentNode ||
        (element.parentNode != list && list == this.cards)
      ) {
        list.append(element);
      }
    }
  }

  #updateCard(card, item) {
    const { kind, duration, element, protectedBy, problem, isLive } = item;
    card.setTitle(this.#titleOf(item));
    card.length.textContent = duration ? formatDuration(duration) : "";
    card.length.hidden = !duration;
    if (protectedBy) {
      card.sign.src = `${SKIN}security.svg`;
      card.element.classList.add("protected");
      card.setDetails(["media-protected", { system: protectedBy }]);
      card.setChoices([]);
      return;
    }
    const canSave = !problem && !isLive;
    card.setDetails(
      element?.isPlaying && ["media-playing"],
      [`media-kind-${kind}`],
      kind == "archive" && item.ending.toUpperCase(),
      isLive && ["media-live"],
      problem && [`media-error-manifest-${problem}`]
    );
    card.setChoices(
      canSave ? item.choices.map(choice => this.#toButton(choice)) : [],
      id => this.#save(card, item.id, id)
    );
    if (canSave && item.languages.length) {
      card.setLanguages([
        { value: "", l10nId: "media-language-usual" },
        ...item.languages.map(({ id, language, name }) => ({
          value: id,
          label: language ? nameOfLanguage(language) : name,
        })),
      ]);
    }
    if (element?.isVideo) {
      card.draw(element);
    }
  }

  #toButton({ id, height, size, isEstimate, isSound }) {
    const name = height ? `${height}p` : null;
    return {
      id,
      name,
      l10nId: isSound && id == "sound" ? "media-choice-sound" : "media-save",
      size: size && `${isEstimate ? "≈ " : ""}${formatSize(size)}`,
      title:
        id == "sound"
          ? "media-save-sound"
          : height
            ? "media-save-quality"
            : "media-save-file",
    };
  }

  async #save(card, itemId, choiceId) {
    const tab = this.#tab.browsingContext;
    const items = lazy.MediaDetector.itemsOf(tab);
    const item = items.find(({ id }) => id == itemId);
    const choice = item?.choices.find(({ id }) => id == choiceId);
    if (!choice) {
      throw new MediaError("media-error-load"); // The page has changed.
    }
    const language = item.languages.find(
      ({ id }) => id == card?.languages?.value
    );
    const download = await lazy.MediaDownloads.save(
      this.window,
      lazy.MediaDetector.get(tab),
      item,
      choice,
      { name: this.#titleOf(item), language }
    );
    if (download) {
      const ending = download.target.path.split(".").at(-1).toUpperCase();
      const label = choice.height ? `${choice.height}p · ${ending}` : ending;
      owners.set(download, { page: this.#page, item: itemId, label });
    }
  }

  #showImages(items) {
    items = items.slice(0, MAX_IMAGES);
    this.#setCount(this.images, "media-images", items.length);
    if (!this.images.open) {
      return;
    }
    for (const item of items) {
      if (!this.#images.has(item.id)) {
        const element = this.#makeImage(item);
        this.#images.set(item.id, element);
        this.imageList.append(element);
      }
    }
  }

  #makeImage({ id, choices, streams: [{ name, url }] }) {
    const button = this.make("button", "media-image");
    const size = choices[0].size;
    this.document.l10n.setAttributes(button, "media-save-image", {
      name: [name, size && formatSize(size)].filter(Boolean).join(", "),
    });
    button.append(
      this.make("img", "media-sign", { src: SIGNS.image, alt: "" })
    );
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await this.#save(null, id, "file");
      } catch (error) {
        console.error(error);
      }
      button.disabled = false;
      this.showDownloads();
    });
    this.draw(this.#page, { url }, THUMBNAIL).then(
      canvas => canvas && button.replaceChildren(canvas)
    );
    return button;
  }

  // --- The video that yt-dlp finds, if it is installed -----------------------

  async #showSearch() {
    this.search.replaceChildren();
    const page = this.#page;
    const { currentURI: uri, browsingContext } = this.#tab;
    if (!uri.schemeIs("http") && !uri.schemeIs("https")) {
      return;
    }
    const { savesPages } = await lazy.MediaHost.check();
    if (!savesPages || page != this.#page) {
      return;
    }
    const found = pageVideos.get(page);
    const title =
      found?.title ||
      lazy.MediaDetector.titleOf(browsingContext, { streams: [] });
    const card = new Card(this, `${SKIN}search-glass.svg`, title || uri.spec);
    card.length.hidden = !found?.duration;
    card.length.textContent = formatDuration(found?.duration ?? 0);
    this.search.replaceChildren(card.element);
    if (!found) {
      card.setDetails(["media-search-details"]);
      card.setChoices(
        [{ id: "look", l10nId: "media-search", title: "media-search-title" }],
        async () => {
          if (lazy.MediaDetector.get(page.browsingContext)?.protectedBy) {
            throw new MediaError("media-error-protected");
          }
          card.element.classList.add("busy");
          try {
            pageVideos.set(page, await lazy.MediaDownloads.lookAt(uri.spec));
          } finally {
            card.element.classList.remove("busy");
          }
          if (page == this.#page) {
            this.#showSearch();
          }
        }
      );
      return;
    }
    card.setDetails(["media-kind-page"], found.is_live && ["media-live"]);
    const heights = Map.groupBy(
      found.formats.filter(
        ({ height, video_codec: codec }) => height && codec != "none"
      ),
      ({ height }) => height
    );
    const isPlain = ({ video_codec }) =>
      /^(?:avc|h264)/.test(video_codec ?? "");
    const choices = [...heights]
      .sort(([a], [b]) => b - a)
      .map(([height, formats]) => {
        const best = formats.toSorted(
          (a, b) => isPlain(b) - isPlain(a) || b.bitrate - a.bitrate
        )[0];
        return {
          id: best.id,
          name: `${height}p`,
          title: "media-save-quality",
        };
      });
    if (!choices.length) {
      choices.push({ id: "", l10nId: "media-save", title: "media-save-file" });
    }
    choices.push({
      id: "sound",
      l10nId: "media-choice-sound",
      title: "media-save-sound",
    });
    card.setChoices(found.is_live ? [] : choices, id =>
      lazy.MediaDownloads.savePage(
        this.window,
        { url: uri.spec, name: title, isPrivate: this.isPrivate },
        { format: id == "sound" ? "" : id, audioOnly: id == "sound" }
      )
    );
  }

  // --- Downloads ------------------------------------------------------------

  /** Those of this page are in the cards of what they save, others below. */
  showDownloads() {
    this.window.clearTimeout(this.#timer);
    const downloads = lazy.MediaDownloads.list(this.isPrivate);
    for (const [download, line] of this.#lines) {
      if (!downloads.includes(download)) {
        line.element.remove();
        this.#lines.delete(download);
      }
    }
    for (const download of downloads.toReversed()) {
      let line = this.#lines.get(download);
      if (!line) {
        line = new Line(this, download);
        this.#lines.set(download, line);
      }
      const owner = owners.get(download);
      const card = owner?.page == this.#page && this.#cards.get(owner.item);
      const place = card ? card.lines : this.otherLines;
      if (line.element.parentNode != place) {
        place.prepend(line.element);
      }
      line.update(card ? owner.label : null);
    }
    this.others.hidden = !this.otherLines.childElementCount;
    if (this.isShown && downloads.some(({ stopped }) => !stopped)) {
      this.#timer = this.window.setTimeout(
        () => this.showDownloads(),
        REFRESH_EVERY
      );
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
