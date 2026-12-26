"""Do the published Betas want the update information that is public now? (temporary)"""
import os
import sys
import tempfile
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import prove_update  # noqa: E402

platform, *apps = sys.argv[1:]
with urllib.request.urlopen(f"https://github.com/ish4ra/Brizo/raw/updates/beta/{platform}.xml") as f:
    text = f.read().decode()
print(text)
for app in apps:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
        print(app, "wants the published update, wants a younger one:", prove_update.wants(app, platform, text, work), flush=True)
