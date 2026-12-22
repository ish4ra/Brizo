# CRX bridge

The core of Phase 5. It opens a Chrome extension package (`.crx`), checks it, rewrites it for Gecko and
says what won't work. It needs only Python 3.12 or newer and has nothing to do with the browser build.

**Status: a tested library with a command line, not connected to Brizo.** Brizo can't install the result
yet ([why](#why-brizo-cant-install-the-result-yet)).

## Use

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
| Search the code | [`code_scan.py`](code_scan.py) | Finds the browser functions that the scripts mention |
| Judge | [`compatibility.py`](compatibility.py), [`gecko_api.json`](gecko_api.json) | The names that Gecko knows come from Firefox's own schemas. A table adds what the user loses |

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
| Native | Gecko has the same function. Not listed | × 1 |
| Works differently | Runs, with a difference that the user may notice | × 0.95 |
| Shimmable | Missing, but another Gecko function does the same job. The JSON report describes the mapping, for example `sidePanel.open()` → `sidebarAction.open()`. **No shim exists yet** | × 0.7 |
| Unsupported | Missing in Gecko or tied to Google, such as `debugger`, `offscreen`, `gcm`, `enterprise.*` and Google sign-in with `identity` | × 0.5 |

The score starts at 100 and is multiplied once for each affected topic. It is an estimate, not a test
result, and every report says that nobody has tried the extension. The search has limits:

- It searches text. It misses functions whose names are put together at run time, and it can't tell whether
  code ever runs.
- It compares names. Options that differ, such as buttons in notifications, and features of Chrome's web
  platform aren't noticed.

## Why Brizo can't install the result yet

The `.xpi` isn't signed, and Brizo keeps Firefox's signature check (`xpinstall.signatures.required`) on. It
refuses the file, as it should: otherwise any program or website could offer unsigned add-ons.

Installing converted extensions needs a privileged part inside Brizo. It has to check and convert the
package itself, show the report, ask the user, and then allow exactly this converted file and nothing
else, for example by keeping its hash. The general signature check must stay on. This part is not designed
in detail yet and belongs to Phase 5.

Also open: whether the Chrome Web Store's terms allow Brizo to download packages from it. The bridge
downloads no packages. It works on a file that the user already has.

## What was tested

- The unit tests, on every push. They build signed packages in memory; one more was packed by Chromium itself.
- By hand on 2026-12-22 with Firefox 161.0 on Linux, as temporary add-ons: 146 variations of manifests. Gecko
  accepted 145 of them. The other one names a rule set with a leading `_`, which Gecko doesn't allow. A worker
  with `importScripts()` ran, and the names in `gecko_api.json` matched the running browser.
- **Not tested:** any package downloaded from the Chrome Web Store, and the live list on addons.mozilla.org.
- A valid signature proves that the package belongs to its ID. It doesn't prove that it came from the
  store. `crx3.load(…, required_signers=…)` can demand the store's key, but its fingerprint still has to be
  checked against Chromium's source, so it isn't included.

```bash
python3 -B -m unittest discover -s features/crx-bridge/tests
```

After moving to a newer Firefox, update the list of names from its source:

```bash
python3 features/crx-bridge/update_gecko_api.py <firefox-source>
```
