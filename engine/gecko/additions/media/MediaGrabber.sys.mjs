/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * The button of the Media Grabber in the toolbar, with the number of media that
 * the page in the current tab offers. This is the only part that starts with the
 * browser. The detector follows after the first window has been painted, and
 * the rest when somebody opens the panel.
 */

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  CustomizableUI:
    "moz-src:///browser/components/customizableui/CustomizableUI.sys.mjs",
  divide: "moz-src:///browser/components/additions/media/Items.sys.mjs",
  isCounted: "moz-src:///browser/components/additions/media/Items.sys.mjs",
  MediaDetector:
    "moz-src:///browser/components/additions/media/MediaDetector.sys.mjs",
  MediaPanel:
    "moz-src:///browser/components/additions/media/MediaPanel.sys.mjs",
  clearTimeout: "resource://gre/modules/Timer.sys.mjs",
  setTimeout: "resource://gre/modules/Timer.sys.mjs",
});

const FOLDER = "chrome://browser/content/additions/";
const MODULES = "moz-src:///browser/components/additions/media/";
const ENABLED = "browser.mediagrabber.enabled";
const PLACED = "browser.mediagrabber.placed"; // The button has had its place.
const BUTTON = "media-grabber-button";
const VIEW = "media-grabber-panel";
// The parts that run in the processes of the pages: see their files.
const ACTORS = {
  MediaKeys: { observers: ["mediakeys-request"] },
  MediaPage: { events: { UAWidgetSetupOrChange: {}, UAWidgetTeardown: {} } },
  MediaPlayback: {
    events: { DOMWindowCreated: {}, UAWidgetSetupOrChange: {} },
    observers: ["mediakeys-request"],
  },
};
// Only the browser of PlaybackJob.sys.mjs needs the last one.
const groupOf = name =>
  name == "MediaPlayback" ? "media-playback" : "browsers";
const REFRESH_AFTER = 300; // milliseconds
const MAX_BADGE = 99;

const isEnabled = () => Services.prefs.getBoolPref(ENABLED, true);

export const MediaGrabber = {
  _isRunning: false,
  _changed: new Set(), // tabs that offer something new
  _timer: null,

  /** Before the first window exists, so that the button is there at once. */
  init() {
    Services.prefs.getDefaultBranch("").setBoolPref(ENABLED, true);
    Services.prefs.addObserver(ENABLED, () => this._onPreference());
    if (isEnabled()) {
      this._addButton();
      this._placeOnce();
    }
  },

  /** After the first window has been painted. */
  start() {
    if (!isEnabled() || this._isRunning) {
      return;
    }
    this._isRunning = true;
    lazy.MediaDetector.start(tab => this._onChange(tab));
    for (const [name, child] of Object.entries(ACTORS)) {
      ChromeUtils.registerWindowActor(name, {
        parent: { esModuleURI: `${MODULES}${name}Parent.sys.mjs` },
        child: { esModuleURI: `${MODULES}${name}Child.sys.mjs`, ...child },
        messageManagerGroups: [groupOf(name)],
        allFrames: true,
        safeForUntrustedWebProcess: true,
      });
    }
  },

  _stop() {
    if (this._isRunning) {
      this._isRunning = false;
      lazy.MediaDetector.stop();
      for (const name of Object.keys(ACTORS)) {
        ChromeUtils.unregisterWindowActor(name);
      }
    }
  },

  _onPreference() {
    if (isEnabled()) {
      this._addButton();
      this._place();
      this.start();
    } else {
      this._stop();
      lazy.CustomizableUI.destroyWidget(BUTTON);
    }
  },

  _addButton() {
    lazy.CustomizableUI.createWidget({
      id: BUTTON,
      l10nId: BUTTON,
      type: "view",
      viewId: VIEW,
      tabSpecific: true,
      onBeforeCreated: document => this._addView(document),
      onCreated: button => {
        button.setAttribute("badged", "true");
        button.setAttribute("image", `${FOLDER}icons/media.svg`);
        this._updateButton(button);
      },
      onViewShowing: ({ target }) => lazy.MediaPanel.show(target),
      onViewHiding: ({ target }) => lazy.MediaPanel.hide(target),
    });
  },

  /**
   * The button belongs to the toolbar of a new profile (see the defaults in
   * CustomizableUI.sys.mjs). A profile of an earlier version has a toolbar
   * without it, and gets it once: the user may move or remove it. The browser
   * knows the places in that toolbar as soon as the first window has one.
   */
  _placeOnce() {
    if (Services.prefs.getBoolPref(PLACED, false)) {
      return;
    }
    const { CustomizableUI } = lazy;
    const listener = {
      onAreaNodeRegistered: area => {
        if (area == CustomizableUI.AREA_NAVBAR) {
          CustomizableUI.removeListener(listener);
          this._place();
        }
      },
    };
    CustomizableUI.addListener(listener);
  },

  /** Next to the downloads, or else to the extensions. */
  _place() {
    const { CustomizableUI } = lazy;
    if (!CustomizableUI.getPlacementOfWidget(BUTTON)) {
      const area = CustomizableUI.AREA_NAVBAR;
      const next = ["downloads-button", "unified-extensions-button"]
        .map(id => CustomizableUI.getPlacementOfWidget(id))
        .find(place => place?.area == area);
      CustomizableUI.addWidgetToArea(BUTTON, area, next?.position);
    }
    Services.prefs.setBoolPref(PLACED, true);
  },

  /** An empty panel. MediaPanel.sys.mjs fills it. */
  _addView(document) {
    if (document.getElementById(VIEW)) {
      return;
    }
    document.documentGlobal.MozXULElement.insertFTLIfNeeded(
      "browser/additions.ftl"
    );
    const style = document.createElement("link");
    style.rel = "stylesheet";
    style.href = `${FOLDER}media-panel.css`;
    document.head.append(style);
    const view = document.createXULElement("panelview");
    view.id = VIEW;
    view.className = "PanelUI-subView";
    view.setAttribute("role", "document");
    document.getElementById("appMenu-viewCache").content.append(view);
  },

  _onChange(tab) {
    this._changed.add(tab);
    this._timer ??= lazy.setTimeout(() => {
      this._timer = null;
      const tabs = [...this._changed];
      this._changed.clear();
      for (const window of lazy.CustomizableUI.windows) {
        if (tabs.includes(window.gBrowser?.selectedBrowser.browsingContext)) {
          this._updateButton(this._buttonIn(window));
          const view = window.document.getElementById(VIEW);
          if (view) {
            lazy.MediaPanel.refresh(view); // Somebody has opened it before.
          }
        }
      }
    }, REFRESH_AFTER);
  },

  /** For the category browser-window-location-change: another page or tab. */
  onLocationChange(window) {
    if (this._isRunning) {
      const { selectedBrowser } = window.gBrowser;
      lazy.MediaDetector.onPageChange(selectedBrowser.browsingContext);
      this._updateButton(this._buttonIn(window));
    }
  },

  _buttonIn: window =>
    lazy.CustomizableUI.getWidget(BUTTON).forWindow(window).node,

  _updateButton(button) {
    const { document, gBrowser } = button.documentGlobal;
    const tab = gBrowser?.selectedBrowser.browsingContext;
    const items = this._isRunning ? lazy.MediaDetector.itemsOf(tab) : [];
    const count =
      items.length && lazy.divide(items).main.filter(lazy.isCounted).length;
    if (count) {
      button.setAttribute("badge", count > MAX_BADGE ? `${MAX_BADGE}+` : count);
    } else {
      button.removeAttribute("badge");
    }
    document.l10n.setAttributes(button, BUTTON, { count });
  },
};
