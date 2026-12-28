/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/** The lock window: it asks for the PIN of the profile. */

import {
  HELP,
  clock,
  takeOnlyDigits,
} from "chrome://browser/content/additions/lock/common.mjs";

const { AppConstants } = ChromeUtils.importESModule(
  "resource://gre/modules/AppConstants.sys.mjs"
);
const { ProfileLock } = ChromeUtils.importESModule(
  "moz-src:///browser/components/additions/lock/ProfileLock.sys.mjs"
);
const { MIN_DIGITS } = ChromeUtils.importESModule(
  "moz-src:///browser/components/additions/lock/PinCode.sys.mjs"
);
const { SelectableProfileService } = ChromeUtils.importESModule(
  "resource:///modules/profiles/SelectableProfileService.sys.mjs"
);

const [
  form,
  name,
  pin,
  unlock,
  message,
  help,
  address,
  forgot,
  profiles,
  quit,
] = [
  "form",
  "name",
  "pin",
  "unlock",
  "message",
  "help",
  "address",
  "forgot",
  "profiles",
  "quit",
].map(id => document.getElementById(id));

let isBusy = false;
let timer = null;

// The window gets its place and size from the attributes when it has loaded.
// On Linux, it needs the point as well.
const { attributes = [], point } = ProfileLock.place ?? {};
for (const [attribute, value] of attributes) {
  if (value) {
    document.documentElement.setAttribute(attribute, value);
  }
}
if (point) {
  window.moveTo(...point);
}

function say(id, args) {
  if (id) {
    document.l10n.setAttributes(message, id, args);
  } else {
    message.removeAttribute("data-l10n-id");
    message.textContent = "";
  }
}

/** What the person can do now. */
function update() {
  const { isDamaged, secondsLeft } = ProfileLock;
  const isWaiting = secondsLeft > 0;
  form.classList.toggle("waiting", isWaiting || isDamaged);
  pin.disabled = isBusy || isWaiting || isDamaged;
  unlock.disabled = pin.disabled || pin.value.length < MIN_DIGITS;
  if (isDamaged) {
    say("lock-damaged");
  } else if (isWaiting) {
    say("lock-wait", { time: clock(secondsLeft) });
    timer ??= setInterval(update, 250);
  } else if (timer) {
    clearInterval(timer);
    timer = null;
    say(null);
    pin.focus();
  }
}

takeOnlyDigits(pin, digits => {
  if (digits) {
    form.classList.remove("wrong");
    say(null);
  }
  update();
});

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (isBusy || unlock.disabled) {
    return;
  }
  isBusy = true;
  form.classList.remove("wrong");
  form.classList.add("busy");
  update();
  const isRight = await ProfileLock.unlock(pin.value).catch(error => {
    console.error(error);
    return false;
  });
  pin.value = "";
  if (isRight) {
    return; // The browser comes back, and this window goes.
  }
  isBusy = false;
  form.classList.remove("busy");
  form.classList.add("wrong");
  say("lock-wrong", { tries: ProfileLock.triesLeft });
  update();
  pin.focus();
});

// Links can't open here, so people have to type this somewhere else.
address.textContent = HELP.replace("https://", "");
forgot.addEventListener("click", () => {
  help.hidden = !help.hidden;
  forgot.ariaExpanded = String(!help.hidden);
});

profiles.addEventListener("click", () => ProfileLock.showProfiles());

window.addEventListener("close", event => {
  if (ProfileLock.isLocked) {
    event.preventDefault();
    ProfileLock.quit();
  }
});

// The same shortcut as in the browser, whose windows get no keys now
if (AppConstants.platform == "win") {
  quit.setAttribute("modifiers", "accel,shift");
}
quit.addEventListener("command", () => ProfileLock.quit());

// Files and links that somebody drops here would open in this window.
for (const type of ["dragover", "drop"]) {
  window.addEventListener(type, event => event.preventDefault());
}

// Digits go into the field, wherever somebody has clicked before.
window.addEventListener("focus", () => pin.focus());
window.addEventListener("mousedown", event => {
  if (!event.target.closest("input, button, #help")) {
    event.preventDefault();
    pin.focus();
  }
});
window.addEventListener("keydown", event => {
  if (/^\d$/.test(event.key)) {
    pin.focus();
  }
});

pin.focus();
update();

ProfileLock.getName().then(text => {
  if (text) {
    name.removeAttribute("data-l10n-id");
    name.textContent = text;
  }
  profiles.hidden = !SelectableProfileService.isEnabled;
});
