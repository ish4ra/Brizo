/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/** Tells the parent process when a page has really started to use DRM. */
export class MediaKeysChild extends JSWindowActorChild {
  observe(_subject, _topic, data) {
    const { status, keySystem } = JSON.parse(data);
    // Many players only ask what the browser supports. That is another status.
    if (status == "cdm-created") {
      this.sendAsyncMessage("MediaKeys:Used", { keySystem });
    }
  }
}
