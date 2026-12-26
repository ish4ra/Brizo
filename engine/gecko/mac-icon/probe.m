// probe <app> <png>: the icon that macOS shows for an app that is not running, 256 pixels wide.
#import <Cocoa/Cocoa.h>
int main(int argc, const char** argv) {
  @autoreleasepool {
    if (argc != 3) return 2;
    [NSApplication sharedApplication];
    NSImage* image = [NSWorkspace.sharedWorkspace iconForFile:@(argv[1])];
    NSBitmapImageRep* rep = [[NSBitmapImageRep alloc] initWithBitmapDataPlanes:NULL pixelsWide:256 pixelsHigh:256
        bitsPerSample:8 samplesPerPixel:4 hasAlpha:YES isPlanar:NO colorSpaceName:NSDeviceRGBColorSpace bytesPerRow:0 bitsPerPixel:0];
    [NSGraphicsContext saveGraphicsState];
    NSGraphicsContext.currentContext = [NSGraphicsContext graphicsContextWithBitmapImageRep:rep];
    [image drawInRect:NSMakeRect(0, 0, 256, 256)];
    [NSGraphicsContext restoreGraphicsState];
    NSData* png = [rep representationUsingType:NSBitmapImageFileTypePNG properties:@{}];
    return image && [png writeToFile:@(argv[2]) atomically:YES] ? 0 : 1;
  }
}
