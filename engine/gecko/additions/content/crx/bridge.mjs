/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * The page about:chrome-extensions. It looks for the Firefox edition of an
 * extension for Chrome, says what the original would do in this browser, and
 * converts it. It never installs a converted extension, because only add-ons
 * with a signature from Mozilla may be installed.
 */

import { html, nothing } from "chrome://global/content/vendor/lit.all.mjs";
import { MozLitElement } from "chrome://global/content/lit-utils.mjs";
import "chrome://global/content/elements/moz-box-button.mjs";
import "chrome://global/content/elements/moz-box-group.mjs";
import "chrome://global/content/elements/moz-box-item.mjs";
import "chrome://global/content/elements/moz-button.mjs";
import "chrome://global/content/elements/moz-card.mjs";
import "chrome://global/content/elements/moz-input-text.mjs";
import "chrome://global/content/elements/moz-message-bar.mjs";
import "chrome://global/content/elements/moz-page-header.mjs";

const lazy = {};

ChromeUtils.defineESModuleGetters(lazy, {
  AddonManager: "resource://gre/modules/AddonManager.sys.mjs",
  AddonRepository: "resource://gre/modules/addons/AddonRepository.sys.mjs",
  BasePromiseWorker: "resource://gre/modules/PromiseWorker.sys.mjs",
  ChromeExtensions:
    "moz-src:///browser/components/additions/ChromeExtensions.sys.mjs",
  ChromeMigrationUtils:
    "moz-src:///browser/components/migration/ChromeMigrationUtils.sys.mjs",
  FileUtils: "resource://gre/modules/FileUtils.sys.mjs",
  getMozRemoteImageURL: "moz-src:///toolkit/modules/FaviconUtils.sys.mjs",
});

const WORKER = "chrome://browser/content/additions/crx/worker.mjs";
const DEVELOPER_HUB = "https://addons.mozilla.org/developers/";
const TEMPORARY_ADDONS = "about:debugging#/runtime/this-firefox";
const EXTENSION_ID = /(?<![a-z0-9])[a-p]{32}(?![a-z0-9])/;
/** The names that Firefox's import of other browsers' data knows. */
const BROWSERS = [
  "Chrome",
  "Chrome Beta",
  "Chrome Dev",
  "Canary",
  "Chromium",
  "Edge",
  "Edge Beta",
  "Brave",
  "Vivaldi",
  "Opera",
  "Opera GX",
  "360 SE",
];
const SUPPORT = ["unsupported", "shimmable", "caveat"];

/** The rules are written in plain ASCII, and the browser's other texts aren't. */
const typographic = text => text.replaceAll("'", "\u2019");

const icon = name => `chrome://global/skin/icons/${name}.svg`;
const VERDICTS = { works: "success", partly: "warning", fails: "error" };
const SUPPORT_ICONS = {
  unsupported: icon("close-fill"),
  shimmable: icon("warning"),
  caveat: icon("info-filled"),
};

/** Something that the page is waiting for */
const PENDING = Symbol("pending");

class ExtensionBridge extends MozLitElement {
  static properties = {
    // Each is undefined, PENDING, or the result.
    installed: { state: true }, // the extensions of other browsers
    edition: { state: true }, // the add-on, null, or {error: true}
    isAdded: { state: true }, // whether that add-on is installed
    report: { state: true }, // of the worker, or {error}
    saved: { state: true }, // the path of the converted package, or {error: true}
    isCopied: { state: true },
    hasNoId: { state: true }, // The text in the field is no link and no ID.
  };

  static queries = { link: "#link" };

  #worker = null;
  #question = null; // {id, name, path, browser}: what the results are about

  createRenderRoot() {
    return this;
  }

