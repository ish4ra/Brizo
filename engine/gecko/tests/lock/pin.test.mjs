/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// The rules for the PIN of a profile (additions/lock/PinCode.sys.mjs)
import assert from "node:assert/strict";
import { pbkdf2Sync } from "node:crypto";
import { test } from "node:test";

const { createRecord, isEasy, isPin, matches, parseRecord, waitAfter } = await import("../../additions/lock/PinCode.sys.mjs");

const record = await createRecord("273946");

test("a PIN has 4 to 8 digits", () => {
  for (const pin of ["0000", "2739", "12345678"]) {
    assert.ok(isPin(pin), pin);
  }
  for (const text of ["", "273", "123456789", "27a9", " 2739", "2739\n", "-273", "2.73", "١٢٣٤", "２７３９"]) {
    assert.ok(!isPin(text), JSON.stringify(text));
  }
});

test("PINs that people try first", () => {
  for (const pin of ["0000", "77777777", "1234", "7890", "4321", "3210", "1212", "123123", "20202020", "2580", "0852"]) {
    assert.ok(isEasy(pin), pin);
  }
  for (const pin of ["2739", "1357", "1235", "19283746", "0912", "4471"]) {
    assert.ok(!isEasy(pin), pin);
  }
});

test("the PIN itself is nowhere in what is stored", () => {
  assert.deepEqual(Object.keys(record).sort(), ["failures", "hash", "method", "rounds", "salt", "version"]);
  assert.ok(!JSON.stringify(record).includes("273946"));
  assert.ok(!Buffer.from(record.hash, "base64").toString("latin1").includes("273946"));
  assert.equal(Buffer.from(record.salt, "base64").length, 16);
});

test("what is stored is PBKDF2 with SHA-256 and a million rounds", () => {
  assert.equal(record.rounds, 1000000);
  // The same with Node's own implementation
  const wanted = pbkdf2Sync("273946", Buffer.from(record.salt, "base64"), record.rounds, 32, "sha256");
  assert.equal(record.hash, wanted.toString("base64"));
});

test("the same PIN looks different in every profile", async () => {
  const other = await createRecord("273946");
  assert.notEqual(other.salt, record.salt);
  assert.notEqual(other.hash, record.hash);
});

test("only the right PIN matches", async () => {
  assert.equal(await matches(record, "273946"), true);
  for (const wrong of ["273947", "2739", "2739460", "", "abcd"]) {
    assert.equal(await matches(record, wrong), false, wrong);
  }
  assert.equal(await matches(await createRecord("0273946"), "273946"), false);
});

test("a PIN that isn't one can't be set", async () => {
  await assert.rejects(createRecord("12"), TypeError);
  await assert.rejects(createRecord("password"), TypeError);
});

test("the wait gets longer after every wrong PIN", () => {
  assert.deepEqual([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 1000].map(waitAfter), [0, 0, 0, 0, 0, 30, 60, 300, 900, 3600, 3600, 3600]);
});

test("the file comes back as it was written", () => {
  assert.deepEqual(parseRecord(JSON.stringify(record)), record);
  assert.deepEqual(parseRecord(JSON.stringify({ ...record, failures: 7 })).failures, 7);
});

test("a file that somebody has changed doesn't open anything", () => {
  const damaged = [
    "", "{", "null", "[]", "{}", JSON.stringify(record).slice(0, 60),
    ...[
      { version: 2 }, { method: "none" }, { rounds: 1 }, { rounds: "1000000" }, { rounds: 1e12 }, { salt: "" }, { salt: "%" }, { hash: "" },
      { hash: "AAAA" }, { failures: -1 }, { failures: "0" }, { failures: null }, { failures: 1.5 },
    ].map(change => JSON.stringify({ ...record, ...change })),
  ];
  for (const text of damaged) {
    assert.equal(parseRecord(text), null, text);
  }
});
