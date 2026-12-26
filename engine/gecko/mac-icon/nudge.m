// nudge <how> <app>: ways to tell macOS that an app has a new icon, without changing the app's files.
#import <Cocoa/Cocoa.h>
int main(int argc, const char** argv) {
  @autoreleasepool {
    if (argc != 3) return 2;
    [NSApplication sharedApplication];
    NSString* how = @(argv[1]); NSString* app = @(argv[2]);
    if ([how isEqual:@"note"]) [NSWorkspace.sharedWorkspace noteFileSystemChanged:app];
    if ([how isEqual:@"register"]) printf("LSRegisterURL %d\n", (int)LSRegisterURL((__bridge CFURLRef)[NSURL fileURLWithPath:app], true));
    if ([how isEqual:@"noicon"]) printf("setIcon nil %d\n", [NSWorkspace.sharedWorkspace setIcon:nil forFile:app options:0]);
    [NSRunLoop.currentRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:1]];
  }
  return 0;
}