  connectedCallback() {
    super.connectedCallback();
    lazy.AddonManager.addAddonListener(this);
    window.addEventListener("pagehide", () => {
      lazy.AddonManager.removeAddonListener(this);
      this.#worker?.terminate();
    });
    window.addEventListener("dragover", event => event.preventDefault());
    window.addEventListener("drop", event => this.#onDrop(event));
  }

  async firstUpdated() {
    const question = new URLSearchParams(document.location.search);
    const path = lazy.ChromeExtensions.pathOf(question.get("file"));
    if (path) {
      this.#look({ path });
    } else if (question.has("link")) {
      this.link.value = question.get("link");
      this.#onSearch();
    }
  }

  // What the user asks for

  #onSearch() {
    const text = this.link.value.trim();
    const [id] = text.match(EXTENSION_ID) ?? [];
    if (id) {
      // ".../detail/name-of-the-extension/<id>"
      const [, name = ""] = text.match(/\/detail\/([^/?#]+)\//) ?? [];
      this.#look({ id, name: name.replaceAll("-", " ") });
    } else {
      this.#forget();
      this.hasNoId = true;
    }
  }

  #onKeyDown(event) {
    if (event.key == "Enter") {
      this.#onSearch();
    }
  }

  async #onOpenFile() {
    const path = await this.#pickFile("Open", "bridge-open-title", "crx");
    if (path) {
      this.#look({ path });
    }
  }

  #onDrop(event) {
    event.preventDefault();
    const file = event.dataTransfer.mozGetDataAt("application/x-moz-file", 0);
    const text = event.dataTransfer.getData("text/plain");
    if (file) {
      this.#look({ path: file.path });
    } else if (text) {
      this.link.value = text;
      this.#onSearch();
    }
  }

