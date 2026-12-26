// A library for experiments inside a running Brizo: does what the file $INSIDE.cmd says, and writes to $INSIDE.log.
#import <Cocoa/Cocoa.h>
static NSString* base; static FILE* out;
static void say(NSString* text) { fprintf(out, "  inside: %s\n", text.UTF8String); fflush(out); }
static void describe(NSString* what, NSImage* image) {
  NSBitmapImageRep* rep = [[NSBitmapImageRep alloc] initWithBitmapDataPlanes:NULL pixelsWide:64 pixelsHigh:64 bitsPerSample:8
      samplesPerPixel:4 hasAlpha:YES isPlanar:NO colorSpaceName:NSDeviceRGBColorSpace bytesPerRow:0 bitsPerPixel:0];
  [NSGraphicsContext saveGraphicsState];
  NSGraphicsContext.currentContext = [NSGraphicsContext graphicsContextWithBitmapImageRep:rep];
  [image drawInRect:NSMakeRect(0, 0, 64, 64)];
  [NSGraphicsContext restoreGraphicsState];
  int covered = 0;
  for (int i = 0; i < 64 * 64; i++) covered += rep.bitmapData[i / 64 * rep.bytesPerRow + i % 64 * 4 + 3] > 127;
  say([NSString stringWithFormat:@"%@: name=%@ size=%@ kinds=%lu covered=%d%%", what, image.name, NSStringFromSize(image.size),
      (unsigned long)image.representations.count, covered * 100 / 4096]);
}
static void act(NSString* c) {
  NSString* name = [NSBundle.mainBundle objectForInfoDictionaryKey:@"CFBundleIconFile"];
  NSString* file = [NSBundle.mainBundle.resourcePath stringByAppendingPathComponent:name];
  NSImage* resource = [NSBundle.mainBundle imageForResource:name];
  if ([c isEqual:@"info"]) {
    describe(@"applicationIconImage", NSApp.applicationIconImage); describe(@"imageForResource", resource);
    describe(@"file", [[NSImage alloc] initWithContentsOfFile:file]);
    say([NSString stringWithFormat:@"same object: %d, tile view: %@", NSApp.applicationIconImage == resource, NSApp.dockTile.contentView]);
  } else if ([c isEqual:@"resource"]) { NSApp.applicationIconImage = resource;
  } else if ([c isEqual:@"file"]) { NSApp.applicationIconImage = [[NSImage alloc] initWithContentsOfFile:file];
  } else if ([c isEqual:@"nil"]) { NSApp.applicationIconImage = nil; }
  say([c stringByAppendingString:@" done"]);
}
__attribute__((constructor)) static void start(void) {
  if (!getenv("INSIDE") || ![NSProcessInfo.processInfo.processName isEqual:@"brizo"]) return;
  base = @(getenv("INSIDE")); out = fopen([base stringByAppendingString:@".log"].UTF8String, "a");
  dispatch_async(dispatch_get_main_queue(), ^{
    [NSTimer scheduledTimerWithTimeInterval:0.3 repeats:YES block:^(NSTimer* t) {
      NSString* path = [base stringByAppendingString:@".cmd"];
      NSString* c = [NSString stringWithContentsOfFile:path encoding:NSUTF8StringEncoding error:nil];
      if (!c.length) return;
      [NSFileManager.defaultManager removeItemAtPath:path error:nil];
      act([c stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet]);
    }];
  });
}
