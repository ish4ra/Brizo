/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Runs only in the hidden browser of PlaybackJob.sys.mjs. There, a page plays
 * its video without sound, and this copies what the player of the page gives to
 * the browser: the pieces that everybody gets who watches the video.
 *
 * Players load a little more than they need at the moment. As soon as something
 * has arrived, the video jumps to its end, so the player goes on at once.
 */

import { chooseHeight } from "./Players.sys.mjs";

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  clearInterval: "resource://gre/modules/Timer.sys.mjs",
  setInterval: "resource://gre/modules/Timer.sys.mjs",
});

const LOOK_EVERY = 100; // milliseconds
const GAP = 0.35; // seconds between two pieces that belong together
const BEFORE_END = 0.5; // seconds
const SAME_DURATION = 2; // seconds
const MAX_WAITING = 64 * 1024 ** 2; // bytes
// Every player on every system knows this format.
const COMMON = 'video/mp4; codecs="avc1.640028, mp4a.40.2"';
const UNCOMMON = /webm|vp0?[89]|av01|opus/i;

export class MediaPlaybackChild extends JSWindowActorChild {
  #wanted = null; // {duration, height, from}: what PlaybackJob.sys.mjs says
  #elements = new Set(); // that can play something
  #element = null; // that plays the video
  #buffers = new WeakMap(); // SourceBuffer -> {media, index, isRestart}
  #count = 0; // of them
  #waiting = []; // pieces, until it is clear what they belong to
  #reached = 0; // seconds of the video, without a gap
  #timer = null;

  handleEvent({ type, target }) {
    if (type == "UAWidgetSetupOrChange") {
      this.#elements.add(target);
      return;
    }
    // DOMWindowCreated: before the first script of the page runs
    this.#install();
    this.#timer = lazy.setInterval(() => this.#drive(), LOOK_EVERY);
    this.sendQuery("MediaPlayback:Start").then(
      wanted => {
        this.#wanted = wanted;
        this.#reached = wanted.from;
      },
      () => {} // The hidden browser is gone already.
    );
  }

  didDestroy() {
    lazy.clearInterval(this.#timer);
    this.#wanted = null; // So nothing is sent any more.
  }

  observe(_subject, _topic, data) {
    const { status, keySystem } = JSON.parse(data);
    if (status == "cdm-created") {
      this.sendAsyncMessage("MediaPlayback:Protected", { keySystem });
    }
  }

  // --- What the player gives to the browser ----------------------------------

  /** Put `action(object, args, call)` in the place of a page's function. */
  #wrap(owner, name, action) {
    const original = owner[name];
    Cu.exportFunction(
      function (...args) {
        return action(this, args, () => Reflect.apply(original, this, args));
      },
      owner,
      { defineAs: name, allowCrossOriginArguments: true }
    );
  }

  #install() {
    const { MediaSource, SourceBuffer, HTMLMediaElement } = Cu.waiveXrays(
      this.contentWindow
    );
    if (!MediaSource) {
      return; // Somebody has turned media.mediasource.enabled off.
    }
    if (MediaSource.isTypeSupported(COMMON)) {
      const refuse = answer => (_, args, call) =>
        UNCOMMON.test(args[0]) ? answer : call();
      this.#wrap(MediaSource, "isTypeSupported", refuse(false));
      this.#wrap(HTMLMediaElement.prototype, "canPlayType", refuse(""));
    }
    this.#wrap(HTMLMediaElement.prototype, "play", (element, _, call) => {
      this.#elements.add(element); // Not all of them are a part of the page.
      return call();
    });
    this.#wrap(MediaSource.prototype, "addSourceBuffer", (media, _, call) => {
      const buffer = call();
      const index = this.#count++;
      const key = Cu.unwaiveXrays(buffer);
      this.#buffers.set(key, { media, index, isRestart: true });
      return buffer;
    });
    const { prototype } = SourceBuffer;
    this.#wrap(prototype, "appendBuffer", (buffer, [data], call) => {
      const offset = buffer.timestampOffset;
      const { buffer: whole = data, byteOffset = 0, byteLength } = data;
      const copy = new Uint8Array(byteLength);
      copy.set(new Uint8Array(whole, byteOffset, byteLength));
      call(); // It throws if the browser doesn't take the data.
      this.#keep(buffer, { offset, data: copy.buffer });
    });
    for (const name of ["abort", "changeType"]) {
      this.#wrap(prototype, name, (buffer, _, call) => {
        call();
        const known = this.#buffers.get(buffer);
        if (known) {
          known.isRestart = true; // What was incomplete is thrown away.
        }
      });
    }
  }

  #keep(buffer, { offset, data }) {
    const known = this.#buffers.get(buffer);
    if (known) {
      const { media, index, isRestart } = known;
      known.isRestart = false;
      this.#waiting.push({ media, piece: { index, offset, isRestart, data } });
      this.#sort();
    }
  }

  /** Send the pieces of the video. Forget those of others, like an ad. */
  #sort() {
    let size = 0;
    this.#waiting = this.#waiting.filter(({ media, piece }) => {
      const { duration } = media;
      if (!this.#wanted || Number.isNaN(duration)) {
        size += piece.data.byteLength;
        return size < MAX_WAITING;
      }
      if (this.#isWanted(duration)) {
        this.sendAsyncMessage("MediaPlayback:Piece", piece);
      }
      return false;
    });
  }

  #isWanted(duration) {
    const { duration: wanted } = this.#wanted;
    return !wanted || Math.abs(duration - wanted) <= SAME_DURATION;
  }

  // --- Going through the video -----------------------------------------------

  #drive() {
    if (!this.#wanted || !this.contentWindow) {
      return;
    }
    this.#sort();
    for (const element of this.#elements) {
      element.muted = true;
      const { mozMediaSourceObject, buffered, duration } = element;
      if (element.paused && !element.ended) {
        // Some players wait for a click before they load anything.
        this.document.notifyUserGestureActivation();
        element.play().catch(() => {});
      }
      if (!mozMediaSourceObject || !(duration > 0)) {
        continue;
      }
      if (this.#isWanted(duration)) {
        this.#advance(element);
      } else if (buffered.length) {
        element.currentTime = buffered.end(buffered.length - 1);
      }
    }
  }

  #advance(element) {
    if (this.#element != element) {
      this.#element = element;
      chooseHeight(this.contentWindow, this.#wanted.height);
    }
    const { buffered, currentTime, duration } = element;
    const { length } = buffered;
    let reached = this.#reached;
    for (let i = 0; i < length; i++) {
      if (buffered.start(i) <= reached + GAP) {
        reached = Math.max(reached, buffered.end(i));
      }
    }
    if (reached > this.#reached) {
      this.#reached = reached;
      this.sendAsyncMessage("MediaPlayback:Progress", { reached, duration });
    }
    const target = Math.max(0, reached - BEFORE_END);
    if (currentTime < target - GAP || currentTime > reached + GAP) {
      element.currentTime = target;
    }
  }
}
