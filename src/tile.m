// A Dock tile plug-in: draws the tile while the app is not running.
#import <Cocoa/Cocoa.h>
@interface BoatTile : NSObject <NSDockTilePlugIn>
@end
@implementation BoatTile
- (void)setDockTile:(NSDockTile*)dockTile {
  if (!dockTile) return;
  NSString* app = [NSBundle bundleForClass:[self class]].bundlePath;  // <app>/Contents/PlugIns/<this>
  NSString* file = [[app stringByDeletingLastPathComponent].stringByDeletingLastPathComponent
      stringByAppendingPathComponent:@"Resources/boat.icns"];
  NSImageView* view = [[NSImageView alloc] initWithFrame:NSMakeRect(0, 0, dockTile.size.width, dockTile.size.height)];
  view.imageScaling = NSImageScaleAxesIndependently;
  view.image = [[NSImage alloc] initWithContentsOfFile:file];
  dockTile.contentView = view;
  [dockTile display];
}
@end
