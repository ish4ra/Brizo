/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

import {
  createRecord,
  isPin,
  matches,
  parseRecord,
  waitAfter,
} from "./PinCode.sys.mjs";

/**
 * Checks PINs, counts the wrong ones and makes people wait after them. It gets
 * its clock and its file from outside, so the tests run it in Node.
 */
export class PinGuard {
  #record = null;
  #isDamaged = false;
  #save;
  #now;
  #opensAt = 0;
  #last = Promise.resolve();

  /**
   * @param {object} options
   * @param {?string} options.text
   *   What is in the file, or null if there is none: then there is no PIN.
   * @param {Function} options.save
   *   Writes a record to the file. With null, it deletes the file.
   * @param {Function} options.now
   *   Milliseconds on a clock that nobody can set.
   */
  constructor({ text, save, now }) {
    this.#save = save;
    this.#now = now;
    if (text !== null) {
      this.#record = parseRecord(text);
      this.#isDamaged = !this.#record;
      // Starting the browser again is no way to wait less.
      this.#wait();
    }
  }

  /** Whether the profile has a PIN. */
  get isSet() {
    return !!this.#record || this.#isDamaged;
  }

  /** Nobody can check a PIN any more, so nothing opens. */
  get isDamaged() {
    return this.#isDamaged;
  }

  /** How long nobody can try a PIN. */
  get secondsLeft() {
    return Math.max(0, Math.ceil((this.#opensAt - this.#now()) / 1000));
  }

  /** How many wrong PINs there are left before somebody has to wait. */
  get triesLeft() {
    let tries = 0;
    while (this.#record && !waitAfter(this.#record.failures + tries)) {
      tries++;
    }
    return tries;
  }

  /** Whether this is the PIN. A wrong one counts, and so does a wait. */
  check(pin) {
    return this.#inOrder(() => this.#check(pin));
  }

  /** The first PIN of the profile. */
  set(pin) {
    return this.#inOrder(async () => {
      if (this.isSet) {
        throw new Error("The profile has a PIN already");
      }
      await this.#replace(await createRecord(pin));
    });
  }

  /** Returns false if the current PIN is wrong. */
  change(pin, newPin) {
    return this.#inOrder(async () => {
      if (!isPin(newPin) || !(await this.#check(pin))) {
        return false;
      }
      await this.#replace(await createRecord(newPin));
      return true;
    });
  }

  /** Returns false if the current PIN is wrong. */
  remove(pin) {
    return this.#inOrder(async () => {
      if (!(await this.#check(pin))) {
        return false;
      }
      await this.#replace(null);
      return true;
    });
  }

  /** One after the other, so that nobody can try many PINs at once. */
  #inOrder(action) {
    const result = this.#last.then(action);
    this.#last = result.catch(() => {});
    return result;
  }

  async #check(pin) {
    const record = this.#record;
    if (!record || !isPin(pin) || this.secondsLeft) {
      return false;
    }
    // This counts as a wrong PIN until it turns out to be right. So nobody gets
    // another try by ending the browser at the right moment.
    record.failures++;
    await this.#trySaving();
    const isRight = await matches(record, pin);
    if (isRight) {
      record.failures = 0;
      await this.#trySaving();
    } else {
      this.#wait();
    }
    return isRight;
  }

  #wait() {
    const seconds = waitAfter(this.#record?.failures ?? 0);
    this.#opensAt = seconds ? this.#now() + seconds * 1000 : 0;
  }

  /** The disk can be full. That must not keep the owner of the PIN out. */
  async #trySaving() {
    try {
      await this.#save(this.#record);
    } catch (e) {
      console.error("The number of wrong PINs can't be saved:", e);
    }
  }

  /** A new PIN counts only after it was saved. */
  async #replace(record) {
    await this.#save(record);
    this.#record = record;
    this.#opensAt = 0;
  }
}
