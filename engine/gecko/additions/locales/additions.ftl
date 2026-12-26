# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.

## Settings: the ways to support the project

pane-support-title = Support { -brand-short-name }
    .title = { pane-support-title }

support-header =
    .heading = Support { -brand-short-name }

donate-intro = { -brand-short-name } is free and open source. If you like it, you can support its development.
donate-voluntary = Support is voluntary. There are no paid features, and { -brand-short-name } never asks for money in a pop-up.

donate-links =
    .label = Ways to support

donate-patreon =
    .label = Patreon
    .description = Support { -brand-short-name } every month

donate-kofi =
    .label = Ko-fi
    .description = Buy the developer a coffee

donate-github =
    .label = GitHub Sponsors
    .description = Sponsor with your GitHub account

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
# Variables:
#   $count (number) - pictures on the page
media-images =
    { $count ->
        [one] { $count } image
       *[other] { $count } images
    }
media-downloads = Downloads
media-rights = Save only what you are allowed to save. Protected media (DRM) can’t be saved.

media-kind-hls = Video stream (HLS)
media-kind-dash = Video stream (DASH)
media-kind-video = Video
media-kind-audio = Sound
media-kind-archive = Archive
media-kind-image = Image
media-kind-page = Video found by yt-dlp
media-live = Live. It can be saved when it has ended.
# Variables:
#   $system (string) - name of the protection, such as Widevine
media-protected = Protected with { $system }. It can’t be saved.

media-quality = Quality
media-language = Language
media-choice-best =
    .label = Best quality
media-choice-sound =
    .label = Sound only
# In a list of languages: what plays without a choice, if its language is unknown
media-choice-default-sound =
    .label = Default sound

media-search-title = Something missing?
media-search-details = yt-dlp can look for the video of this page.
media-searching = Looking for a video…

media-save =
    .label = Save
media-search =
    .label = Look
media-set-up =
    .label = Set up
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
media-saved = Saved
media-step-queued = Waiting for other downloads
media-step-merging = Putting picture and sound together

media-error-failed = The download has failed.
media-error-load = The website didn’t answer.
# Variables:
#   $status (number) - the website's answer, such as 403
media-error-refused = The website refused the download ({ $status }).
media-error-web-page = The website sent a page instead of the file.
media-error-protected = It is protected (DRM) and can’t be saved.
media-error-proxy = The helper programs can’t use your proxy, so { -brand-short-name } doesn’t start them.
media-error-helper-ended = The helper program has ended unexpectedly.
media-error-no-python = Python 3.12 or newer is missing.
media-error-no-stream-tools = Streams need FFmpeg, aria2 and Python on this computer.
media-error-no-page-tools = This needs yt-dlp, FFmpeg and Python on this computer.
# Variables:
#   $message (string) - a sentence of the helper program, in English
media-error-message = { $message }
media-error-manifest-damaged = The list of its pieces is damaged.
media-error-manifest-variables = This kind of stream isn’t supported yet.
media-error-manifest-too-large = The list of its pieces is too long.
media-error-manifest-parts = This kind of stream isn’t supported yet.
media-error-manifest-too-many = This page has too many streams.

## Settings: the Media Grabber

pane-grabber-title = Media Grabber
    .title = { pane-grabber-title }
grabber-header =
    .heading = Media Grabber

grabber-main =
    .label = Save media from pages
    .description = { -brand-short-name } notices videos, sounds and other files while a page loads them. The lists stay on this computer, and disappear with the page.
grabber-enabled =
    .label = Show the Media Grabber in the toolbar
grabber-helpers =
    .label = Helper programs
    .description = { -brand-short-name } saves ordinary files by itself. For streams, and for videos that only yt-dlp finds, it uses these free programs, which you install yourself.

grabber-program-yt-dlp =
    .label = yt-dlp
    .description = Finds the video of a page. Websites change, so keep it up to date.
grabber-program-ffmpeg =
    .label = FFmpeg
    .description = Puts picture and sound together
grabber-program-aria2c =
    .label = aria2
    .description = Loads the pieces of a stream
grabber-program-python =
    .label = Python 3.12 or newer
    .description = Runs the part of { -brand-short-name } that directs the others

grabber-checking = Checking…
grabber-installed = Installed
grabber-missing = Missing

grabber-install-macosx = To install what is missing, get Homebrew from brew.sh, and enter this in the Terminal:
grabber-install-win = To install what is missing, enter this in the Terminal:
grabber-install-linux = To install what is missing, enter this in a terminal:
grabber-update-macosx = To update yt-dlp, if it came from Homebrew, enter this in the Terminal:
grabber-update-win = To update yt-dlp, if it came from winget, enter this in the Terminal:
grabber-copy =
    .label = Copy
grabber-check =
    .label = Check again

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
