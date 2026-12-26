/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * The ways to the page about:chrome-extensions, which checks extensions for
 * Chrome: its address, a button in the address bar on the pages of the Chrome
 * Web Store, and packages that somebody opens in the add-ons manager. This is
 * the only part that starts with the browser.
 */

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  PageActions: "resource:///modules/PageActions.sys.mjs",
});

ChromeUtils.defineLazyGetter(
  lazy,
  "l10n",
  () => new Localization(["branding/brand.ftl", "browser/additions.ftl"], true)
);

const PAGE = "about:chrome-extensions";
const CONTENT = "chrome://browser/content/additions/crx/bridge.html";
const BUTTON = "chrome-extension-check";
const STORE_PAGE =
  /^https:\/\/(?:chromewebstore\.google\.com|chrome\.google\.com\/webstore)\/detail\/(?:[^/?#]+\/)?[a-p]{32}(?:[/?#]|$)/;

const { nsIAboutModule } = Ci;

const page = {
  QueryInterface: ChromeUtils.generateQI([nsIAboutModule]),

  newChannel(_uri, loadInfo) {
    return Services.io.newChannelFromURIWithLoadInfo(
      Services.io.newURI(CONTENT),
      loadInfo
    );
  },

  getURIFlags() {
    return nsIAboutModule.ALLOW_SCRIPT | nsIAboutModule.IS_SECURE_CHROME_UI;
  },

  getChromeURI() {
    return Services.io.newURI(CONTENT);
  },
};

export const ChromeExtensions = {
  _files: new Map(),

  /** Before the first window opens, because it may show the page again. */
  init() {
    Components.manager
      .QueryInterface(Ci.nsIComponentRegistrar)
      .registerFactory(
        Services.uuid.generateUUID(),
        PAGE,
        `@mozilla.org/network/protocol/about;1?what=${PAGE.split(":")[1]}`,
        {
          QueryInterface: ChromeUtils.generateQI(["nsIFactory"]),
          createInstance: interfaceID => page.QueryInterface(interfaceID),
        }
      );
  },

  /**
   * Open the page in a new tab.
   *
   * @param {Window} window - a window of the browser, or of a page in it
   * @param {object} question - {link} to the store, or {file}, a number
   */
  open(window, question) {
    window.browsingContext.topChromeWindow.openTrustedLinkIn(
      `${PAGE}?${new URLSearchParams(question)}`,
      "tab",
      { inBackground: false }
    );
  },

  /**
   * Take a package or a link to the store that somebody has chosen in the
   * add-ons manager.
   *
   * @returns {boolean} whether it was one
   */
  take(window, url) {
    if (STORE_PAGE.test(url)) {
      this.open(window, { link: url });
    } else if (/^file:.*\.crx$/i.test(url)) {
      const { file } = Services.io.newURI(url).QueryInterface(Ci.nsIFileURL);
      // The address has a number instead of the path. So the page never opens
      // a file that nobody has chosen.
      this._files.set(`${this._files.size + 1}`, file.path);
      this.open(window, { file: this._files.size });
    } else {
      return false;
    }
    return true;
  },

  /** The path of a file that take() has got, or undefined. */
  pathOf(number) {
    return this._files.get(number);
  },

  /** Show the button on the store's page of an extension, and only there. */
  onLocationChange(window, uri) {
    const isOnStorePage = uri.schemeIs("https") && STORE_PAGE.test(uri.spec);
    const button = lazy.PageActions.actionForID(BUTTON);
    if (button) {
      button.setDisabled(!isOnStorePage, window);
    } else if (isOnStorePage) {
      this._addButton().setDisabled(false, window);
    }
  },

  _addButton() {
    return lazy.PageActions.addAction(
      new lazy.PageActions.Action({
        id: BUTTON,
        title: lazy.l10n.formatValueSync("bridge-check"),
        iconURL: "chrome://browser/skin/import.svg",
        pinnedToUrlbar: true,
        disabled: true,
        onCommand: event => {
          const window = event.target.documentGlobal;
          this.open(window, { link: window.gBrowser.currentURI.spec });
        },
      })
    );
  },
};
