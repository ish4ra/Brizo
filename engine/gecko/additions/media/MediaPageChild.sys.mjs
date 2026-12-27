/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Runs in the process of a page, as soon as the page has a video. It tells the
 * Media Grabber what the page plays, and draws small pictures of that. The page
 * doesn't notice it.
 */

import { findManifests } from "./PageData.sys.mjs";
import { heightsOf } from "./Players.sys.mjs";

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  clearTimeout: "resource://gre/modules/Timer.sys.mjs",
  setTimeout: "resource://gre/modules/Timer.sys.mjs",
});

const CHANGES = ["loadedmetadata", "durationchange", "playing", "pause"];
const REPORT_AFTER = 200; // milliseconds
const MAX_ELEMENTS = 50;
const MAX_MANIFESTS = 200;
const MAX_HEADINGS = 10;
const MAX_TEXT = 1000; // characters
const DARK = 12; // of 255: a picture that shows nothing

let lastKey = 0;

export class MediaPageChild extends JSWindowActorChild {
  #elements = new Map(); // key -> weak reference to a video or sound
  #known = new WeakSet();
  #timer = null;
  #isOver = false;

  handleEvent({ type, target }) {
    if (this.#isOver) {
      return; // A video still stops after its page has gone.
    }
    if (type == "UAWidgetSetupOrChange") {
      this.#watch(target);
    }
    this.#timer ??= lazy.setTimeout(() => this.#report(), REPORT_AFTER);
  }

  didDestroy() {
    this.#isOver = true;
    lazy.clearTimeout(this.#timer);
  }

  receiveMessage({ name, data }) {
    switch (name) {
      case "MediaPage:Look":
        for (const element of this.document.querySelectorAll("audio, video")) {
          this.#watch(element);
        }
        this.#report();
        return null;
      case "MediaPage:Draw":
        return this.#draw(data);
      case "MediaPage:Describe":
        return this.#describePage();
      case "MediaPage:FindManifests":
        return Array.from(this.document.scripts)
          .filter(script => !script.src)
          .flatMap(script => findManifests(script.textContent))
          .slice(0, MAX_MANIFESTS);
    }
    return null;
  }

  #watch(element) {
    const { HTMLMediaElement } = this.contentWindow;
    if (!HTMLMediaElement.isInstance(element) || this.#known.has(element)) {
      return;
    }
    this.#known.add(element);
    this.#elements.set(++lastKey, Cu.getWeakReference(element));
    for (const type of CHANGES) {
      element.addEventListener(type, this, { mozSystemGroup: true });
    }
  }

  #report() {
    lazy.clearTimeout(this.#timer); // The panel doesn't wait for it.
    this.#timer = null;
    if (!this.contentWindow) {
      return;
    }
    const elements = [];
    for (const [key, reference] of this.#elements) {
      const element = reference.get();
      if (!element) {
        this.#elements.delete(key);
      } else if (element.isConnected && element.readyState) {
        elements.push({ key, ...this.#describe(element) });
      }
    }
    elements.sort((a, b) => b.area - a.area);
    this.sendAsyncMessage(
      "MediaPage:Elements",
      elements.slice(0, MAX_ELEMENTS)
    );
  }

  /** What the page says about itself. See titleOfPage() in Titles.sys.mjs. */
  #describePage() {
    const { document } = this;
    const clean = text =>
      (text ?? "").slice(0, MAX_TEXT).replace(/\s+/g, " ").trim();
    const find = name =>
      clean(document.querySelector(`meta[property="og:${name}"]`)?.content);
    return {
      headings: Array.from(document.querySelectorAll("h1"))
        .slice(0, MAX_HEADINGS)
        .map(({ textContent }) => clean(textContent)),
      about: {
        address:
          find("url") ||
          clean(document.querySelector("link[rel=canonical]")?.href),
        title: find("title"),
        text: find("description"),
      },
    };
  }

  #describe(element) {
    const { innerWidth, innerHeight, windowUtils } = this.contentWindow;
    const { left, top, right, bottom } =
      windowUtils.getBoundsWithoutFlushing(element);
    const width = Math.min(right, innerWidth) - Math.max(left, 0);
    const height = Math.min(bottom, innerHeight) - Math.max(top, 0);
    return {
      src: element.currentSrc,
      isVideo: element.videoWidth > 0,
      hasSound: element.mozHasAudio ?? true, // Only a <video> knows it.
      isInPieces: !!element.mozMediaSourceObject,
      isProtected: !!element.mediaKeys,
      isPlaying: !element.paused && !element.ended,
      duration: element.duration,
      width: element.videoWidth,
      height: element.videoHeight,
      heights: heightsOf(this.contentWindow),
      area: Math.max(width, 0) * Math.max(height, 0), // what people see
    };
  }

  /**
   * A small picture of an element that plays, or of the image with this
   * address: its pixels, so that the main process never has to decode a file of
   * the page.
   */
  #draw({ key, url, width, height }) {
    const source = key
      ? this.#elements.get(key)?.get()
      : Array.from(this.document.images).find(
          ({ currentSrc }) => currentSrc == url
        );
    const sourceWidth = source?.videoWidth || source?.naturalWidth;
    const sourceHeight = source?.videoHeight || source?.naturalHeight;
    if (!sourceWidth || !sourceHeight) {
      return null;
    }
    const canvas = new this.contentWindow.OffscreenCanvas(width, height);
    const context = canvas.getContext("2d");
    const scale = Math.max(width / sourceWidth, height / sourceHeight);
    const [drawnWidth, drawnHeight] = [
      sourceWidth * scale,
      sourceHeight * scale,
    ];
    context.drawImage(
      source,
      (width - drawnWidth) / 2,
      (height - drawnHeight) / 2,
      drawnWidth,
      drawnHeight
    );
    const pixels = new Uint8Array(
      context.getImageData(0, 0, width, height).data
    );
    const isDark = pixels.every((value, i) => i % 4 == 3 || value < DARK);
    return isDark ? null : { width, height, pixels };
  }
}
