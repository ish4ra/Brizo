# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.

## Settings: the ways to support the project

pane-support-title = Support { -brand-short-name }
    .title = { pane-support-title }

support-header =
    .heading = Support { -brand-short-name }

support-thanks = Thank you for using { -brand-short-name }
support-voluntary = { -brand-short-name } is free and open source. It has no paid features, and no pop-ups that ask for money. If you like it, there are four ways to help.

support-github-star = Star { -brand-short-name } on GitHub
support-github-star-details = Free for you, and a great help: stars make it easier for others to find the project.
support-open-github = Open GitHub

support-funds =
    .label = Fund the development
    .description = Once or every month, whatever suits you.
support-github-sponsors = GitHub Sponsors
support-github-sponsors-details = Sponsor { -brand-short-name } with your GitHub account.
support-open-sponsors = Sponsor
support-patreon = Patreon
support-patreon-details = Support { -brand-short-name } every month as a patron.
support-open-patreon = Join
support-kofi = Ko-fi
support-kofi-details = A small thank-you, whenever you like.
support-open-kofi = Buy a coffee

## The Media Grabber: its button in the toolbar, and its panel

# Variables:
#   $count (number) - videos, sounds and other files that the page offers
media-grabber-button =
    .label = Media Grabber
    .tooltiptext =
        { $count ->
            [0] Save media from this page
            [one] Save media from this page ({ $count } found)
           *[other] Save media from this page ({ $count } found)
        }
media-title = Media on this page
media-settings =
    .tooltiptext = Media Grabber settings
media-empty = Nothing found yet
media-empty-hint = Play a video or a sound, and it appears here.
# What the page has loaded in advance, such as the next videos of a list
# Variables:
#   $count (number) - videos and sounds
media-more =
    { $count ->
        [one] { $count } more on this page
       *[other] { $count } more on this page
    }
# Variables:
#   $count (number) - pictures on the page
media-images =
    { $count ->
        [one] { $count } image
       *[other] { $count } images
    }
media-downloads = Other downloads
media-rights = Save only what you are allowed to save. Protected media (DRM) can’t be saved.

media-kind-video = Video
media-kind-audio = Sound
media-kind-archive = Archive
media-kind-page = Video found by yt-dlp
media-playing = Playing now
media-live = Live. It can be saved when it has ended.
# Variables:
#   $system (string) - name of the protection, such as Widevine
media-protected = Protected with { $system }. It can’t be saved.

# The names of files, if neither the page nor the server has a good one
# Variables:
#   $site (string) - the website, such as example.com
media-name-video = Video from { $site }
media-name-audio = Sound from { $site }
media-name-archive = Archive from { $site }
media-name-image = Image from { $site }

# Buttons in the panel. Each of them saves the video in one quality, such as 1080p.
media-save = Save
media-choice-sound = Sound
# Variables:
#   $quality (string) - such as 1080p
media-save-quality =
    .title = Save the video in { $quality }
media-save-file =
    .title = Save the file
media-save-sound =
    .title = Save only the sound
# Variables:
#   $name (string) - of the image, and its size
media-save-image =
    .title = Save { $name }
media-more-qualities =
    .title = Show all qualities
media-language =
    .tooltiptext = Language of the sound
media-language-usual =
    .label = Usual language

media-search = Look
media-search-title =
    .title = Look for the video of this page
media-search-details = Something missing? yt-dlp can look for the video of this page.

media-pause =
    .tooltiptext = Pause
media-resume =
    .tooltiptext = Continue
media-retry =
    .tooltiptext = Try again
media-show-file =
    .tooltiptext = Show in folder
media-cancel =
    .tooltiptext = Cancel
media-remove =
    .tooltiptext = Remove from this list

media-paused = Paused
# Variables:
#   $size (string) - such as 12.3 MB
media-saved = Saved, { $size }
media-step-starting = Starting…
media-step-queued = Waiting for other downloads
media-step-merging = Putting picture and sound together

media-error-failed = The download has failed.
media-error-load = The website didn’t answer.
# Variables:
#   $status (number) - the website's answer, such as 403
media-error-refused = The website refused the download ({ $status }).
media-error-ranges = The website only sends the whole file.
media-error-web-page = The website sent a page instead of the file.
media-error-protected = It is protected (DRM) and can’t be saved.
media-error-live = It is live. Save it when it has ended.
media-error-damaged = The website sent something damaged.
media-error-no-audio = This video has no sound.
media-error-no-video = Only the sound of this video arrived, not its pictures.
media-error-unsupported = { -brand-short-name } can’t save this kind of video yet.
media-error-playback = The player of the page doesn’t go on. Play the video in the page, and try again.
media-error-proxy = yt-dlp can’t use your proxy, so { -brand-short-name } doesn’t start it.
media-error-helper-ended = yt-dlp has ended unexpectedly.
media-error-no-python = Python 3.12 or newer is missing.
# Variables:
#   $message (string) - a sentence of yt-dlp, in English
media-error-message = { $message }
media-error-manifest-damaged = The list of its pieces is damaged.
media-error-manifest-variables = { -brand-short-name } can’t save this kind of video yet.
media-error-manifest-too-large = The list of its pieces is too long.
media-error-manifest-parts = { -brand-short-name } can’t save this kind of video yet.
media-error-manifest-too-many = This page has too many videos.

