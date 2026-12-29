/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * The rules for PINs: which ones there are, what is stored in place of a PIN,
 * and how long somebody waits after wrong ones. Nothing here needs the browser,
 * so the tests run these rules in Node.
 *
 * What is stored is the result of PBKDF2 with SHA-256: a million rounds over
 * the PIN and a random salt of this profile. A PIN has few digits. Who can copy
 * the file can try them all, however slow one try is. So this protects against
 * people who use the computer, not against people who read its files.
 */

export const MIN_DIGITS = 4;
export const MAX_DIGITS = 8;

const VERSION = 1;
const ROUNDS = 1000000;
// A file with fewer rounds wasn't written by this browser.
const MIN_ROUNDS = 100000;
const MAX_ROUNDS = 100000000;
const SALT_BYTES = 16;
const HASH_BYTES = 32;

// Four tries are free. Then somebody waits, longer after every wrong PIN.
const FREE_TRIES = 4;
const WAITS = [30, 60, 5 * 60, 15 * 60, 60 * 60];

const toBase64 = bytes => btoa(String.fromCharCode(...bytes));
const fromBase64 = text => Uint8Array.from(atob(text), c => c.charCodeAt(0));

const isCount = number => Number.isSafeInteger(number) && number >= 0;

export const isPin = text =>
  new RegExp(`^[0-9]{${MIN_DIGITS},${MAX_DIGITS}}$`).test(text);

/** Whether people try this PIN first: 0000, 1234, 8765, 2580 or 1212. */
export function isEasy(pin) {
  const digits = Array.from(pin, Number);
  const steps = digits
    .slice(1)
    .map((digit, i) => (digit - digits[i] + 10) % 10);
  return (
    steps.every(step => step == steps[0] && [0, 1, 9].includes(step)) ||
    pin == "2580" ||
    pin == "0852" ||
    /^(\d\d+)\1+$/.test(pin)
  );
}

/** How many seconds somebody waits after so many wrong PINs in a row. */
export function waitAfter(failures) {
  return failures > FREE_TRIES
    ? WAITS[Math.min(failures - FREE_TRIES, WAITS.length) - 1]
    : 0;
}

async function derive(pin, salt, rounds) {
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(pin),
    "PBKDF2",
    false,
    ["deriveBits"]
  );
  const bits = await crypto.subtle.deriveBits(
    { name: "PBKDF2", hash: "SHA-256", salt, iterations: rounds },
    key,
    HASH_BYTES * 8
  );
  return new Uint8Array(bits);
}

/** What is stored for a new PIN. */
export async function createRecord(pin) {
  if (!isPin(pin)) {
    throw new TypeError("Not a PIN");
  }
  const salt = crypto.getRandomValues(new Uint8Array(SALT_BYTES));
  return {
    version: VERSION,
    method: "PBKDF2-SHA-256",
    rounds: ROUNDS,
    salt: toBase64(salt),
    hash: toBase64(await derive(pin, salt, ROUNDS)),
    failures: 0,
  };
}

/** Whether this is the PIN. The time that it takes says nothing about it. */
export async function matches(record, pin) {
  if (!isPin(pin)) {
    return false;
  }
  const wanted = fromBase64(record.hash);
  const found = await derive(pin, fromBase64(record.salt), record.rounds);
  let difference = wanted.length ^ found.length;
  for (let i = 0; i < found.length; i++) {
    difference |= found[i] ^ wanted[i];
  }
  return !difference;
}

/**
 * Read what is stored. Returns null for a damaged file: then nobody can find
 * out the PIN, and the profile stays locked.
 */
export function parseRecord(text) {
  try {
    const { version, method, rounds, salt, hash, failures } = JSON.parse(text);
    const isKnown =
      version === VERSION &&
      method === "PBKDF2-SHA-256" &&
      isCount(rounds) &&
      rounds >= MIN_ROUNDS &&
      rounds <= MAX_ROUNDS &&
      isCount(failures) &&
      fromBase64(salt).length >= SALT_BYTES &&
      fromBase64(hash).length == HASH_BYTES;
    return isKnown ? { version, method, rounds, salt, hash, failures } : null;
  } catch (e) {
    return null;
  }
}
