"""progress.py <done> <total>: the progress of a download in the Dock of the running Brizo."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import smoke_test
m = smoke_test.Marionette(2828)
m.cmd("WebDriver:NewSession")
m.cmd("Marionette:SetContext", {"value": "chrome"})
m.chrome_js("""const [done, total] = arguments;
const dock = Cc["@mozilla.org/widget/macdocksupport;1"].getService(Ci.nsITaskbarProgress);
dock.setProgressState(total ? Ci.nsITaskbarProgress.STATE_NORMAL : Ci.nsITaskbarProgress.STATE_NO_PROGRESS, done, total);""",
            [int(sys.argv[1]), int(sys.argv[2])])
m.cmd("WebDriver:DeleteSession")