  async #onShowInstalled() {
    this.#forget();
    this.installed = PENDING;
    this.installed = await this.#worker.post("installed", [
      await this.#otherBrowsers(),
    ]);
  }

  /** Forget the last extension, and stop what is still going on for it. */
  #forget() {
    this.#worker?.terminate();
    this.#worker = new lazy.BasePromiseWorker(WORKER, { type: "module" });
    this.#question = null;
    this.installed = undefined;
    this.edition = undefined;
    this.isAdded = undefined;
    this.report = undefined;
    this.saved = undefined;
    this.isCopied = false;
    this.hasNoId = false;
  }

  // Answers

  async #look(question) {
    this.#forget();
    this.#question = question;
    const worker = this.#worker;
    let { id, path } = question;
    if (id && !path) {
      this.#findEdition();
      const [copy] = await worker.post("installed", [
        await this.#otherBrowsers(),
        id,
      ]);
      if (worker != this.#worker || !copy) {
        return;
      }
      this.#question = question = { ...question, ...copy };
      ({ path } = question);
    }
    this.report = PENDING;
    let report;
    try {
      report = await worker.post("check", [path, id]);
    } catch (error) {
      console.error(error);
      report = { error: null };
    }
    if (worker != this.#worker) {
      return;
    }
    this.report = report;
    if (report.extensionId) {
      const { extensionId, name, firefoxEdition } = report;
      this.#question = { ...question, id: extensionId, name };
      if (this.edition === undefined || (firefoxEdition && !this.edition?.id)) {
        this.#findEdition(firefoxEdition);
      }
    }
  }

  /**
   * Ask Mozilla for the Firefox edition. The browser loads the whole list and
   * searches it here. So Mozilla only learns of an extension that it has.
   */
  async #findEdition(addonId) {
    const question = this.#question;
    this.edition = PENDING;
    let edition;
    try {
      const { addons } = await lazy.AddonRepository.getMappedAddons("chrome", [
        question.id,
      ]);
      if (!addons.length && addonId) {
        addons.push(...(await lazy.AddonRepository.getAddonsByIDs([addonId])));
      }
      edition = addons.find(({ sourceURI }) => sourceURI) ?? null;
    } catch (error) {
      console.error(error);
      edition = { error: true };
    }
    if (this.#question?.id == question.id) {
      this.edition = edition;
      this.#updateAdded();
    }
  }

  async #otherBrowsers() {
    const browsers = [];
    for (const browser of BROWSERS) {
      const path = await lazy.ChromeMigrationUtils.getDataPath(browser);
      if (path) {
        browsers.push({ browser, path });
      }
    }
    return browsers;
  }

  // The Firefox edition

  async #updateAdded() {
    const id = this.edition?.id;
    this.isAdded = !!id && !!(await lazy.AddonManager.getAddonByID(id));
  }

  onInstalled() {
    this.#updateAdded();
  }

  onUninstalled() {
    this.#updateAdded();
  }

  /** The same way as in the add-ons manager, with the same questions. */
  async #onAdd() {
    const { id, name, sourceURI } = this.edition;
    const install = await lazy.AddonManager.getInstallForURL(sourceURI.spec, {
      id,
      name,
      type: "extension",
      telemetryInfo: { source: "about:addons" },
    });
    lazy.AddonManager.installAddonFromWebpage(
      "application/x-xpinstall",
      window.docShell.chromeEventHandler,
      Services.scriptSecurityManager.getSystemPrincipal(),
      install
    );
  }

  #onManage() {
    const view = `addons://detail/${encodeURIComponent(this.edition.id)}`;
    window.browsingContext.topChromeWindow.BrowserAddonUI.openAddonsMgr(view);
  }

  // The report and the converted package

  async #onCopy() {
    const { name, version, extensionId, findings, native } = this.report;
    const [verdict, ...headings] = await document.l10n.formatMessages([
      { id: `bridge-verdict-${this.report.verdict}`, args: this.report },
      ...SUPPORT.map(support => ({ id: `bridge-support-${support}` })),
      { id: "bridge-support-native" },
    ]);
    const lines = [
      `${name} ${version} (${extensionId})`,
      ...verdict.attributes.map(({ value }) => value),
    ];
    SUPPORT.forEach((support, index) => {
      const some = findings.filter(finding => finding.support == support);
      if (some.length) {
        lines.push("", `${headings[index].value}:`);
      }
      for (const { name: api, effect, plan, files } of some) {
        lines.push(`- ${typographic(effect)} [${api}]`);
        lines.push(...(plan ? [`  ${plan}`] : []));
        lines.push(...(files.length ? [`  ${files.join(", ")}`] : []));
      }
    });
    if (native.length) {
      lines.push("", `${headings.at(-1).value}: ${native.join(", ")}`);
    }
    await navigator.clipboard.writeText(`${lines.join("\n")}\n`);
    this.isCopied = true;
  }

  async #onSave() {
    const { name, version } = this.report;
    const fileName = `${name} ${version}`.replace(/[^\p{L}\p{N}.-]+/gu, "-");
    const path = await this.#pickFile("Save", "bridge-save-title", "xpi", {
      name: `${fileName}.xpi`,
    });
    if (!path) {
      return;
    }
    this.saved = PENDING;
    try {
      await this.#worker.post("save", [path]);
      this.saved = path;
    } catch (error) {
      console.error(error);
      this.saved = { error: true };
    }
  }

  async #pickFile(mode, titleId, extension, { name = "" } = {}) {
    const title = await document.l10n.formatValue(titleId);
    const picker = Cc["@mozilla.org/filepicker;1"].createInstance(
      Ci.nsIFilePicker
    );
    picker.init(window.browsingContext, title, picker[`mode${mode}`]);
    picker.defaultString = name;
    picker.defaultExtension = extension;
    picker.appendFilter(`*.${extension}`, `*.${extension}`);
    const answer = await new Promise(resolve => picker.open(resolve));
    return answer == picker.returnCancel ? null : picker.file.path;
  }

  #onOpenTemporary(event) {
    event.preventDefault();
    this.#openTab(TEMPORARY_ADDONS);
  }

  #openTab(url) {
    window.browsingContext.topChromeWindow.openTrustedLinkIn(url, "tab", {
      inBackground: false,
    });
  }

  // What the page shows

  render() {
    return html`
      <moz-page-header
        headinglevel="1"
        iconsrc="chrome://mozapps/skin/extensions/extension.svg"
        data-l10n-id="bridge-header"
      ></moz-page-header>
      ${this.#searchTemplate()}
      <div class="results" aria-live="polite">
        ${this.#installedTemplate()} ${this.#editionTemplate()}
        ${this.#reportTemplate()}
      </div>
    `;
  }

  #searchTemplate() {
    return html`<moz-card>
      <div class="search">
        <moz-input-text
          id="link"
          data-l10n-id="bridge-link"
          @keydown=${this.#onKeyDown}
        ></moz-input-text>
        <moz-button
          type="primary"
          data-l10n-id="bridge-search"
          @click=${this.#onSearch}
        ></moz-button>
      </div>
      ${
        this.hasNoId
          ? this.#messageTemplate("bridge-no-id", "warning")
          : nothing
      }
      <div class="buttons">
        <moz-button
          data-l10n-id="bridge-open"
          iconsrc=${icon("folder")}
          @click=${this.#onOpenFile}
        ></moz-button>
        <moz-button
          data-l10n-id="bridge-show-installed"
          iconsrc="chrome://browser/skin/import.svg"
          @click=${this.#onShowInstalled}
        ></moz-button>
      </div>
    </moz-card>`;
  }

  #waitingTemplate(l10nId) {
    return html`<p class="waiting">
      <img src=${icon("loading")} alt="" />
      <span data-l10n-id=${l10nId}></span>
    </p>`;
  }

  #messageTemplate(l10nId, type = "info", { args = {}, button } = {}) {
    return html`<moz-message-bar
      type=${type}
      data-l10n-id=${l10nId}
      data-l10n-attrs="heading, message"
      data-l10n-args=${JSON.stringify(args)}
    >
      ${
        button
          ? html`<moz-button
              slot="actions"
              data-l10n-id=${button.l10nId}
              @click=${button.onClick}
            ></moz-button>`
          : nothing
      }
    </moz-message-bar>`;
  }

  #installedTemplate() {
    const { installed } = this;
    if (!installed) {
      return nothing;
    }
    if (installed == PENDING) {
      return this.#waitingTemplate("bridge-installed-searching");
    }
    if (!installed.length) {
      return this.#messageTemplate("bridge-installed-none");
    }
    return html`<moz-card>
      <h2 data-l10n-id="bridge-installed"></h2>
      <moz-box-group>
        ${installed.map(
          extension =>
            html`<moz-box-button
              label=${extension.name}
              description=${`${extension.browser} · ${extension.version}`}
              @click=${() => this.#look(extension)}
            ></moz-box-button>`
        )}
      </moz-box-group>
    </moz-card>`;
  }

  #editionTemplate() {
    const { edition } = this;
    if (edition === undefined) {
      return nothing;
    }
    if (edition == PENDING) {
      return this.#waitingTemplate("bridge-edition-searching");
    }
    if (!edition) {
      const { name, id } = this.#question;
      const onClick = () =>
        this.#openTab(lazy.AddonRepository.getSearchURL(name || id));
      return this.#messageTemplate("bridge-edition-none", "info", {
        button: { l10nId: "bridge-similar", onClick },
      });
    }
    if (edition.error) {
      const onClick = () => this.#findEdition(this.report?.firefoxEdition);
      return this.#messageTemplate("bridge-edition-failed", "warning", {
        button: { l10nId: "bridge-retry", onClick },
      });
    }

    const { name, creator, averageRating, reviewCount, amoListingURL } =
      edition;
    const picture = lazy.AddonManager.getPreferredIconURL(edition, 48, window);
    const rating = { rating: averageRating, count: reviewCount ?? 0 };
    return html`<moz-card class="edition">
      <h2 data-l10n-id="bridge-edition"></h2>
      <p data-l10n-id="bridge-edition-why"></p>
      <div class="addon">
        <img
          src=${
            picture
              ? lazy.getMozRemoteImageURL(picture, { size: 48 })
              : "chrome://mozapps/skin/extensions/extensionGeneric.svg"
          }
          alt=""
        />
        <div>
          <strong>${name}</strong>
          <span
            class="details"
            ?hidden=${!creator}
            data-l10n-id="bridge-edition-author"
            data-l10n-args=${JSON.stringify({ author: creator?.name ?? "" })}
          ></span>
          <span
            class="details"
            ?hidden=${!averageRating}
            data-l10n-id="bridge-edition-rating"
            data-l10n-args=${JSON.stringify(rating)}
          ></span>
        </div>
        ${
          this.isAdded
            ? html`<span
                  class="added"
                  data-l10n-id="bridge-edition-added"
                ></span>
                <moz-button
                  data-l10n-id="bridge-edition-manage"
                  @click=${this.#onManage}
                ></moz-button>`
            : html`<moz-button
                type="primary"
                data-l10n-id="bridge-edition-add"
                @click=${this.#onAdd}
              ></moz-button>`
        }
      </div>
      ${
        amoListingURL
          ? html`<a
              href=${amoListingURL}
              target="_blank"
              data-l10n-id="bridge-edition-details"
            ></a>`
          : nothing
      }
    </moz-card>`;
  }

  #reportTemplate() {
    const { report } = this;
    if (!report) {
      return this.edition === undefined
        ? nothing
        : html`<p class="details" data-l10n-id="bridge-no-package"></p>`;
    }
    if (report == PENDING) {
      return this.#waitingTemplate("bridge-checking");
    }
    if (report.error) {
      const args = { reason: typographic(report.error) };
      return this.#messageTemplate("bridge-error", "error", { args });
    }
    if (!report.verdict) {
      return this.#messageTemplate("bridge-error-unreadable", "error");
    }
    const { name, version, verdict, score, findings, native } = report;
    const { browser } = this.#question;
    return html`<moz-card class="report">
        <h2 data-l10n-id="bridge-report"></h2>
        <p class="details">
          <strong>${name}</strong> ${version}
          <span
            ?hidden=${!browser}
            data-l10n-id="bridge-report-copy"
            data-l10n-args=${JSON.stringify({ browser: browser ?? "" })}
          ></span>
        </p>
        ${this.#messageTemplate(
          `bridge-verdict-${verdict}`,
          VERDICTS[verdict],
          {
            args: { score },
          }
        )}
        ${SUPPORT.map(support =>
          this.#findingsTemplate(
            support,
            findings.filter(finding => finding.support == support)
          )
        )}
        ${
          native.length
            ? html`<h3 data-l10n-id="bridge-support-native"></h3>
                <p class="native">
                  ${native.map(api => html`<code>${api}</code>`)}
                </p>`
            : nothing
        }
        <moz-button
          data-l10n-id=${this.isCopied ? "bridge-copied" : "bridge-copy"}
          iconsrc=${icon("edit-copy")}
          @click=${this.#onCopy}
        ></moz-button>
      </moz-card>
      ${this.#convertTemplate()}`;
  }

  #findingsTemplate(support, findings) {
    return findings.length
      ? html`<h3 data-l10n-id=${`bridge-support-${support}`}></h3>
          <ul class="findings ${support}">
            ${findings.map(
              ({ name, effect }) =>
                html`<li>
                  <img src=${SUPPORT_ICONS[support]} alt="" />
                  <span>${typographic(effect)} <code>${name}</code></span>
                </li>`
            )}
          </ul>`
      : nothing;
  }

  /** It matters most if there is no Firefox edition. */
  #convertTemplate() {
    const { saved } = this;
    const file = typeof saved == "string" ? PathUtils.filename(saved) : "";
    return html`<moz-card
      class="convert"
      type="accordion"
      headinglevel="2"
      ?expanded=${!this.edition?.id}
      data-l10n-id="bridge-convert"
    >
      <p data-l10n-id="bridge-convert-signed"></p>
      <ul>
        <li>
          <span data-l10n-id="bridge-convert-try"></span>
          <a
            href=${TEMPORARY_ADDONS}
            data-l10n-id="bridge-temporary"
            @click=${this.#onOpenTemporary}
          ></a>
        </li>
        <li>
          <span data-l10n-id="bridge-convert-sign"></span>
          <a
            href=${DEVELOPER_HUB}
            target="_blank"
            data-l10n-id="bridge-developers"
          ></a>
        </li>
        <li data-l10n-id="bridge-convert-ask"></li>
      </ul>
      ${
        saved?.error
          ? this.#messageTemplate("bridge-save-failed", "error")
          : nothing
      }
      ${
        file
          ? this.#messageTemplate("bridge-saved", "success", {
              args: { file },
              button: {
                l10nId: "bridge-show-file",
                onClick: () => new lazy.FileUtils.File(saved).reveal(),
              },
            })
          : nothing
      }
      <moz-button
        data-l10n-id="bridge-save"
        ?disabled=${saved == PENDING}
        @click=${this.#onSave}
      ></moz-button>
    </moz-card>`;
  }
}
customElements.define("extension-bridge", ExtensionBridge);
