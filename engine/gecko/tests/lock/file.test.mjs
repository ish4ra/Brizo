/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

// A refreshed profile keeps its lock (additions/lock/LockFile.sys.mjs)
import assert from "node:assert/strict";
import {
  copyFileSync,
  existsSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { basename, join } from "node:path";
import { afterEach, beforeEach, test } from "node:test";

const { LockFile } = await import("../../additions/lock/LockFile.sys.mjs");
const NAME = "pin-lock.json";

/** What the module needs from an nsIFile. */
class File {
  constructor(path) {
    this.path = path;
  }
  clone() {
    return new File(this.path);
  }
  append(name) {
    this.path = join(this.path, name);
  }
  exists() {
    return existsSync(this.path);
  }
  copyTo(folder, name) {
    const target = join(folder.path, name || basename(this.path));
    assert.ok(!existsSync(target), "Firefox refuses to replace a file");
    copyFileSync(this.path, target);
  }
}

let root, before, after;
beforeEach(() => {
  root = mkdtempSync(join(tmpdir(), "pin-lock-"));
  [before, after] = ["before", "after"].map(name => {
    return new File(mkdtempSync(join(root, name)));
  });
});
afterEach(() => rmSync(root, { recursive: true }));

const lockOf = folder => {
  const path = join(folder.path, NAME);
  return existsSync(path) ? readFileSync(path, "utf8") : null;
};

/** A part of the data, such as the cookies. */
const makePart = done => ({
  type: 2,
  migrate(callback) {
    done.push(lockOf(after));
    callback(true);
  },
});

test("the lock is there before anything else is copied", () => {
  writeFileSync(join(before.path, NAME), "the lock");
  const done = [];
  const parts = [makePart(done), makePart(done)].map(part =>
    LockFile.keep(part, before, after)
  );
  assert.deepEqual(
    parts.map(part => part.type),
    [2, 2]
  );
  assert.equal(lockOf(after), null, "Until then, it is only a list.");
  const answers = [];
  parts.forEach(part => part.migrate(isRight => answers.push(isRight)));
  assert.deepEqual(done, ["the lock", "the lock"]);
  assert.deepEqual(answers, [true, true]);
});

test("without the lock, nothing is copied", () => {
  writeFileSync(join(before.path, NAME), "the lock");
  const done = [];
  const part = LockFile.keep(makePart(done), before, after);
  rmSync(after.path, { recursive: true });
  assert.throws(() => part.migrate(() => {}));
  assert.deepEqual(done, []);
});

test("a profile without a PIN stays as it is", () => {
  const part = makePart([]);
  assert.equal(LockFile.keep(part, before, after), part);
  part.migrate(() => {});
  assert.equal(lockOf(after), null);
});
