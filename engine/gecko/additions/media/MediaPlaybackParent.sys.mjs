/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

import { PlaybackJob } from "./PlaybackJob.sys.mjs";

export class MediaPlaybackParent extends JSWindowActorParent {
  receiveMessage({ name, data }) {
    const { embedderElement } = this.browsingContext.top;
    const [, short] = name.split(":");
    return PlaybackJob.receive(embedderElement, short, data, this);
  }
}
