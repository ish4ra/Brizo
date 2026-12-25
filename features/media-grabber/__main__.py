# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Start the program that the browser talks to: python3 features/media-grabber"""
import importlib.util
import pathlib
import sys

FOLDER = pathlib.Path(__file__).resolve().parent

# Python searches this folder for modules when it starts a program in it. Then queue.py would hide
# Python's own module of that name. So the folder leaves the search path and becomes a package.
sys.path = [entry for entry in sys.path if pathlib.Path(entry).resolve() != FOLDER]
spec = importlib.util.spec_from_file_location("media_grabber", FOLDER / "__init__.py",
                                              submodule_search_locations=[str(FOLDER)])
sys.modules["media_grabber"] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sys.modules["media_grabber"])

if __name__ == "__main__":
    from media_grabber import native_host
    sys.exit(native_host.main())
