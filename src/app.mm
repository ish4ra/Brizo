// A tiny app that contains the lines of Brizo's patch 0009, compiled like Firefox's own code (without ARC).
// The key "BoatMode" in its Info.plist: "patch", or "progress" for the picture under a download's progress bar.
#import <Cocoa/Cocoa.h>
#include <sys/xattr.h>
#include "patch.inc"
@interface Delegate : NSObject <NSApplicationDelegate>
@end
@implementation Delegate
- (void)applicationWillFinishLaunching:(NSNotification*)notification { ShowIconWithoutPlate(); }
- (void)applicationDidFinishLaunching:(NSNotification*)notification {
  if ([[NSBundle.mainBundle objectForInfoDictionaryKey:@"BoatMode"] isEqual:@"progress"]) {
    NSImageView* view = [[[NSImageView alloc] initWithFrame:NSMakeRect(0, 0, 32, 32)] autorelease];
    view.imageScaling = NSImageScaleAxesIndependently;
    view.image = NSApp.applicationIconImage;
    NSApp.dockTile.contentView = view;
    [NSApp.dockTile display];
  }
}
@end
int main(int argc, const char** argv) {
  @autoreleasepool {
    [NSApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
    NSApp.delegate = [[Delegate alloc] init];
    [NSApp run];
  }
  return 0;
}
