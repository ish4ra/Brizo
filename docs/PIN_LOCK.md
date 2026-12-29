# PIN lock

A PIN of 4 to 8 digits keeps other people out of a Brizo profile. It is off until you set one, and every profile has its
own. New in `0.1.0-beta.3`.

- [Use it](#use-it)
- [You have forgotten your PIN](#you-have-forgotten-your-pin)
- [What it protects, and what not](#what-it-protects-and-what-not)
- [How it works](#how-it-works)

## Use it

**Settings › Privacy and security › PIN lock › Set a PIN.** From then on, Brizo asks for the PIN

- **when it starts.** Before the right PIN, no browser window opens, no tab comes back and no website loads;
- **after you have locked it:** with Ctrl+Shift+L (Cmd+Shift+L on a Mac), **Lock Brizo** in the File menu or in the menu ☰,
  or **Lock now** in Settings;
- **after 5, 15 or 30 minutes** without mouse or keyboard, if you choose that in Settings. A video that plays keeps the
  profile open.

While Brizo is locked, only the lock window can be seen. Tabs, downloads and music go on behind it. Links that you open in
other programs wait until you have entered the PIN. Notifications of websites don't appear, also not afterwards. Whoever
closes the lock window ends Brizo.

To change the PIN or to turn the lock off, you need the current PIN.

## You have forgotten your PIN

Nobody can look it up or reset it, and there is no second PIN that always works. You have two ways out:

**Go on with another profile.** On the lock window, choose **Use another profile**, then **Create a profile**. It starts
empty. The locked one stays as it is.

**Remove the lock.** You keep your bookmarks, passwords and tabs. For this, you need access to the files of your account on
the computer:

1. Close Brizo.
2. Open the folder with Brizo's profiles:

   | System | Folder |
   | --- | --- |
   | macOS | `~/Library/Application Support/Brizo/Profiles` (in the Finder: **Go › Go to Folder…**) |
   | Windows | `%APPDATA%\Brizo\Brizo\Profiles` (paste it into the address bar of the Explorer) |
   | Linux | `~/.config/brizo/brizo` |

3. Every profile has a folder in there, and the ones with a PIN have a file `pin-lock.json` in it. Delete this file, and
   nothing else.
4. Start Brizo. It opens without a question, and you can set a new PIN.

That this works is on purpose. Whoever can open these files could read them with another program as well, so a harder way
would protect nothing, and a forgotten number would cost you everything in the profile.

## What it protects, and what not

It is made for a computer that several people use: family, guests, somebody who sits down while you get a coffee. They can't
see your tabs, history, bookmarks, passwords or settings.

It does **not** protect the files of the profile. Somebody who can open them can delete the lock, or try all PINs with a
program of their own. A PIN has few digits, so that doesn't take long, however slow one try is. The same is true for people
who may start programs with options of their choice, for example to control the browser from another program. Against them,
these help:

- **an account on the computer for every person**, with a password of its own;
- **disk encryption:** FileVault on a Mac, BitLocker or device encryption on Windows;
- **a Primary Password** (**Settings › Privacy and security**): it encrypts your saved passwords.

Some things are outside the browser, so the lock can't cover them: files in your Downloads folder, and the name of the song
or video that the system itself shows next to its playback buttons.

## How it works

| | |
| --- | --- |
| **The PIN is not stored** | The file `pin-lock.json` has a random salt of 16 bytes and the result of PBKDF2 with SHA-256 over 1,000,000 rounds ([OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#pbkdf2) recommends 600,000). The browser's own cryptography computes it |
| **Wrong PINs** | Four are free. After the fifth, everybody has to wait 30 seconds, then 1, 5, 15 and 60 minutes, and 60 minutes after each further one. That counts for unlocking, changing and turning off together |
| **No way around waiting** | A try is written down as wrong before Brizo checks it, so ending the browser at the right moment doesn't help. A new start begins the waiting again. Changing the computer's clock changes nothing |
| **At the start** | Brizo asks before it opens its first window and before it reads the last session. It also switches off the empty window that Firefox shows on Windows while it loads, and the list of websites in the menu of the taskbar |
| **While it is locked** | The system takes all other windows from the screen, the taskbar and the list of programs to switch between. They get no keys and no clicks, and in the menus of a Mac, only **Quit** and the items to hide Brizo work. A window that opens meanwhile is hidden as well. On a Mac, the space of a window in full screen stays, but it is empty and black |
| **After the PIN** | The windows are back in their places and on their desktops, minimized, large or in full screen as before, and the same one is in front. A Mac may show the space of a window in full screen for a moment first. On Linux, a video that fills the screen goes back to its page |
| **Copies** | "Refresh Brizo", a copied profile and a backup keep the PIN |
| **A damaged file** | The profile stays locked, and the lock window says so. The way out is the same as for a forgotten PIN |
| **Without a screen** | A start with `--headless` ends at once with an error |

The code is in [`engine/gecko/additions/lock/`](../engine/gecko/additions/lock) and
[`engine/gecko/additions/content/lock/`](../engine/gecko/additions/content/lock). It is checked in three ways:

- [`tests/lock/`](../engine/gecko/tests/lock) goes through the rules for PINs, waiting, the file and the idle time.
- [`lock_checks.py`](../engine/gecko/lock_checks.py) uses the lock in a running browser: set a PIN, lock, try keys, clicks and
  links from other programs, enter wrong PINs, wait, unlock, change, turn off. It computes the content of the file once
  more with another program.
- [`lock_screen_check.py`](../engine/gecko/lock_screen_check.py) asks Linux, macOS and Windows which windows are really on the
  screen while Brizo is locked.

Found a way around it that isn't named here? Please report it [privately](../SECURITY.md).
