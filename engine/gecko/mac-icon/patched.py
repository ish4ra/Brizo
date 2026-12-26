"""patched.py <out.mm> <patch> <source>: the code of patch 0009, taken out of the patched Firefox file, for a library."""
import os, subprocess, sys, tempfile
out, patch, source = sys.argv[1:]
with tempfile.TemporaryDirectory() as d:
    name = "widget/cocoa/nsMacDockSupport.mm"
    os.makedirs(os.path.join(d, "widget/cocoa"))
    text = open(source).read()
    open(os.path.join(d, name), "w").write(text)
    subprocess.run(["git", "apply", "--include=" + name, os.path.abspath(patch)], cwd=d, check=True)
    text = open(os.path.join(d, name)).read()
show = text[text.index("void BrizoShowIcon() {"):text.index("@interface MOZDockTileView")]
a = text.index('extern "C" {\n// Private CFURL'); b = text.index("nsresult nsMacDockSupport::GetIsAppInDock")
branch = text[text.index("  } else if (mDockTileWrapperView &&"):]
assert "BrizoShowIcon();" in branch[:branch.index("return NS_OK")]
open(out, "w").write('#import <Cocoa/Cocoa.h>\n#include <CommonCrypto/CommonDigest.h>\n#include <signal.h>\n#include <sys/xattr.h>\n#define MOZ_RUNINIT\n' + show + text[a:b])
