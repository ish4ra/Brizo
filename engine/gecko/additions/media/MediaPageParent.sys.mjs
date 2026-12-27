/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

import { MediaDetector } from "./MediaDetector.sys.mjs";

export class MediaPageParent extends JSWindowActorParent {
  receiveMessage({ data }) {
    MediaDetector.setElements(this.manager, data);
  }

  look() {
    this.sendAsyncMessage("MediaPage:Look");
  }

  /** What the page says about itself: {headings, about}. */
  describe() {
    return this.sendQuery("MediaPage:Describe");
  }

  /** {width, height, pixels}, or null. */
  draw(wanted) {
    return this.sendQuery("MediaPage:Draw", wanted);
  }

  /** The DASH manifests in the scripts of the page. */
  findManifests() {
    return this.sendQuery("MediaPage:FindManifests");
  }
}
