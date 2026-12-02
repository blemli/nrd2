#!/usr/bin/env python

import subprocess
import json


def get_secured_sites():
    """All secured Herd sites, as reported by `herd parked --json`."""
    output = subprocess.check_output(["herd", "parked", "--json"], timeout=60)
    sites = json.loads(output)
    return [
        site for site in sites
        if site.get("secured") == " X"
    ]
