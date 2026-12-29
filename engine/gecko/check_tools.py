"""What the checks in the running browser have in common (feature_checks.py, media_checks.py, lock_checks.py)."""
import socketserver
import threading

TOOLS = """
  const load = address => ChromeUtils.importESModule(address);
  const OWN = "moz-src:///browser/components/additions/";
  const sleep = ms => new Promise(done => setTimeout(done, ms));
  // The first value of get() that counts as true, or the last one when the time is up.
  const until = async (get, seconds = 20) => {
    for (const end = Date.now() + 1000 * seconds; ; await sleep(100)) {
      const value = await get();
      if (value || Date.now() > end) {
        return value;
      }
    }
  };
  const openTab = address => {
    const triggeringPrincipal = Services.scriptSecurityManager.getSystemPrincipal();
    gBrowser.selectedTab = gBrowser.addTab(address, {triggeringPrincipal});
  };
  const closeTabs = () => gBrowser.removeAllTabsBut(gBrowser.addTab("about:blank", {
    triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal(),
  }), {animate: false, skipWarnAboutClosingTabs: true, skipPermitUnload: true});
  const page = () => gBrowser.selectedBrowser.contentDocument;
  const shown = (parent, selector) => [...(parent?.querySelectorAll(selector) ?? [])].filter(e => e.checkVisibility());
  const words = element => element.textContent.trim().replace(/\\s+/g, " ");
  // A new element gets its text a moment later, when the browser draws the next picture. This waits for all of them.
  const textsOf = element => element.ownerDocument.l10n.translateFragment(element);
"""


def script(body):
    """For Marionette.chrome_js(): `body` is JavaScript that may use `await` and the names above."""
    return f"{TOOLS} return (async () => {{ {body} }})();"


class Server(socketserver.ThreadingTCPServer):
    """A small website on this computer: `with Server(handler) as site`.
    Python's own HTTPServer also asks the network for its name. On a Mac, the answer can take half a minute."""
    daemon_threads = True
    block_on_close = False

    def __init__(self, handler):
        super().__init__(("127.0.0.1", 0), handler)
        self.port = self.server_address[1]
        self.address = f"http://127.0.0.1:{self.port}"

    def handle_error(self, request, client_address):
        pass  # The browser may leave whenever it wants.

    def __enter__(self):
        threading.Thread(target=self.serve_forever, args=(0.05,), daemon=True).start()
        return self

    def __exit__(self, *_):
        self.shutdown()
        self.server_close()
