"""syntax.py <out.mm> <patch> <folder with the two Firefox files>: the changed functions with small stand-ins for the rest."""
import os, shutil, subprocess, sys, tempfile
out, patch, source = sys.argv[1:]
names = ("toolkit/xre/MacApplicationDelegate.mm", "widget/cocoa/nsMacDockSupport.mm")
with tempfile.TemporaryDirectory() as d:
    for name in names:
        os.makedirs(os.path.join(d, os.path.dirname(name)))
        shutil.copy(os.path.join(source, os.path.basename(name)), os.path.join(d, name))
    subprocess.run(["git", "apply", os.path.abspath(patch)], cwd=d, check=True)
    delegate, dock = (open(os.path.join(d, name)).read() for name in names)
cut = lambda t, a, b: t[t.index(a):t.index(b, t.index(a))]
open(out, "w").write("""#include "patched.mm"
struct gfxPlatform { static bool IsHeadless() { return false; } };
#define LOG_STARTUP_RUN_LOOP_EVENT(...)
static bool sHasFinishedLaunching;
typedef unsigned nsresult; enum { NS_OK, NS_ERROR_FAILURE };
#define NS_OBJC_BEGIN_TRY_BLOCK_RETURN @try {
#define NS_OBJC_END_TRY_BLOCK_RETURN(x) } @catch (NSException*) { return x; }
""" + cut(delegate, "// Brizo: see widget", "// Methods that can") + "@interface D : NSObject\n@end\n@implementation D\n"
 + cut(delegate, "- (void)applicationDidFinishLaunching", "// If we don't handle") + "@end\n"
 + cut(dock, "@interface MOZDockTileView", "// This view is used in the dock tile when")
 + "@interface MOZProgressDockOverlayView : NSView\n@property double fractionValue;\n@end\n"
 "enum { STATE_NO_PROGRESS, STATE_INDETERMINATE, STATE_NORMAL };\nstruct nsMacDockSupport { nsresult UpdateDockTile(); void BuildDockTile();\n"
 "bool mHasBadgeImage; int mProgressState; double mProgressFraction; MOZDockTileView* mDockTileWrapperView; NSImageView* mDockBadgeView;\n"
 "MOZProgressDockOverlayView* mProgressDockOverlayView; };\n" + cut(dock, "nsresult nsMacDockSupport::UpdateDockTile", 'extern "C" {'))
