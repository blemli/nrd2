#!/usr/bin/env python

from .sites import get_secured_sites
import os
import subprocess
import time
from icecream import ic

POLL_INTERVAL = 5        # seconds between checks of the dev servers
RESCAN_INTERVAL = 60     # seconds between looking for new / removed Herd sites
RESTART_DELAY = 5        # wait before restarting a site that keeps crashing, doubles every time ...
MAX_RESTART_DELAY = 300  # ... up to this
STABLE_AFTER = 60        # a dev server that ran this long counts as healthy again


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


def stop(site_name, proc):
    """Stop a dev server if it is running."""
    if proc is None or proc.poll() is not None:
        return
    ic(f"Stopping {site_name}")
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def ready(path):
    """Is there anything `npm run dev` could run in path?

    False if the directory is gone (repo deleted, worktree removed, ...) or
    has no package.json.
    """
    return os.path.isfile(os.path.join(path, 'package.json'))


def restart_delay(failures):
    """Seconds to wait before a restart after this many crashes in a row.

    The first restart is immediate, after that 5s, 10s, 20s, ... up to 5min,
    so a site that cannot run does not get restarted every few seconds forever.
    """
    if failures <= 1:
        return 0
    return min(RESTART_DELAY * 2 ** min(failures - 2, 16), MAX_RESTART_DELAY)


def discover():
    """Name -> path of all secured Herd sites, or None if Herd could not be asked."""
    try:
        return {site["site"]: site["path"] for site in get_secured_sites()}
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as e:
        ic(f"⚠️  could not get the sites from Herd, keeping the current ones: {e}")
        return None


def sync(processes, sites):
    """Make the monitored sites match the secured Herd sites."""
    for site_name in list(processes):
        site_info = processes[site_name]
        if sites.get(site_name) != site_info['path']:
            ic(f"{site_name} is no longer a secured Herd site")
            stop(site_name, site_info['process'])
            del processes[site_name]

    for site_name, path in sites.items():
        if site_name not in processes:
            ic(f"Starting {site_name}")
            processes[site_name] = {
                'process': None,
                'path': path,
                'restarts': 0,
                'failures': 0,     # crashes in a row
                'waiting': False,  # nothing to run in path (yet)
                'started_at': 0,
                'next_start': 0,
            }


def check(site_name, site_info, now):
    """Start or restart the dev server of one site if needed."""
    proc = site_info['process']
    path = site_info['path']

    if proc is not None:
        # Still running, nothing to do
        if proc.poll() is None:
            return

        site_info['process'] = None
        if ready(path):
            if now - site_info['started_at'] >= STABLE_AFTER:
                site_info['failures'] = 0
            site_info['failures'] += 1
            site_info['restarts'] += 1
            delay = restart_delay(site_info['failures'])
            site_info['next_start'] = now + delay
            when = f"in {delay}s" if delay else "now"
            ic(f"⚠️  {site_name} crashed! Restarting {when}... (restart #{site_info['restarts']})")

    # Nothing to run: don't restart, but pick the site up again if that changes
    if not ready(path):
        if not site_info['waiting']:
            ic(f"⚠️  {site_name}: no package.json in {path}, waiting for it to appear")
            site_info['waiting'] = True
        return

    if site_info['waiting']:
        ic(f"{site_name}: found package.json in {path}, starting")
        site_info['waiting'] = False
        site_info['failures'] = 0
        site_info['next_start'] = now

    if now < site_info['next_start']:
        return

    proc = start(site_name, path)
    if proc is None:
        site_info['failures'] += 1
        site_info['next_start'] = now + max(restart_delay(site_info['failures']), RESTART_DELAY)
        return
    site_info['process'] = proc
    site_info['started_at'] = now


def main():
    """Main entry point for NRD."""
    processes = {}
    next_rescan = 0

    try:
        while True:
            now = time.monotonic()

            # Pick up sites that were added to / removed from Herd
            if now >= next_rescan:
                sites = discover()
                if sites is not None:
                    sync(processes, sites)
                next_rescan = now + RESCAN_INTERVAL

            # Start all Vite dev servers, restart crashed ones
            for site_name, site_info in processes.items():
                check(site_name, site_info, now)

            time.sleep(POLL_INTERVAL)

    except KeyboardInterrupt:
        print("\nShutting down NRD...")
        # Terminate all processes
        for site_name, site_info in processes.items():
            stop(site_name, site_info['process'])


if __name__ == '__main__':
    main()
