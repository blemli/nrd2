#!/usr/bin/env python

from .sites import secured_sites
import os
import subprocess
import time
from icecream import ic


def start(site_name, path):
    """Start `npm run dev` in path.

    Returns the process, or None if it could not be started (e.g. the
    directory is gone). A site that cannot be started must never take the
    monitor - and with it all other dev servers - down.
    """
    try:
        return subprocess.Popen(
            ['npm', 'run', 'dev'],
            cwd=path,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except OSError as e:
        ic(f"⚠️  could not start {site_name}: {e}")
        return None


def main():
    """Main entry point for NRD."""
    processes = {}

    # Start all Vite dev servers
    for site in secured_sites:
        site_name = site["site"]
        missing = not os.path.isdir(site["path"])
        if missing:
            ic(f"⚠️  {site_name}: {site['path']} does not exist, waiting for it to appear")
        else:
            ic(f"Starting {site_name}")
        processes[site_name] = {
            'process': None if missing else start(site_name, site["path"]),
            'path': site["path"],
            'restarts': 0,
            'missing': missing,
        }

    # Monitor and restart crashed processes
    try:
        while True:
            for site_name, site_info in processes.items():
                proc = site_info['process']

                # Still running, nothing to do
                if proc is not None and proc.poll() is None:
                    continue

                # Directory is gone (repo deleted, worktree removed, ...):
                # don't restart, but pick the site up again if it comes back
                if not os.path.isdir(site_info['path']):
                    if not site_info['missing']:
                        ic(f"⚠️  {site_name}: {site_info['path']} is gone, waiting for it to come back")
                        site_info['missing'] = True
                    site_info['process'] = None
                    continue

                if site_info['missing']:
                    ic(f"{site_name}: {site_info['path']} is back, starting")
                    site_info['missing'] = False
                elif proc is not None:
                    site_info['restarts'] += 1
                    ic(f"⚠️  {site_name} crashed! Restarting... (restart #{site_info['restarts']})")

                site_info['process'] = start(site_name, site_info['path'])

            time.sleep(5)  # Check every 5 seconds

    except KeyboardInterrupt:
        print("\nShutting down NRD...")
        # Terminate all processes
        for site_name, site_info in processes.items():
            proc = site_info['process']
            if proc is not None and proc.poll() is None:
                ic(f"Stopping {site_name}")
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()


if __name__ == '__main__':
    main()
