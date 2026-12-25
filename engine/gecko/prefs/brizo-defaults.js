// ---------------------------------------------------------------------------------------------
// Brizo defaults (engine/gecko/prefs/brizo-defaults.js in the Brizo repository).
//
// These are Brizo's own default values. They used to be an administrator's policies.json, and Firefox
// then told every user that "your organization" manages the browser. Defaults say nothing like that,
// and the policies of a real organization still work and still show that notice.
//
// A user's own choice in Settings or about:config always wins, except for the values marked `locked`:
// they keep Mozilla from collecting data and from changing Brizo from outside.
//
// Never set anything here that weakens the sandbox, site isolation, certificate checks or
// add-on signature checks. engine/gecko/tests/test_defaults.py enforces that.
// ---------------------------------------------------------------------------------------------

// Telemetry: nothing is collected for upload, and nothing is sent.
pref("datareporting.policy.dataSubmissionEnabled", false, locked);
pref("datareporting.healthreport.uploadEnabled", false, locked);
pref("datareporting.usage.uploadEnabled", false, locked);
pref("toolkit.telemetry.enabled", false);
pref("toolkit.telemetry.unified", false);
pref("toolkit.telemetry.archive.enabled", false, locked);
pref("toolkit.telemetry.newProfilePing.enabled", false);
pref("toolkit.telemetry.firstShutdownPing.enabled", false);
pref("toolkit.telemetry.shutdownPingSender.enabled", false);
pref("toolkit.telemetry.bhrPing.enabled", false);
pref("toolkit.telemetry.user_characteristics_ping.opt-out", true);
pref("browser.newtabpage.activity-stream.telemetry.privatePing.enabled", false);

// Every day, Firefox asks Mozilla's update server for newer versions of its built-in add-ons and of
// two media plug-ins, and tells it the version, the build and the system. Brizo never asks it.
// Built-in add-ons come with the next version of Brizo. For the plug-ins, Firefox then uses the list
// that it carries itself, with the addresses of their makers and checksums.
pref("extensions.systemAddon.update.enabled", false, locked);
pref("media.gmp-manager.url", "");

// Builds that Mozilla did not make itself start with developer settings: Browser Toolbox and remote
// debugging allowed, and messages from web pages and from the browser's own code written to the
// terminal. These are the values of a downloaded Firefox.
pref("devtools.chrome.enabled", false);
pref("devtools.debugger.remote-enabled", false);
pref("devtools.console.stdout.chrome", false);
pref("browser.dom.window.dump.enabled", false);

// Studies and remote experiments: ways for Mozilla to change a running browser.
pref("app.normandy.enabled", false, locked);
pref("app.shield.optoutstudies.enabled", false, locked);
pref("nimbus.rollouts.enabled", false, locked);

// Sponsored content and recommendations. The new tab page starts without shortcut tiles: Firefox
// loads its default ones, some of them promotions, from Mozilla's servers.
pref("browser.topsites.contile.enabled", false);
pref("browser.topsites.useRemoteSetting", false);
pref("browser.newtabpage.activity-stream.default.sites", "");
pref("browser.newtabpage.activity-stream.showSponsored", false);
pref("browser.newtabpage.activity-stream.showSponsoredTopSites", false);
pref("browser.newtabpage.activity-stream.feeds.section.topstories", false);
pref("browser.newtabpage.activity-stream.feeds.section.highlights", false);
pref("browser.newtabpage.activity-stream.showWeather", false);
pref("browser.newtabpage.activity-stream.widgets.weather.enabled", false);
pref("browser.discovery.enabled", false);
pref("extensions.htmlaboutaddons.recommendations.enabled", false);
pref("extensions.getAddons.showPane", false);

// Suggestions of Mozilla's servers and its partners in the address bar. Two more switches for them depend
// on the country; patches/0007-do-not-switch-on-firefox-suggest-by-country.patch leaves those off.
pref("browser.urlbar.quicksuggest.online.enabled", false);

// The system that shows Mozilla's messages, tours and offers inside the browser. "null" means that a
// source of messages does not exist, so the browser does not ask Mozilla's servers for any either.
pref("browser.newtabpage.activity-stream.asrouter.providers.cfr", "null");
pref("browser.newtabpage.activity-stream.asrouter.providers.message-groups", "null");
pref("browser.newtabpage.activity-stream.asrouter.providers.messaging-experiments", "null");
pref("browser.newtabpage.activity-stream.asrouter.providers.onboarding", "null");
pref("browser.newtabpage.activity-stream.asrouter.userprefs.cfr.addons", false);
pref("browser.newtabpage.activity-stream.asrouter.userprefs.cfr.features", false);
pref("browser.preferences.moreFromMozilla", false);

// Mozilla account, VPN and product promotions. Sync works again after setting
// identity.fxaccounts.enabled to true in about:config.
pref("identity.fxaccounts.enabled", false);
pref("browser.vpn_promo.enabled", false);
pref("browser.promo.pin.enabled", false);
pref("browser.promo.relay.enabled", false);
pref("browser.contentblocking.report.show_mobile_app", false);
pref("browser.contentblocking.report.hide_vpn_banner", true);
pref("browser.contentblocking.report.lockwise.enabled", false);
pref("browser.ipProtection.enabled", false, locked);

// Windows: Firefox offers its old logos and its mascot as app icons in Settings.
pref("browser.shell.customIcon.enabled", false);

// First start: no welcome tour and no question about the default browser.
pref("browser.aboutwelcome.enabled", false);
pref("startup.homepage_welcome_url", "");
pref("startup.homepage_override_url", "");
pref("browser.shell.checkDefaultBrowser", false);
pref("default-browser-agent.enabled", false);

// Windows: Firefox's uninstaller leaves a note in the registry for the next Firefox. Without this
// line Brizo would read and delete it. The prompt itself suggests to reset the browser.
pref("browser.disableResetPrompt", true);

// Privacy: send the Global Privacy Control signal. Strict tracking protection cannot be switched
// on with a default value; patches/0001-default-to-strict-tracking-protection.patch does it.
pref("privacy.globalprivacycontrol.enabled", true);

// Privacy: in some countries Firefox sends every address that you open to a DNS server of its choice.
// Brizo leaves the choice to you: Settings > Privacy and security > DNS over HTTPS.
pref("doh-rollout.disable-heuristics", true);

// Websites cannot ask for the devices on a serial port.
pref("dom.webserial.enabled", false);

// Memory: unload background tabs when the system runs low. The response mask is 0 in Firefox
// Release on macOS, which would leave tab unloading there without a trigger.
pref("browser.tabs.unloadOnLowMemory", true);
pref("browser.lowMemoryResponseMask", 3);

// Look: Firefox's default theme carries Brizo's colours (brizo_theme.py), and a new profile starts in
// its dark mode (patches/0006-start-new-profiles-in-dark-mode.patch). Websites are not recoloured, but
// sites that offer a dark version are told that dark is preferred; Settings > Appearance changes that.
// The window frame is always Brizo's: no wallpaper or accent colour of Windows shines through, and
// Linux does not mix in the colours of the desktop.
pref("widget.windows.mica", false);
pref("browser.theme.windows.accent-color-in-tabs.enabled", false);
pref("browser.theme.native-theme", false);

// The bookmarks toolbar stays hidden while there is nothing on it. Importing bookmarks shows it, and
// so do Ctrl+Shift+B and View > Toolbars.
pref("browser.toolbars.bookmarks.visibility", "never");
