/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * The file in the folder of a profile that says how to check its PIN. If there
 * is none, the profile isn't locked.
 */

const NAME = "pin-lock.json";

function fileIn(folder) {
  const file = folder.clone();
  file.append(NAME);
  return file;
}

export const LockFile = {
  /** The text of the file, or null. At the start, nothing can wait for it. */
  read() {
    const file = fileIn(Services.dirsvc.get("ProfD", Ci.nsIFile));
    if (!file.exists()) {
      return null;
    }
    try {
      return Cu.readUTF8File(file);
    } catch (e) {
      console.error(e);
      return ""; // It stays locked.
    }
  },

  write(record) {
    const path = PathUtils.join(PathUtils.profileDir, NAME);
    return record
      ? IOUtils.writeJSON(path, record, { tmpPath: `${path}.tmp`, flush: true })
      : IOUtils.remove(path, { ignoreAbsent: true });
  },

  /**
   * "Refresh" copies the data of a profile into a new one. The new one keeps
   * the lock, or everybody could get around the PIN in this way.
   *
   * @param {object} resource
   *   A part of the data, with the function that copies it.
   * @param {nsIFile} oldFolder
   * @param {nsIFile} newFolder
   */
  keep(resource, oldFolder, newFolder) {
    const file = fileIn(oldFolder);
    if (!file.exists()) {
      return resource;
    }
    return {
      ...resource,
      migrate(callback) {
        if (!fileIn(newFolder).exists()) {
          file.copyTo(newFolder, "");
        }
        return resource.migrate(callback);
      },
    };
  },
};
