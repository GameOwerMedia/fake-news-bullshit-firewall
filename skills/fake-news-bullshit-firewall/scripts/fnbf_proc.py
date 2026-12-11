"""fnbf_proc - the one small runner for a child process whose output must stay bounded (stdlib only).

The readers start an outside tool (yt-dlp) and read what it prints. ``run_capped`` writes both streams to temporary files, so
nothing is held in memory, and looks at the size of those files while the child runs: the child is ended as soon as stdout or
stderr passes its limit, so a tool that never stops writing cannot fill the disk until its time limit. The size is looked at
every POLL seconds, so the files can pass the limit by what the child writes in one poll. The time limit ends the child too.
No shell, no stdin, no output is ever executed.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
import time

POLL = 0.1                         # seconds between two looks at the output files
STDERR_DISK_LIMIT = 1_000_000      # bytes of stderr the child may write; only the first max_err bytes are read back


class OutputTooLarge(Exception):
    """The child wrote more than its limit to stdout (or more than STDERR_DISK_LIMIT to stderr) and was ended."""


def _end(p: subprocess.Popen) -> None:
    try:
        p.kill()
    except OSError:
        pass
    try:
        p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass


def run_capped(argv, env, cwd, timeout: float, max_out: int, max_err: int = 20_000) -> tuple[int, bytes, bytes]:
    """Run argv and return (returncode, stdout, stderr). At most max_out bytes of stdout and max_err of stderr are read back.
    More stdout than max_out (or more stderr than STDERR_DISK_LIMIT) ends the child and raises OutputTooLarge; the time limit
    ends it and raises subprocess.TimeoutExpired. Never a silently cut document."""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        p = subprocess.Popen(argv, stdout=out, stderr=err, cwd=cwd, env=env, stdin=subprocess.DEVNULL, shell=False)
        started = time.monotonic()
        try:
            while True:
                try:
                    p.wait(timeout=POLL)
                    break
                except subprocess.TimeoutExpired:
                    pass
                if os.fstat(out.fileno()).st_size > max_out or os.fstat(err.fileno()).st_size > STDERR_DISK_LIMIT:
                    _end(p)
                    raise OutputTooLarge()
                if time.monotonic() - started > timeout:
                    _end(p)
                    raise subprocess.TimeoutExpired(argv, timeout)
        except BaseException:
            if p.poll() is None:
                _end(p)
            raise
        if os.fstat(out.fileno()).st_size > max_out or os.fstat(err.fileno()).st_size > STDERR_DISK_LIMIT:
            raise OutputTooLarge()       # a child that wrote it all and exited between two looks: the check after the exit covers both streams
        out.seek(0)
        err.seek(0)
        data = out.read(max_out + 1)
        if len(data) > max_out:
            raise OutputTooLarge()
        return p.returncode, data, err.read(max_err)