## Settings: the Media Grabber

pane-grabber-title = Media Grabber
    .title = { pane-grabber-title }
grabber-header =
    .heading = Media Grabber

grabber-main =
    .label = Save media from pages
    .description = Play a video or a sound on a page, click the button in the toolbar, and choose a quality. There is nothing else to install.
grabber-enabled =
    .label = Show the Media Grabber in the toolbar

grabber-facts =
    .label = Good to know
grabber-fact-session =
    .label = Your accounts stay in { -brand-short-name }
    .description = It saves videos that you can watch with your account, and gives your sign-ins to no other program.
grabber-fact-lists =
    .label = Nothing leaves this computer
    .description = { -brand-short-name } notices media while a page loads them. The list disappears with the page.
grabber-fact-drm =
    .label = Protected media stay protected
    .description = Films and music with DRM, such as those of streaming services, can’t be saved.

grabber-extra =
    .label = yt-dlp
    .description = This program is on your computer. It isn’t needed, but it can look for the video of a page when { -brand-short-name } finds nothing.
grabber-program-yt-dlp =
    .label = yt-dlp
    .description = Websites change, so keep it up to date.
grabber-installed = Installed

## The PIN lock: the window that asks for the PIN

lock-window = { -brand-short-name }
# For people who have given their profile no name
lock-default-profile = Default profile
lock-enter-pin = Enter your PIN to open { -brand-short-name }
lock-unlock =
    .title = Unlock
    .aria-label = Unlock
# Variables:
#   $tries (number) - wrong PINs that are left before somebody has to wait
lock-wrong =
    { $tries ->
        [one] Wrong PIN. After one more, you have to wait.
       *[other] Wrong PIN. Please try again.
    }
# Variables:
#   $time (string) - minutes and seconds, such as 0:29
lock-wait = Too many wrong PINs. You can try again in { $time }.
lock-damaged = The file of this lock is damaged, so no PIN can open the profile.
lock-forgot = Forgot your PIN?
# Below this text is the address of a page that says more.
lock-forgot-text = Nobody can look up or reset your PIN, and no other PIN opens this profile. You can go on with another profile, or remove the lock if you can open the files of this computer. Read how:
lock-other-profile = Use another profile

## The PIN lock: menus

lock-menu-item =
    .label = Lock { -brand-short-name }
    .accesskey = L
lock-app-menu-item =
    .label = Lock { -brand-short-name }

## Settings, "Privacy and security": the PIN lock

pin-lock-group =
    .label = PIN lock
    .description = Keeps other people at this computer out of this profile. Disk encryption and a Primary Password protect the files themselves.
pin-lock-none =
    .label = This profile has no PIN
    .description = Everybody at this computer can open it.
pin-lock-set = Set a PIN
# Variables:
#   $keys (string) - the keyboard shortcut, such as Ctrl+Shift+L
pin-lock-on =
    .label = PIN lock is on
    .description = { -brand-short-name } asks for your PIN when it starts, and after you have locked it ({ $keys }).
pin-lock-now = Lock now
pin-lock-change =
    .label = Change PIN
pin-lock-remove =
    .label = Turn off PIN lock
pin-lock-idle =
    .label = Lock automatically
    .description = When nobody has used this computer for a while. A video that plays keeps the profile open.
pin-lock-idle-never =
    .label = Never
# Variables:
#   $minutes (number) - 5, 15 or 30
pin-lock-idle-minutes =
    .label = After { $minutes } minutes
pin-lock-forgot =
    .label = If you forget your PIN
    .description = Nobody can look it up or reset it. Read what you can do then.

pin-dialog-set-window =
    .title = Set a PIN
pin-dialog-set =
    .label = Set PIN
pin-dialog-change-window =
    .title = Change PIN
pin-dialog-change =
    .label = Change PIN
pin-dialog-remove-window =
    .title = Turn off PIN lock
pin-dialog-remove =
    .label = Turn off
pin-dialog-current =
    .label = Current PIN
pin-dialog-new =
    .label = New PIN
    .description = 4 to 8 digits
pin-dialog-repeat =
    .label = Repeat the new PIN
