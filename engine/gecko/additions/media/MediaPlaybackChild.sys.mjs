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
const CHOOSE_AGAIN = 3_000; // milliseconds after a choice without effect
const MAX_CHOICES = 3; // for one video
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
  #choices = { media: null, count: 0, time: 0 }; // of the quality
  #buffers = new WeakMap(); // SourceBuffer -> {media, index, isRestart}
  #count = 0; // of them
  #waiting = []; // pieces, until it is clear what they belong to
  #reached = 0; // seconds of the video, without a gap
  #number = 0; // of the turn: see PlaybackJob.sys.mjs
  #next = null; // {number, from, to}: a part that it wants once more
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

  /** MediaPlayback:Again */
  receiveMessage({ data }) {
    this.#next = data;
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
      // Before the player asks for its first piece, but not in the middle of
      // what it is doing now
      Promise.resolve().then(() => this.#choose(Cu.unwaiveXrays(media)));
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

  /**
   * Players begin with a low quality, unless somebody chooses another one. Some
   * only listen when their video is there, and not while they show an ad.
   */
  #choose(media) {
    if (this.#choices.media != media) {
      this.#choices = { media, count: 0, time: 0 };
    }
    const { count, time } = this.#choices;
    const now = ChromeUtils.now();
    if (!this.#wanted || count >= MAX_CHOICES || now < time) {
      return;
    }
    for (const video of this.document.querySelectorAll("video")) {
      if (chooseHeight(video, this.#wanted.height)) {
        this.#choices = { media, count: count + 1, time: now + CHOOSE_AGAIN };
      }
    }
  }

  /**
   * Take the next part out of the buffers, so that the player loads it again.
   * Returns whether that is done.
   */
  #forget({ duration, sourceBuffers }) {
    const { number, from, to, isRemoved } = this.#next;
    const buffers = Array.from(sourceBuffers);
    if (buffers.some(({ updating }) => updating)) {
      return false;
    }
    if (!isRemoved) {
      buffers.forEach(buffer => buffer.remove(Math.min(from, duration), to));
      this.#next.isRemoved = true;
      return false;
    }
    this.#number = number;
    this.#reached = from;
    this.#next = null;
    return true;
  }

  #drive() {
    if (!this.#wanted || !this.contentWindow) {
      return;
    }
    this.#sort();
    for (const element of this.#elements) {
      element.muted = true;
      const { mozMediaSourceObject: media, buffered, duration } = element;
      if (element.paused && !element.ended) {
        // Some players wait for a click before they load anything.
        this.document.notifyUserGestureActivation();
        element.play().catch(() => {});
      }
      if (duration > 0 && this.#isWanted(duration)) {
        if (media) {
          this.#advance(element);
        }
        continue;
      }
      // Something else comes first, like an ad.
      const { length } = buffered;
      const there = length ? buffered.end(length - 1) : 0;
      const end = media ? there : duration;
      if (end < Infinity && element.currentTime < end - GAP) {
        element.currentTime = end;
      }
    }
  }

  #advance(element) {
    const { mozMediaSourceObject: media } = element;
    this.#choose(media);
    if (this.#next && !this.#forget(media)) {
      return;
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
      const progress = { number: this.#number, reached, duration };
      this.sendAsyncMessage("MediaPlayback:Progress", progress);
    }
    const target = Math.max(0, reached - BEFORE_END);
    if (currentTime < target - GAP || currentTime > reached + GAP) {
      element.currentTime = target;
    }
  }
}
