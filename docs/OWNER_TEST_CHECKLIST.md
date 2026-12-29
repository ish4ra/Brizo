# Test checklist for Brizo v0.1

For the project owner, on the **M1 Mac** and the **Windows PC**. GitHub's checks have already started each
build, opened websites and read its settings. They can't judge what a person sees and hears, or what
macOS and Windows do with a downloaded app. **No platform counts as supported before this list was
completed on a real device.**

> These builds are for testing only. They are based on Firefox 161.0.1, which lacks Mozilla's newest
> security fixes. Don't use them for banking or important accounts.

There are two kinds of builds. A **test build** comes from GitHub Actions and never updates itself. A **Beta** comes
from the project's Releases page and does.

> **You have `0.1.0-beta.2`, and `0.1.0-beta.3` is out?** Don't download it. Start with [section 6](#6-updates-only-a-beta):
> the update inside the browser is the most important test of this version. Then go on with section 7, which is new, and with
> section 3.

## 1. Download

**A Beta:** open [Releases](https://github.com/ish4ra/Brizo/releases), and download the `.dmg` (M1 Mac) or the `.zip`
(Windows PC) of the newest pre-release, and `SHA256SUMS.txt`. The `.mar` files are for the updater. Go on with step 3.

**A test build:**
1. Open the build's page on GitHub (**Actions**), signed in. Continue only if it has a green check mark.
2. Under **Artifacts**, download the package. GitHub keeps it for 30 days.

   | Device | Artifact |
   | --- | --- |
   | M1 Mac | `brizo-<version>-gecko161.0.1-macos-arm64` |
   | Windows PC | `brizo-<version>-gecko161.0.1-windows-x64` |

   If the name ends in `-DIAGNOSTIC-security-unverified`, or says `gecko161.0-` without the last `.1`, don't use it:
   GitHub's checks have refused that build.

**Both:**

3. Check that the download is complete, in the folder with the package and `SHA256SUMS.txt`:

   Mac (Terminal). It has to say `OK` for the `.dmg`. For a Beta it also names files that you did not download:

   ```bash
   shasum -a 256 -c SHA256SUMS.txt
   ```

   Windows (PowerShell). The long number has to match the one in `SHA256SUMS.txt`:

   ```powershell
   Get-FileHash .\brizo-*-windows-x64.zip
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

- [ ] The Dock or taskbar, the menus and the About window say **Brizo**, not Firefox or Nightly. The icon is only the
      sailboat, with nothing behind it.
- [ ] Mac with macOS 26 or newer: that is true while Brizo runs, in the Dock and with Cmd+Tab. While it is closed, macOS
      itself puts the boat on a light grey plate, and only an app with a paid Apple certificate can change that. (By
      hand: open the app's **Get Info** window in the Finder and paste a picture onto the small icon at the top left.)
- [ ] No fox and no Firefox logo on any page: New Tab, Settings, `about:addons`, a private window, a wrong
      address.
- [ ] No four-pointed star anywhere. **Settings › AI controls** has a sign with three sliders, on the left and above the
      page.
- [ ] The About window shows the version of the download, and `161.0.1`. A test build says `(test build)` and offers no
      update. A Beta says that it is on the **beta** update channel.
- [ ] The window is dark slate, also behind the tabs: no colour of the wallpaper shines through. Everything that is
      selected or active is blue, not purple, brown or orange. There is no empty bookmarks toolbar.
- [ ] No welcome tour, and no question about the default browser.
- [ ] Firefox and Brizo can run at the same time. Firefox still has its own bookmarks and settings.
- [ ] `about:support` › **Profile Folder** opens a folder below
      `~/Library/Application Support/Brizo` (Mac) or `%APPDATA%\Brizo\Brizo` (Windows).

## 4. Protection

- [ ] `about:support`: **Fission Windows** says *Enabled by default*. **Enterprise Policies** says *Inactive*.
      Under **Sandbox**, both levels of the content process are 3 (Mac) or 9 (Windows).
- [ ] `about:config`: `xpinstall.signatures.required` is `true`. `toolkit.telemetry.enabled` and
      `datareporting.healthreport.uploadEnabled` are `false` and locked.
- [ ] **Settings** no longer says "Your browser is being managed by your organization", on no page.
      **Settings › Privacy and security** shows **Strict**.
- [ ] `https://expired.badssl.com` shows a warning instead of the page. `https://example.com` opens normally.
- [ ] After a minute, `about:addons` lists **uBlock Origin**, switched on. A page with many ads shows few or
      none, and the number on uBlock Origin's button grows. (After an update from `0.1.0-beta.1` it is the same
      uBlock Origin as before, with your settings.)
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

## 6. Updates (only a Beta)

- [ ] **Help › Check for Updates** (also in the menu ☰ › **Help**) says that Brizo is up to date.
- [ ] When the next Beta is out, start the older one and choose **Check for Updates**. It finds the new version, loads it
      and offers to restart. After the restart, the About window shows the new version. Bookmarks, settings, open tabs
      and uBlock Origin are still there.
- [ ] After the update to `0.1.0-beta.3`: restart Brizo once more, wait a minute, and choose **Check for Updates** again. It
      says that Brizo is up to date, and loads nothing. (`0.1.0-beta.2` found itself again after every restart on a Mac.)
