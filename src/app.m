// A tiny app. The key "BoatMode" in its Info.plist says how it shows its icon in the Dock.
#import <Cocoa/Cocoa.h>
int main(void) {
  @autoreleasepool {
    NSApplication* app = [NSApplication sharedApplication];
    [app setActivationPolicy:NSApplicationActivationPolicyRegular];
    NSString* mode = [[NSBundle mainBundle] objectForInfoDictionaryKey:@"BoatMode"];
    NSString* file = [[NSBundle mainBundle] pathForResource:@"boat" ofType:@"icns"];
    if ([mode isEqual:@"view"]) {
      NSImageView* view = [[NSImageView alloc] initWithFrame:NSMakeRect(0, 0, 128, 128)];
      view.imageScaling = NSImageScaleAxesIndependently;
      view.image = [[NSImage alloc] initWithContentsOfFile:file];
      app.dockTile.contentView = view;
      [app.dockTile display];
    } else if ([mode isEqual:@"image"]) {
      app.applicationIconImage = [[NSImage alloc] initWithContentsOfFile:file];
    } else if ([mode isEqual:@"workspace"]) {
      // What Firefox does when it shows a badge or the progress of a download.
      NSImageView* view = [[NSImageView alloc] initWithFrame:NSMakeRect(0, 0, 32, 32)];
      view.imageScaling = NSImageScaleAxesIndependently;
      view.image = [[NSWorkspace sharedWorkspace] iconForFile:[[NSBundle mainBundle] bundlePath]];
      app.dockTile.contentView = view;
      [app.dockTile display];
    }
    [app run];
  }
  return 0;
}
