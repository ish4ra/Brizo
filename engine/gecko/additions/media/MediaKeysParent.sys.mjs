/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

import { MediaDetector } from "./MediaDetector.sys.mjs";

export class MediaKeysParent extends JSWindowActorParent {
  receiveMessage({ data: { keySystem } }) {
    MediaDetector.protect(this.browsingContext, String(keySystem));
  }
}
