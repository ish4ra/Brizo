// ---------------------------------------------------------------------------------------------
// Brizo defaults (engine/gecko/prefs/brizo-defaults.js in the Brizo repository).
//
// These are default values: every one of them can be changed in Settings or about:config, and a
// user's own choice always wins. Settings that must hold on every start are in
// engine/gecko/policies/policies.json instead.
//
// Never set anything here that weakens the sandbox, site isolation, certificate checks or
// add-on signature checks. engine/gecko/tests/test_defaults.py enforces that.
// ---------------------------------------------------------------------------------------------

// Telemetry: nothing is collected for upload, and nothing is sent.
pref("datareporting.policy.dataSubmissionEnabled", false);
pref("datareporting.healthreport.uploadEnabled", false);
pref("datareporting.usage.uploadEnabled", false);
pref("toolkit.telemetry.enabled", false);
pref("toolkit.telemetry.unified", false);
pref("toolkit.telemetry.archive.enabled", false);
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
pref("extensions.systemAddon.update.enabled", false);
pref("media.gmp-manager.url", "");

// Builds that Mozilla did not make itself start with developer settings: Browser Toolbox and remote
// debugging allowed, and messages from web pages and from the browser's own code written to the
// terminal. These are the values of a downloaded Firefox.
pref("devtools.chrome.enabled", false);
pref("devtools.debugger.remote-enabled", false);
pref("devtools.console.stdout.chrome", false);
pref("browser.dom.window.dump.enabled", false);

// Studies and remote experiments.
pref("app.normandy.enabled", false);
pref("app.shield.optoutstudies.enabled", false);
pref("nimbus.rollouts.enabled", false);

// Sponsored content and recommendations. The new tab page starts without shortcut tiles: Firefox
// loads its default ones, some of them promotions, from Mozilla's servers.
pref("browser.topsites.contile.enabled", false);
pref("browser.topsites.useRemoteSetting", false);
pref("browser.newtabpage.activity-stream.default.sites", "");
pref("browser.discovery.enabled", false);
pref("extensions.htmlaboutaddons.recommendations.enabled", false);
pref("extensions.getAddons.showPane", false);

// Mozilla account, VPN and product promotions. Sync works again after setting
// identity.fxaccounts.enabled to true in about:config.
pref("identity.fxaccounts.enabled", false);
pref("browser.vpn_promo.enabled", false);
pref("browser.promo.pin.enabled", false);
pref("browser.promo.relay.enabled", false);
pref("browser.contentblocking.report.show_mobile_app", false);
pref("browser.contentblocking.report.hide_vpn_banner", true);
pref("browser.contentblocking.report.lockwise.enabled", false);

// Windows: Firefox offers its old logos and its mascot as app icons in Settings.
pref("browser.shell.customIcon.enabled", false);

// First start: no welcome tour and no question about the default browser.
pref("browser.aboutwelcome.enabled", false);
pref("browser.shell.checkDefaultBrowser", false);

// Windows: Firefox's uninstaller leaves a note in the registry for the next Firefox. Without this
// line Brizo would read and delete it. The prompt itself suggests to reset the browser.
pref("browser.disableResetPrompt", true);

// Privacy: send the Global Privacy Control signal. Strict tracking protection cannot be switched
// on with a default value; patches/0001-default-to-strict-tracking-protection.patch does it.
pref("privacy.globalprivacycontrol.enabled", true);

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
