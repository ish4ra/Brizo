# CRX bridge

The Chrome extension bridge of Phase 5. It looks for the Firefox edition of an extension first. If there is none, it
checks the Chrome package (`.crx`), says what won't work in Brizo, and converts it to a Firefox add-on (`.xpi`).

It exists twice, with the same rules and the same answers:

| | Where | For |
| --- | --- | --- |
| **In the browser** | [`engine/gecko/additions/content/crx/`](../../engine/gecko/additions/content/crx), JavaScript | Everybody. [More below](#in-the-browser) |
| **Command line tool** | This folder, Python 3.12 or newer | Developers, and the reference for the tests |

Brizo doesn't install converted packages, because they have no signature. [Why, and what users can do](#the-signature)

## Command line tool

```bash
python3 features/crx-bridge/cli.py inspect extension.crx
python3 features/crx-bridge/cli.py convert extension.crx converted.xpi
python3 features/crx-bridge/cli.py extract extension.crx new-folder
```

`inspect` and `convert` print a report like this one, or JSON with `--json`:

```text
Panel notes 1.4 (ahjaajmmjodcgnpaommmglnmpcfjaodi)
This extension will only work in part. Compatibility: 33 of 100.

Won't work:
  - Work that the extension does in a hidden page fails, such as playing sound or reading the clipboard. [offscreen]

Won't work yet (Brizo could add it):
  - The extension controls its side panel in a way that Brizo's sidebar doesn't understand yet. [sidePanel]

Works differently:
  - The extension's background runs as a page instead of a service worker. [background]

This is an estimate from the extension's files, compared with Firefox 161.0.1. Nobody has tried the extension.
```

`--check-amo` first asks addons.mozilla.org for a Firefox edition and stops if there is one.
Exit codes: 0 done, 1 the package can't be used, 2 wrong arguments, 3 a Firefox edition exists.

## What it does

| Step | File | |
| --- | --- | --- |
| Check the package | [`crx3.py`](crx3.py) | Reads the CRX3 format and verifies every signature (RSA and ECDSA P-256). One of the keys must belong to the extension's ID. Refuses file names that lead out of the folder ("Zip Slip"), links, duplicate names, encrypted files, and archives with more than 50,000 files or 1 GiB |
| Look for a Firefox edition | [`amo_lookup.py`](amo_lookup.py) | A real Firefox edition always wins. The lookup is a small interface, so Brizo can supply its own. The reader for Mozilla's list loads the whole list: Mozilla doesn't learn which extension somebody has |
| Convert the manifest | [`manifest_converter.py`](manifest_converter.py) | See below. Writes the `.xpi` as well; the same input gives the same file |
| Search the code | [`code_scan.py`](code_scan.py) | Finds the browser functions that the scripts mention, and those that they look for before they use them |
| Judge | [`compatibility.py`](compatibility.py), [`gecko_api.json`](gecko_api.json), [`rules.json`](rules.json) | The names that Gecko knows come from Firefox's own schemas. A table adds what the user loses. The browser uses the same two JSON files |

There is no switch to skip the signature or file name checks.

### The main changes to a manifest

| Chrome | Gecko |
| --- | --- |
| `background.service_worker` | `background.scripts`. `type: "module"` stays. Files that a classic worker loads with `importScripts()` go in front of it, together with a small script that replaces `importScripts()`. Files that are only known at run time can't be loaded, and the report says so |
| Extension ID | `browser_specific_settings.gecko.id` is always `<Chrome's ID>@crx-bridge`. A Firefox ID inside the package is ignored, because it could belong to another add-on; the report mentions it |
| `side_panel` | `sidebar_action` with the same page |
| Permissions | Those that Gecko knows stay, the others are removed and reported. `userScripts` becomes optional |
| Addresses with a port | The port is removed, because Gecko has no ports in address patterns. That gives access to all ports of the same host, and the report says so |
| Shortcuts, icons and other settings that Gecko would refuse | Removed. One wrong value makes Gecko refuse the whole extension |

### The report

| Class | Meaning | Counts |
| --- | --- | --- |
| Native | Gecko has the same function. The browser and the JSON report list the names | × 1 |
| Works differently | Runs, with a difference that the user may notice | × 0.95 |
| Shimmable | Missing, but another Gecko function does the same job. The JSON report describes the mapping, for example `sidePanel.open()` → `sidebarAction.open()`. **No shim exists yet** | × 0.7 |
| Unsupported | Missing in Gecko or tied to Google, such as `debugger`, `offscreen`, `gcm`, `enterprise.*` and Google sign-in with `identity` | × 0.5 |

The score starts at 100 and is multiplied once for each affected topic.

Many extensions look for a function before they use it, for example with `if (chrome.offscreen)` or
`chrome.sidePanel?.open()`. If it is missing, they lose only this part, and the rest should still work. The report says
so, and such a function counts less: × 0.7 if it is unsupported, and × 0.95 otherwise.

The score is an estimate, not a test result, and every report says that nobody has tried the extension. The search has
limits:

- It searches text. It misses functions whose names are put together at run time, and it can't tell whether
  code ever runs, or what an extension does instead of a missing function.
- It compares names. Options that differ, such as buttons in notifications, and features of Chrome's web
  platform aren't noticed.

## In the browser

The page is `about:chrome-extensions` (D-030). Ways to it:

- **Add-ons and themes › Chrome extensions**
- a button in the address bar, on the page of an extension in the Chrome Web Store
- a `.crx` file that somebody opens with **Install Add-on From File…** in the add-ons manager, or drops there

| Step | What the user sees |
| --- | --- |
| 1. Which extension? | A link to the store or an ID, a `.crx` file, or a list of the extensions in the other browsers on this computer (Chrome, Edge, Brave, Vivaldi, Opera and others) |
| 2. Firefox edition | If Mozilla's list has one: its name, author and rating, and **Add to Brizo** with the browser's usual question. The browser loads the whole list and searches it on the computer |
| 3. Report | What doesn't work, what doesn't work yet, what works differently, and what works as in Chrome, with the same score as here. It can be copied as text |
| 4. Conversion | **Save as .xpi…**, and what can be done with the file |

| File | |
| --- | --- |
| `ChromeExtensions.sys.mjs` | The only part that starts with the browser: the address, the button, and packages from the add-ons manager |
| `bridge.html`, `bridge.mjs`, `bridge.css` | The page. Websites can neither open it nor link to it |
| `worker.mjs` | Reads and checks extensions in the background, so the browser stays quick |
| `package.mjs`, `scan.mjs`, `compatibility.mjs`, `convert.mjs` | The rules, the same as in the Python files here |

### The signature

The converted `.xpi` isn't signed. Brizo keeps Firefox's signature check (`xpinstall.signatures.required`), and like
every release version of Firefox it has no switch for it: otherwise any program or website could slip in harmful add-ons.
So the page has no button that installs a converted package. It says so and names what is possible:

- **Try it until Brizo is closed**, with Firefox's own page for temporary add-ons. Only for extensions that the user
  trusts, because they get all their permissions at once.
- **Let Mozilla sign it** for free, in Mozilla's Developer Hub. For one's own extensions, or if the licence allows it.
- **Ask the developer** for a Firefox edition.

A special installer inside Brizo for unsigned packages was considered and rejected (D-030).

### No downloads from the Chrome Web Store

Google's [terms for the store](https://ssl.gstatic.com/chrome/webstore/intl/en/gallery_tos.html) and its
[agreement with developers](https://developer.chrome.com/docs/webstore/program-policies/terms) allow access to it only
through the interface that Google provides. (This is what web searches showed on 2026-12-25. The pages themselves could
not be opened from the development sandbox.) So Brizo never loads a package from there. It works with files that the user
has, and with extensions that another browser on the same computer has already installed.

## What was tested

- **The unit tests**, on every push. They build signed packages in memory; one more was packed by Chromium itself.
- **Both sides against each other**, also on every push: `test_browser_side.py` runs the other tests once more, puts each
  of their questions to the browser's JavaScript as well (with Node.js), and compares the answers. On 2026-12-25 another
  60,000 random packages, scripts and manifests gave the same answers, except for two oddities that no real manifest has.
- **The page in a composed Brizo** (Firefox 161.0.1 on Linux) on 2026-12-25, with a local stand-in for addons.mozilla.org:
  a link, an ID, `.crx` files with RSA keys of 1,024 and 2,048 bits and with ECDSA, damaged files, a made-up Chrome
  profile, adding a signed add-on, saving, copying, dragging, dark and light. The converted package ran as a temporary
  add-on, and a normal installation was refused for its missing signature.
- **The live list on addons.mozilla.org**, by the [browser check](../../engine/gecko/README.md) on GitHub's Linux, macOS and
  Windows computers: it knows the Firefox edition of uBlock Origin.
- **Real extensions** on 2026-12-26: 308 packages from npm and Ubuntu, of which 62 are Firefox editions.
  - 304 were converted. The others are two Chrome Apps and two without a name or a version. Both sides gave the same
    answers for all of them.
  - Gecko accepted 300 of the converted manifests. The other four are templates that nobody has filled in.
  - Eight ran in a composed Brizo as temporary add-ons: the Chromium edition of uBlock Origin, Privacy Badger,
    KeePassXC-Browser, Browserpass, FoxyProxy, Proxy Switcher, Bulk Media Downloader, and DuckDuckGo's Autoconsent, which
    has a service worker. All of them started. Proxy Switcher then failed at the proxy settings, as its report says.
    Nobody has used them for longer.
  - They also corrected the report. Until then, names in comments counted as missing functions, and it made no difference
    whether an extension looks for a function first.
- **By hand on 2026-12-22** with Firefox 161.0 on Linux, as temporary add-ons: 146 variations of manifests. Gecko
  accepted 145 of them. The other one names a rule set with a leading `_`, which Gecko doesn't allow. A worker
  with `importScripts()` ran, and the names in `gecko_api.json` matched the running browser.
- **Not tested:** any package from the Chrome Web Store itself, and a real Chrome profile.
- A valid signature proves that the package belongs to its ID. It doesn't prove that it came from the
  store. `crx3.load(…, required_signers=…)` can demand the store's key, but its fingerprint still has to be
  checked against Chromium's source, so it isn't included.

```bash
python3 -B -m unittest discover -s features/crx-bridge/tests   # needs Node.js for the comparison
```

After moving to a newer Firefox, update the list of names from its source:

```bash
python3 features/crx-bridge/update_gecko_api.py <firefox-source>
```
