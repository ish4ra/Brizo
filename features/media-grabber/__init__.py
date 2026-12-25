# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The Media Grabber's core. It is imported as `media_grabber`; __main__.py explains how."""


class GrabberError(Exception):
    """An expected problem. The text is for the user, `code` is for the program that asked."""
    code = "failed"
