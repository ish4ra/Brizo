// probe icon <app> <png>       the icon that macOS shows for a file
// probe running <id> <png>     the icon of a running app (app switcher)
// probe custom <app> <icns>    give the app a custom icon, like the Info window of the Finder
#import <Cocoa/Cocoa.h>
static BOOL save(NSImage* image, NSString* path) {
  if (!image) return NO;
  NSBitmapImageRep* rep = [[NSBitmapImageRep alloc] initWithBitmapDataPlanes:NULL pixelsWide:256 pixelsHigh:256 bitsPerSample:8
      samplesPerPixel:4 hasAlpha:YES isPlanar:NO colorSpaceName:NSDeviceRGBColorSpace bytesPerRow:0 bitsPerPixel:0];
  [NSGraphicsContext saveGraphicsState];
  NSGraphicsContext.currentContext = [NSGraphicsContext graphicsContextWithBitmapImageRep:rep];
  [image drawInRect:NSMakeRect(0, 0, 256, 256)];
  [NSGraphicsContext restoreGraphicsState];
  return [[rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}] writeToFile:path atomically:YES];
}
int main(int argc, const char** argv) {
  @autoreleasepool {
    if (argc != 4) return 2;
    NSString* what = @(argv[1]);
    NSString* a = @(argv[2]);
    NSString* b = @(argv[3]);
    [NSApplication sharedApplication];
    if ([what isEqual:@"icon"]) return save([[NSWorkspace sharedWorkspace] iconForFile:a], b) ? 0 : 1;
    if ([what isEqual:@"running"]) return save([NSRunningApplication runningApplicationsWithBundleIdentifier:a].firstObject.icon, b) ? 0 : 1;
    if ([what isEqual:@"custom"]) return [[NSWorkspace sharedWorkspace] setIcon:[[NSImage alloc] initWithContentsOfFile:b] forFile:a options:0] ? 0 : 1;
  }
  return 2;
}
