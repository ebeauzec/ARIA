"""Re-check the list of verified NetApp addresses (tools/public_portal_links.json); the work is in tools/published_links.py.

    python tools/dev/verify_portal_links.py              confirm each address is still published on the public page(s) named for it; drop one that is not
    python tools/dev/verify_portal_links.py --discover   read every public page the reference updater watches and add the addresses they publish

The same check runs inside AutoTAM (tools/upkeep.py, weekly) and from tools/dev/maintenance.py.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import published_links  # noqa: E402

if __name__ == '__main__':
    if '--discover' in sys.argv:
        published_links.discover()
    else:
        published_links.verify()
