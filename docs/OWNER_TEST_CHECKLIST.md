# Test checklist for Brizo v0.1 test builds

For the project owner, on the **M1 Mac** and the **Windows PC**. GitHub's checks have already started each
build, opened websites and read its settings. They can't judge what a person sees and hears, or what
macOS and Windows do with a downloaded app. **No platform counts as supported before this list was
completed on a real device.**

> These builds are for testing only. They are based on Firefox 161.0.1, which lacks Mozilla's newest
> security fixes, and they don't update themselves. Don't use them for banking or important accounts.

## 1. Download

1. Open the build's page on GitHub (**Actions**), signed in. Continue only if it has a green check mark.
2. Under **Artifacts**, download the package. GitHub keeps it for 30 days.

   | Device | Artifact |
   | --- | --- |
   | M1 Mac | `brizo-0.1.0-alpha-gecko161.0.1-macos-arm64` |
   | Windows PC | `brizo-0.1.0-alpha-gecko161.0.1-windows-x64` |

   If the name ends in `-DIAGNOSTIC-security-unverified`, or says `gecko161.0-` without the last `.1`, don't use
   it. The builds of Firefox 161.0 were refused.
3. Unpack it. Inside are the package and `SHA256SUMS.txt`. Check that the download is complete, in the folder
   with both files:

   Mac (Terminal). It has to say `OK`:

   ```bash
   shasum -a 256 -c SHA256SUMS.txt
   ```

   Windows (PowerShell). The long number has to match the one in `SHA256SUMS.txt`:

   ```powershell
   Get-FileHash .\brizo-0.1.0-alpha-gecko161.0.1-windows-x64.zip
   ```

## 2. Install and first start

**M1 Mac**
- [ ] Open the `.dmg`, drag **Brizo** to **Applications**, then open it there.
- [ ] macOS says that Apple could not verify Brizo. That is expected, because the build has no Apple
      certificate. Click **Done**, then **System Settings › Privacy & Security › Open Anyway**.
- [ ] If macOS says that Brizo is **damaged**, stop and report it. That would be a mistake in the build.

**Windows PC**
- [ ] Right-click the inner `.zip` › **Extract All**. Open the folder `brizo`, then `brizo.exe`.
- [ ] Windows says that it protected your PC. That is expected, because the build isn't signed. Click
      **More info › Run anyway**.
- [ ] If Windows blocks the app without that choice (Smart App Control), stop and report it.

Leave the protections of macOS and Windows switched on.

## 3. It is Brizo, and it leaves Firefox alone

- [ ] The Dock or taskbar, the menus and the About window say **Brizo**, not Firefox or Nightly. The icon is the
      sailboat: on a dark plate on the Mac, on its own on Windows.
- [ ] No fox and no Firefox logo on any page: New Tab, Settings, `about:addons`, a private window, a wrong
      address.
- [ ] The About window shows `0.1.0-alpha (test build)` and `161.0.1`, and offers no update.
- [ ] No welcome tour, and no question about the default browser.
- [ ] Firefox and Brizo can run at the same time. Firefox still has its own bookmarks and settings.
- [ ] `about:support` › **Profile Folder** opens a folder below
      `~/Library/Application Support/Brizo` (Mac) or `%APPDATA%\Brizo\Brizo` (Windows).

## 4. Protection

- [ ] `about:support`: **Fission Windows** says *Enabled by default*. **Enterprise Policies** says *Active*.
      Under **Sandbox**, both levels of the content process are 3 (Mac) or 9 (Windows).
- [ ] `about:policies` lists `DisableTelemetry` and `DisableAppUpdate` as `true`.
- [ ] `about:config`: `xpinstall.signatures.required` is `true`, and `toolkit.telemetry.enabled` is `false`.
- [ ] **Settings › Privacy and security** shows **Strict**. (It also says that your organization manages the
      browser. That is Firefox's text for any browser with built-in rules.)
- [ ] `https://expired.badssl.com` shows a warning instead of the page. `https://example.com` opens normally.
- [ ] After a minute, `about:addons` lists **uBlock Origin**, switched on. A page with many ads shows few or
      none, and the number on uBlock Origin's button grows.
- [ ] Switch off the internet and start Brizo again: it starts normally.

## 5. Everyday use

- [ ] Open, move and close many tabs and windows. Open a private window.
- [ ] A bookmark, the history and a changed setting are still there after a restart.
- [ ] Download a file. Open a PDF. Print a page.
- [ ] Play a video with sound, also in full screen. (Paid streaming services may refuse to play. They only
      accept browsers that they know.)
- [ ] Let a website use the camera and the microphone. The browser asks first, and macOS asks as well.
- [ ] Browser menus are dark and easy to read. The light theme works too (`about:addons` › **Themes**).
- [ ] Type special characters of your language. Copy and paste between Brizo and another app.
- [ ] Let the computer sleep and wake it up. Brizo goes on normally.
- [ ] Open the same 10 pages in Brizo and, after closing it, in Firefox. Wait 5 minutes and note the memory of
      each (Activity Monitor or Task Manager, all processes of the browser together).

## 6. Remove it

Delete the app or its folder. Brizo's data is in the folder named in section 3, and in
`~/Library/Caches/Brizo` (Mac) or `%LOCALAPPDATA%\Brizo` (Windows).

## Results

| | M1 Mac | Windows PC |
| --- | --- | --- |
| Date | | |
| Version of macOS or Windows | | |
| Link to the build | | |
| Section 2: starts | | |
| Section 3: identity | | |
| Section 4: protection | | |
| Section 5: everyday use | | |
| Memory with 10 pages, Brizo / Firefox | | |
| Problems | | |

For a problem, note what you did, what happened and what you expected, with a picture of the screen.
`about:support` › **Copy text to clipboard** has useful details. Look through them before you post them publicly.
