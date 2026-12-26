// nudge <how> <app>: ways to tell macOS that an app has a new icon, without changing the app's files.
#import <Cocoa/Cocoa.h>
// Change the tile of the app in the Dock's settings, and start the Dock again. "guid": only the tile's number.
static void tile(NSString* app, BOOL whole) {
  NSUserDefaults* d = NSUserDefaults.standardUserDefaults;
  NSMutableDictionary* dock = [[d persistentDomainForName:@"com.apple.dock"] mutableCopy];
  NSMutableArray* tiles = [dock[@"persistent-apps"] mutableCopy];
  for (NSUInteger i = 0; i < tiles.count; i++) {
    NSString* url = tiles[i][@"tile-data"][@"file-data"][@"_CFURLString"];
    if (![[NSURL URLWithString:url].path isEqual:app]) continue;
    NSMutableDictionary* t = [tiles[i] mutableCopy];
    if (whole) t = [@{@"tile-type" : @"file-tile", @"tile-data" : @{@"file-data" : tiles[i][@"tile-data"][@"file-data"]}} mutableCopy];
    else t[@"GUID"] = @([t[@"GUID"] unsignedIntValue] ^ 0x5a5a5a);
    tiles[i] = t; printf("tile %lu changed\n", (unsigned long)i);
  }
  dock[@"persistent-apps"] = tiles; [d setPersistentDomain:dock forName:@"com.apple.dock"];
  kill([NSRunningApplication runningApplicationsWithBundleIdentifier:@"com.apple.dock"].firstObject.processIdentifier, SIGTERM);
}
int main(int argc, const char** argv) {
  @autoreleasepool {
    if (argc != 3) return 2;
    [NSApplication sharedApplication];
    NSString* how = @(argv[1]); NSString* app = @(argv[2]);
    if ([how isEqual:@"note"]) [NSWorkspace.sharedWorkspace noteFileSystemChanged:app];
    if ([how isEqual:@"register"]) printf("LSRegisterURL %d\n", (int)LSRegisterURL((__bridge CFURLRef)[NSURL fileURLWithPath:app], true));
    if ([how isEqual:@"noicon"]) printf("setIcon nil %d\n", [NSWorkspace.sharedWorkspace setIcon:nil forFile:app options:0]);
    if ([how isEqual:@"guid"]) tile(app, NO);
    if ([how isEqual:@"tile"]) tile(app, YES);
    [NSRunLoop.currentRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:1]];
  }
  return 0;
}
