// Runs the code of patch 0009 inside a published Brizo that has a wrong version of it.
#include "patched.mm"
#include <objc/runtime.h>
static FILE* out;
static IMP original;
static void setView(id tile, SEL sel, NSView* view) {
  NSView* old = [(NSDockTile*)tile contentView];
  bool byFirefox = false;
  for (NSString* line in NSThread.callStackSymbols) byFirefox |= [line containsString:@" XUL "];
  fprintf(out, "  tile view: %s -> %s%s\n", old.className.UTF8String, view.className.UTF8String, byFirefox ? ", by Firefox" : "");
  fflush(out);
  // What the patch changes in UpdateDockTile.
  if (!view && byFirefox && ![old.className isEqual:@"MOZDockTileView"]) return;
  ((void (*)(id, SEL, id))original)(tile, sel, view);
  if (!view && byFirefox) BrizoShowIcon();
}
__attribute__((constructor)) static void start(void) {
  if (!getenv("INSIDE") || ![NSProcessInfo.processInfo.processName isEqual:@"brizo"]) return;
  out = fopen(getenv("INSIDE"), "a");
  Method m = class_getInstanceMethod(NSDockTile.class, @selector(setContentView:));
  original = method_setImplementation(m, (IMP)setView);
  NSNotificationCenter* c = NSNotificationCenter.defaultCenter;
  [c addObserverForName:NSApplicationWillFinishLaunchingNotification object:nil queue:nil usingBlock:^(NSNotification*) { BrizoShowIcon(); }];
  [c addObserverForName:NSApplicationDidFinishLaunchingNotification object:nil queue:nil usingBlock:^(NSNotification*) {
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 5 * NSEC_PER_SEC), dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{ BrizoRefreshDockTile(); });
  }];
}