- [ ] Mac: about five seconds after the first start of `0.1.0-beta.3`, the Dock disappears and comes back, once. The dark
      box is gone from then on, also after Brizo was closed, and the rest of the Dock is as before. It does not happen again
      at the next start.
- [ ] Mac: the icon has nothing behind the boat while Brizo runs, also after a download has finished.
- [ ] Mac: the updated app also starts from **Applications**, without a new warning. macOS may say that Brizo was
      prevented from changing apps, because the project has no Apple certificate. Then allow Brizo under **System
      Settings › Privacy & Security › App Management** and try again. Write down whether that happened, and whether
      macOS asks again for the camera or the microphone.
- [ ] Windows: the update needs no administrator, and Windows shows no new warning.
- [ ] **Settings › About Brizo** offers a choice between automatic and manual installation.
- [ ] Without internet, **Check for Updates** says that it failed, and Brizo goes on normally.
- [ ] Left open for a day, an older Beta finds the update by itself.

## 7. Brizo's own parts (`0.1.0-beta.3`)

**Media Grabber**

You don't have to install anything for it. If FFmpeg or yt-dlp are still there from `0.1.0-beta.2`, they can stay, but Brizo
doesn't need them any more.

- [ ] **YouTube first.** GitHub's computers can't open its videos, so nobody has tried it yet. Play a video, click the button of
      the Media Grabber, then a quality. Is the file in **Downloads**, with picture and sound, from beginning to end, and as
      sharp in the first seconds as later? Then try a longer video, one with an ad before it, a Short, and **Sound**.
- [ ] Facebook and Instagram, **signed in**: a reel, and a video that only your account can see. The video that you are
      watching is the first entry, and there is only one entry for it. The file has picture and sound.
- [ ] TikTok, X, and other websites that you use. Please note those where nothing is found, or where a file is wrong.
- [ ] The number on the button fits the list in the panel. It is gone on a page without media.
- [ ] An ordinary file, for example on Wikimedia Commons: a click saves it, and **Sound** saves only the sound.
- [ ] Pause a large download and continue it. Cancel another one: nothing of it stays in **Downloads**.
- [ ] A streaming service that you pay for: the panel says that the video is protected, and offers nothing to save.
- [ ] A private window has a list of its own. It is gone after the window is closed.
- [ ] **Settings › Media Grabber** asks for no other program. **Show the Media Grabber in the toolbar** switches it off and on
      again.

Save only what you are allowed to save.

**PIN lock**
- [ ] **Settings › Privacy and security › PIN lock › Set a PIN.** It wants the PIN twice, and refuses two different ones.
      **If you forget your PIN** opens a page that explains what to do.
- [ ] Open three windows: one normal, one in full screen, one minimized. Then lock Brizo with **Cmd+Shift+L** (Mac) or
      **Ctrl+Shift+L** (Windows). Only the lock window is left, also in Mission Control, in the menu of the Dock's icon, and
      with Cmd+Tab or Alt+Tab. After the right PIN, all three are as before.
- [ ] Mac: at the lock window, **Cmd+,** and **Cmd+N** do nothing. **Cmd+Q** ends Brizo.
- [ ] Close Brizo and start it again. It asks for the PIN before you see any page or tab.
- [ ] While it is locked, click a link in another program, for example in a mail. The page only opens after the PIN.
- [ ] Close the lock window with its button. Brizo ends, and nothing else could be seen.
- [ ] Enter five wrong PINs. The lock window counts down 30 seconds, and starts again from 30 if you start Brizo again.
- [ ] **Lock automatically › After 5 minutes** works, but not while a video plays.
- [ ] **Use another profile** on the lock window opens another one, without the PIN of the first.
- [ ] **Change PIN** and **Turn off PIN lock** ask for the current PIN. After turning it off, Brizo starts without a question.

**Support Brizo**
- [ ] **Settings › Support Brizo** looks good in the dark and in the light theme, and its icons are sharp. The four cards open
      GitHub, GitHub Sponsors, Patreon and Ko-fi.
- [ ] No pop-up and no page asks for money by itself.

**Chrome extensions**
- [ ] **Add-ons and themes › Chrome extensions** opens the page. Paste the store's link of uBlock Origin: the page finds
      the Firefox edition and says that it is installed.
- [ ] Paste the link of an extension that you know. If there is a Firefox edition, **Add to Brizo** installs it, after the
      browser's usual question.
- [ ] **Show extensions of my other browsers** lists those of Chrome or Edge on this computer. Choose one without a Firefox
      edition. Is the report right about what works? Please note the names: these are the first tests with extensions from
      Google's store.
- [ ] **Save as .xpi…**, then try the file with **Open the page for temporary add-ons**. It is gone after a restart.
- [ ] On the page of an extension in the Chrome Web Store, the address bar shows the button **Check this extension for
      Brizo**.

## 8. Remove it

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
| Section 6: updates | | |
| Section 7: Brizo's own parts | | |
| Memory with 10 pages, Brizo / Firefox | | |
| Problems | | |

For a problem, note what you did, what happened and what you expected, with a picture of the screen.
`about:support` › **Copy text to clipboard** has useful details. Look through them before you post them publicly.
