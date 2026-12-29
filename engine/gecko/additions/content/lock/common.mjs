/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/** What the lock window and the settings of the PIN have in common. */

const { MAX_DIGITS } = ChromeUtils.importESModule(
  "moz-src:///browser/components/additions/lock/PinCode.sys.mjs"
);

/** What people can do when they have forgotten their PIN. */
export const HELP = "@REPOSITORY_URL@/blob/main/docs/PIN_LOCK.md";

/** Seconds as people read them: "0:29" or "59:05". */
export function clock(seconds) {
  const rest = String(seconds % 60).padStart(2, "0");
  return `${Math.floor(seconds / 60)}:${rest}`;
}

/**
 * Makes a text field that takes only the digits of a PIN. `onInput(digits)` is
 * called whenever the text has changed.
 */
export function takeOnlyDigits(input, onInput) {
  input.maxLength = MAX_DIGITS;
  input.inputMode = "numeric";
  input.autocomplete = "off";
  input.addEventListener("input", () => {
    // Some keyboards write other forms of the same digits.
    const digits = input.value.normalize("NFKC").replace(/[^0-9]/g, "");
    if (digits != input.value) {
      input.value = digits;
    }
    onInput(digits);
  });
}