pin-dialog-different = The two PINs are not the same.
pin-dialog-easy = This PIN is easy to guess.
pin-dialog-failed = The PIN could not be saved. Please check whether your disk is full.
pin-dialog-warning = Remember this PIN well. Nobody can look it up or reset it, and there is no other PIN that opens the profile.

## Extensions for Chrome: about:chrome-extensions

bridge-title = Chrome extensions
# The link in the add-ons manager
bridge-menu =
    .title = { bridge-title }
# The button in the address bar on a page of the Chrome Web Store
bridge-check = Check this extension for { -brand-short-name }
bridge-header =
    .heading = Chrome extensions
    .description = Find the Firefox edition of an extension, or see what the Chrome version would do in { -brand-short-name }.

bridge-link =
    .label = Link from the Chrome Web Store, or the extension’s ID
    .placeholder = https://chromewebstore.google.com/detail/…
bridge-search =
    .label = Check
bridge-no-id =
    .message = This is neither a link to an extension in the Chrome Web Store nor an ID.
bridge-open =
    .label = Open a .crx file…
bridge-open-title = Open an extension package from Chrome
bridge-show-installed =
    .label = Show extensions of my other browsers

bridge-installed = Installed in other browsers on this computer
bridge-installed-searching = Looking for other browsers on this computer…
bridge-installed-none =
    .message = There is no other browser with extensions on this computer.

bridge-edition = There is a Firefox edition
bridge-edition-why = It also works in { -brand-short-name }. Take this one: Mozilla has signed it, and it gets updates.
bridge-edition-searching = Looking for a Firefox edition…
bridge-edition-failed =
    .message = Mozilla’s list of Firefox editions can’t be loaded.
bridge-edition-none =
    .message = Mozilla’s list has no Firefox edition of this extension. Another add-on may do the same.
# Variables:
#   $author (string) - who made the add-on
bridge-edition-author = by { $author }
# Variables:
#   $rating (number) - the average rating, from 1 to 5
#   $count (number) - reviews
bridge-edition-rating =
    { $count ->
        [one] Rated { NUMBER($rating, maximumFractionDigits: 1) } of 5 ({ $count } review)
       *[other] Rated { NUMBER($rating, maximumFractionDigits: 1) } of 5 ({ $count } reviews)
    }
bridge-edition-add =
    .label = Add to { -brand-short-name }
bridge-edition-added = Installed
bridge-edition-manage =
    .label = Manage
bridge-edition-details = More about it on addons.mozilla.org
bridge-similar =
    .label = Search for similar add-ons
bridge-retry =
    .label = Try again

bridge-no-package = To see what the Chrome version would do, open its .crx file. { -brand-short-name } doesn’t load packages from Google’s store.
bridge-checking = Checking the extension…
# Variables:
#   $reason (string) - a sentence
bridge-error =
    .heading = This package can’t be used
    .message = { $reason }
bridge-error-unreadable =
    .message = This file can’t be read.
bridge-report = What the Chrome version would do
# Variables:
#   $browser (string) - such as Chrome
bridge-report-copy = from { $browser } on this computer
# Variables:
#   $score (number) - from 0 to 100
bridge-estimate = { $score } of 100 points. This is an estimate from the extension’s files. Nobody has tried it.
bridge-verdict-works =
    .heading = It will probably work
    .message = { bridge-estimate }
bridge-verdict-partly =
    .heading = It will only work in part
    .message = { bridge-estimate }
bridge-verdict-fails =
    .heading = It will probably not work
    .message = { bridge-estimate }
bridge-support-unsupported = Doesn’t work
bridge-support-shimmable = Doesn’t work yet, but { -brand-short-name } could learn it
bridge-support-caveat = Works differently
bridge-support-native = Works as in Chrome
bridge-copy =
    .label = Copy report
bridge-copied =
    .label = Copied

bridge-convert =
    .heading = Convert it to an add-on
bridge-convert-signed = { -brand-short-name } only installs add-ons that Mozilla has signed. This protects you from harmful ones, and nobody can switch it off. The converted package isn’t signed, so you can’t simply install it. This is what you can do with it:
bridge-convert-try = Try it until you close { -brand-short-name }. Do this only if you trust the extension, because it gets all its permissions at once.
bridge-temporary = Open the page for temporary add-ons
bridge-convert-sign = Let Mozilla sign it for free, if it’s your own extension or its licence allows it.
bridge-developers = Open Mozilla’s Developer Hub
bridge-convert-ask = Ask the developer for a Firefox edition. This helps everybody.
bridge-save =
    .label = Save as .xpi…
bridge-save-title = Save the converted add-on
# Variables:
#   $file (string) - the name of the file
bridge-saved =
    .message = Saved as { $file }
bridge-save-failed =
    .message = The file can’t be saved there.
bridge-show-file =
    .label = Show in folder
