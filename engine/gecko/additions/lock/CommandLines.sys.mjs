/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Holds back command lines while the browser is locked. They come from its
 * start and from other programs, for example with a link to open. They would
 * open windows and bring the last session back. After unlocking, the browser
 * gets them in the same order.
 */

const CATEGORY = "command-line-handler";
const ENTRY = "a-profile-lock";
const CONTRACT = "@mozilla.org/browser/profile-lock-clh;1";
// From another profile: the names or pictures of the profiles have changed.
const PROFILES_CHANGED = "profiles-updated";

const handlers = () =>
  Array.from(Services.catMan.enumerateCategory(CATEGORY), entry => {
    const { entry: name, value } = entry.QueryInterface(Ci.nsICategoryEntry);
    return [name, value];
  });

/** What nsCommandLine::Run() does. */
function run(line, all) {
  for (const [, contract] of all) {
    try {
      Cc[contract].getService(Ci.nsICommandLineHandler).handle(line);
    } catch (e) {
      if (e.result == Cr.NS_ERROR_ABORT) {
        return;
      }
      console.error(e);
    }
  }
}

export class CommandLines {
  QueryInterface = ChromeUtils.generateQI(["nsICommandLineHandler"]);
  helpInfo = "";

  #lines = [];
  #handlers;
  #onLine;
  #factory = {
    QueryInterface: ChromeUtils.generateQI(["nsIFactory"]),
    createInstance: iid => this.QueryInterface(iid),
  };

  /** `onLine(line)` is called for each command line that arrives. */
  constructor(onLine) {
    this.#onLine = onLine;
    this.#handlers = handlers();
    for (const [name] of this.#handlers) {
      Services.catMan.deleteCategoryEntry(CATEGORY, name, false);
    }
    this.#registrar.registerFactory(
      Services.uuid.generateUUID(),
      "Profile lock",
      CONTRACT,
      this.#factory
    );
    Services.catMan.addCategoryEntry(CATEGORY, ENTRY, CONTRACT, false, true);
  }

  get #registrar() {
    return Components.manager.QueryInterface(Ci.nsIComponentRegistrar);
  }

  handle(line) {
    if (line.length == 1 && line.findFlag(PROFILES_CHANGED, false) == 0) {
      run(line, this.#handlers);
      return;
    }
    // Somebody who starts the browser once more only wants to see it. After
    // unlocking, it is there.
    if (line.length || line.state == Ci.nsICommandLine.STATE_INITIAL_LAUNCH) {
      this.#lines.push(line);
    }
    this.#onLine(line);
  }

  /** The browser gets everything that has arrived, and what comes later. */
  release() {
    Services.catMan.deleteCategoryEntry(CATEGORY, ENTRY, false);
    this.#registrar.unregisterFactory(
      this.#registrar.contractIDToCID(CONTRACT),
      this.#factory
    );
    for (const [name, contract] of this.#handlers) {
      Services.catMan.addCategoryEntry(CATEGORY, name, contract, false, true);
    }
    for (const line of this.#lines.splice(0)) {
      run(line, handlers());
    }
  }
}
