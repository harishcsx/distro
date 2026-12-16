#!/usr/bin/env python
"""Container healthcheck without curl: healthcheck [url]. Accepts the network CA for https."""

import ssl
import sys
import urllib.request

url = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000/health"
ctx = None
if url.startswith("https"):
    ctx = ssl.create_default_context(cafile="/certs/ca.crt")
try:
    with urllib.request.urlopen(url, timeout=4, context=ctx) as r:
        sys.exit(0 if r.status == 200 else 1)
except Exception:  # noqa: BLE001
    sys.exit(1)
