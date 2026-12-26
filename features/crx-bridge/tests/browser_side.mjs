/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at https://mozilla.org/MPL/2.0/. */

// Asks the browser's own modules (engine/gecko/additions/content/crx) the questions of test_browser_side.py, which
// arrive as JSON on the standard input. The answers go to the standard output.
import { readFile } from "node:fs/promises";
import * as pack from "../../../engine/gecko/additions/content/crx/package.mjs";
import { Compatibility } from "../../../engine/gecko/additions/content/crx/compatibility.mjs";
import { Converter, parseManifest, writeXpi } from "../../../engine/gecko/additions/content/crx/convert.mjs";
import { Scanner, WORKER_EVENTS, WORKER_FUNCTIONS, importedNames } from "../../../engine/gecko/additions/content/crx/scan.mjs";

const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const questions = JSON.parse(Buffer.concat(chunks));

const load = async name => JSON.parse(await readFile(new URL(`../${name}`, import.meta.url), "utf8"));
const compatibility = new Compatibility(await load("gecko_api.json"), await load("rules.json"));
const scanner = new Scanner(compatibility);
const converter = new Converter(compatibility);

const toBytes = text => new Uint8Array(Buffer.from(text, "base64"));
const toText = bytes => Buffer.from(bytes).toString("base64");
const VERDICTS = { works: "will probably work", partly: "will only work in part", fails: "will probably not work" };

/** The files of an extension, from [name, content] pairs. */
class Files {
  constructor(files) {
    this.files = new Map(files);
  }
  names() {
    return this.files.keys();
  }
  has(name) {
    return this.files.has(name);
  }
  async read(name) {
    return toBytes(this.files.get(name));
  }
}

const describe = conversion => ({
  extension_id: conversion.extensionId, addon_id: conversion.addonId, name: conversion.name, version: conversion.version,
  manifest_version: conversion.manifestVersion, firefox_edition: conversion.firefoxEdition, score: conversion.score,
  verdict: VERDICTS[conversion.verdict], native: conversion.native,
  findings: conversion.findings.map(({ isChecked, ...finding }) => ({ ...finding, is_checked: isChecked })),
  manifest: conversion.manifest, added_files: Object.fromEntries(conversion.addedFiles),
});

const ANSWERS = {
  async open(data) {
    const { extensionId, signers, archive } = await pack.openPackage(toBytes(data));
    const files = [];
    for (const name of archive.names()) {
      files.push([name, await answer(async () => toText(await archive.read(name)))]);
    }
    return { extension_id: extensionId, signers: [...new Set(signers)].sort(), files };
  },
  parse_manifest: data => parseManifest(toBytes(data)),
  convert: async (manifest, id, files) => describe(await converter.convertManifest(manifest, id, new Files(files))),
  convert_package: async data => {
    const { extensionId, archive } = await pack.openPackage(toBytes(data));
    return describe(await converter.convert(extensionId, archive));
  },
  write_xpi: async data => {
    const { extensionId, archive } = await pack.openPackage(toBytes(data));
    return toText(await writeXpi(archive, await converter.convert(extensionId, archive)));
  },
  // An archive of files that were not packed before, like those of an installed extension
  write_archive: async files => {
    const parts = [];
    for (const [name, content] of files) parts.push([name, await pack.pack(toBytes(content))]);
    return toText(pack.writeArchive(parts));
  },
  scan: text => scanner.scan(text),
  imported_names: text => [...importedNames(text)],
  worker_events: text => WORKER_EVENTS.test(text),
  worker_functions: text => WORKER_FUNCTIONS.test(text),
  assess: (name, version) => compatibility.assess(name, version),
  exists_in_gecko: (name, version) => compatibility.exists(name, version),
  finds_out: (name, version) => compatibility.findsOut(name, version),
  namespace_of: name => compatibility.split(name),
  limits: () => Object.fromEntries(Object.entries(pack).filter(([name]) => name.startsWith("MAX_"))),
  check_sizes: (count, size) => pack.checkSizes(Array(count).fill(size)) ?? null,
  check_read_size: size => pack.checkReadSize("a.js", size) ?? null,
};

async function answer(ask) {
  try {
    return { result: await ask() };
  } catch (error) {
    if (!(error instanceof pack.PackageError)) throw error;
    return { error: error.message };
  }
}

const answers = [];
for (const [name, values] of questions) answers.push(await answer(() => ANSWERS[name](...values)));
process.stdout.write(JSON.stringify(answers));
