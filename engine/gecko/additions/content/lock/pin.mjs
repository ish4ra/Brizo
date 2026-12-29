/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/** The dialog in the settings that sets, changes or removes the PIN. */

import "chrome://global/content/elements/moz-input-password.mjs";
import {
  clock,
  takeOnlyDigits,
} from "chrome://browser/content/additions/lock/common.mjs";

const { ProfileLock } = ChromeUtils.importESModule(
  "moz-src:///browser/components/additions/lock/ProfileLock.sys.mjs"
);
const { isEasy, isPin } = ChromeUtils.importESModule(
  "moz-src:///browser/components/additions/lock/PinCode.sys.mjs"
);

const TASKS = {
  set: {
    title: "pin-dialog-set-window",
    button: "pin-dialog-set",
    fields: ["new", "repeat"],
    run: pins => ProfileLock.set(pins.new).then(() => true),
  },
  change: {
    title: "pin-dialog-change-window",
    button: "pin-dialog-change",
    fields: ["current", "new", "repeat"],
    run: pins => ProfileLock.change(pins.current, pins.new),
  },
  remove: {
    title: "pin-dialog-remove-window",
    button: "pin-dialog-remove",
    fields: ["current"],
    run: pins => ProfileLock.remove(pins.current),
  },
};

const { title, button, fields, run } = TASKS[window.arguments[0]];
const dialog = document.getElementById("dialog");
const message = document.getElementById("message");
const inputs = {};
let isBusy = false;
let isWrong = false;
let hasFailed = false;
let timer = null;

function say(id, { isError = true, args } = {}) {
  message.classList.toggle("error", !!id && isError);
  if (id) {
    document.l10n.setAttributes(message, id, args);
  } else {
    message.removeAttribute("data-l10n-id");
    message.textContent = "";
  }
}

/** What people can do now, and what they should know. */
function update() {
  const { current, new: pin, repeat } = valuesOf();
  const isWaiting = fields.includes("current") && ProfileLock.secondsLeft > 0;
  for (const name of fields) {
    inputs[name].disabled = isBusy || isWaiting;
  }
  const isReady =
    !isBusy &&
    !isWaiting &&
    (current === undefined || isPin(current)) &&
    (pin === undefined || (isPin(pin) && pin == repeat));
  dialog.toggleAttribute("buttondisabledaccept", !isReady);

  if (isWaiting) {
    say("lock-wait", { args: { time: clock(ProfileLock.secondsLeft) } });
    timer ??= setInterval(update, 250);
    return;
  }
  if (timer) {
    clearInterval(timer);
    timer = null;
    inputs.current.focus();
  }
  if (hasFailed) {
    say("pin-dialog-failed");
  } else if (isWrong) {
    say("lock-wrong", { args: { tries: ProfileLock.triesLeft } });
  } else if (repeat && repeat.length >= pin.length && repeat != pin) {
    say("pin-dialog-different");
  } else if (isPin(pin) && isEasy(pin)) {
    say("pin-dialog-easy", { isError: false });
  } else {
    say(null);
  }
}

const valuesOf = () =>
  Object.fromEntries(fields.map(name => [name, inputs[name].value]));

async function start() {
  if (document.readyState != "complete") {
    // The buttons don't exist before.
    await new Promise(resolve =>
      window.addEventListener("load", resolve, { once: true })
    );
  }
  document.l10n.setAttributes(document.documentElement, title);
  document.l10n.setAttributes(dialog.getButton("accept"), button);
  document.getElementById("warning").hidden = !fields.includes("new");
  for (const name of ["current", "new", "repeat"]) {
    const element = document.getElementById(name);
    element.hidden = !fields.includes(name);
    if (element.hidden) {
      continue;
    }
    inputs[name] = element;
    await element.updateComplete;
    takeOnlyDigits(element.inputEl, digits => {
      element.value = digits;
      isWrong = hasFailed = false;
      update();
    });
  }
  update();
}

document.addEventListener("dialogaccept", async event => {
  event.preventDefault();
  if (dialog.hasAttribute("buttondisabledaccept")) {
    return;
  }
  isBusy = true;
  update();
  try {
    if (await run(valuesOf())) {
      window.close();
      return;
    }
    isWrong = true;
    inputs.current.value = "";
  } catch (e) {
    // The disk may be full. Nothing has changed then.
    console.error(e);
    hasFailed = true;
  }
  isBusy = false;
  update();
  const first = inputs[fields[0]];
  await first.updateComplete;
  first.focus();
});

// The settings measure the dialog when this is over.
document.mozSubdialogReady = start().then(() => inputs[fields[0]].focus());
