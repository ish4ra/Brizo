/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Checks and converts one extension after the other. This happens in a worker,
 * because a large package keeps the processor busy for a while.
 */

import { PromiseWorker } from "resource://gre/modules/workers/PromiseWorker.mjs";
import { Compatibility } from "./compatibility.mjs";
import { Converter, describe, writeXpi } from "./convert.mjs";
import {
  PackageError,
  checkName,
  checkPackageSize,
  checkReadSize,
  checkSizes,
  openPackage,
  pack,
} from "./package.mjs";

const EXTENSION_ID = /^[a-p]{32}$/;

const load = async name =>
  (await fetch(`chrome://browser/content/additions/crx/${name}`)).json();

/** The paths in a folder. A folder that nobody may read counts as empty. */
const childrenOf = path =>
  IOUtils.getChildren(path, { ignoreAbsent: true }).catch(() => []);

/** An extension that another browser has unpacked, with names like in a package. */
class Folder {
  #path;
  #sizes = new Map();

  static async open(path) {
    const folder = new Folder();
    folder.#path = path;
    await folder.#list(path, "");
    return folder;
  }

  async #list(path, prefix) {
    for (const child of (await IOUtils.getChildren(path)).sort()) {
      const name = prefix + PathUtils.filename(child);
      checkName(name);
      const { type, size } = await IOUtils.stat(child);
      if (type == "directory") {
        await this.#list(child, `${name}/`);
      } else if (type == "regular") {
        this.#sizes.set(name, size);
      }
    }
    checkSizes([...this.#sizes.values()]);
  }

  #load(name) {
    return IOUtils.read(PathUtils.join(this.#path, ...name.split("/")));
  }

  names() {
    return this.#sizes.keys();
  }

  has(name) {
    return this.#sizes.has(name);
  }

  read(name) {
    checkReadSize(name, this.#sizes.get(name));
    return this.#load(name);
  }

  async pack(name) {
    return pack(await this.#load(name));
  }
}

const methods = {
  /**
   * Check a package, or the folder of an installed extension if `id` is given.
   * The answer is a report, or {error} with a sentence for the user.
   */
  async check(path, id) {
    try {
      let extensionId = id;
      if (id) {
        this.files = await Folder.open(path);
      } else {
        checkPackageSize((await IOUtils.stat(path)).size);
        const content = await openPackage(await IOUtils.read(path));
        extensionId = content.extensionId;
        this.files = content.archive;
      }
      const converter = new Converter(
        new Compatibility(
          await load("gecko_api.json"),
          await load("rules.json")
        )
      );
      this.conversion = await converter.convert(extensionId, this.files);
    } catch (error) {
      if (error instanceof PackageError) {
        return { error: error.message };
      }
      throw error;
    }
    const { manifest: _, addedFiles: __, ...report } = this.conversion;
    return report;
  },

  /** Write the converted extension that check() has read last. */
  async save(path) {
    const data = await writeXpi(this.files, this.conversion);
    await IOUtils.write(path, data, { tmpPath: `${path}.part` });
  },

  /**
   * The extensions in the folders of other browsers. If `id` is given, only
   * this one. Every extension appears once, in its newest version.
   */
  async installed(browsers, id = null) {
    const { compare } = new Intl.Collator("en", { numeric: true });
    const result = new Map();
    for (const { browser, path } of browsers) {
      // Opera has only one profile, and no folder for it.
      for (const profile of [path, ...(await childrenOf(path))]) {
        const parent = PathUtils.join(profile, "Extensions");
        const folders = id
          ? [PathUtils.join(parent, id)]
          : await childrenOf(parent);
        for (const folder of folders) {
          const extensionId = PathUtils.filename(folder);
          const versions = (await childrenOf(folder)).sort(compare);
          if (EXTENSION_ID.test(extensionId) && versions.length) {
            const newest = versions.at(-1);
            const read = name =>
              IOUtils.read(PathUtils.join(newest, ...name.split("/"))).catch(
                () => null
              );
            const found = await describe(read).catch(() => null);
            const other = result.get(extensionId);
            if (
              found &&
              (!other || compare(found.version, other.version) > 0)
            ) {
              const values = { ...found, id: extensionId, path: newest };
              result.set(extensionId, { ...values, browser });
            }
          }
        }
      }
    }
    return [...result.values()].sort((a, b) => compare(a.name, b.name));
  },
};

const worker = new PromiseWorker.AbstractWorker();
worker.dispatch = (method, args = []) => methods[method](...args);
worker.postMessage = (message, ...transfers) =>
  self.postMessage(message, ...transfers);
worker.close = () => self.close();
self.addEventListener("message", message => worker.handleMessage(message));
self.addEventListener("unhandledrejection", error => {
  throw error.reason;
});
