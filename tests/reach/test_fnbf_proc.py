"""fnbf_proc: a child whose output passes its limit is ended while it runs. Real child processes (the Python that runs the tests),
no network."""
from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

import fnbf_proc as proc


def child(code):
    return [sys.executable, "-I", "-c", code]


def _writer(stream, ticks):
    """A child that writes 1 MB to ``stream`` every 10 ms for up to 30 s and adds one byte to ``ticks`` each time round."""
    return ("import sys, time\n"
            f"ticks = open({str(ticks)!r}, 'ab', buffering=0)\n"
            "end = time.time() + 30\n"
            "while time.time() < end:\n"
            f"    sys.{stream}.buffer.write(b'x' * 1_000_000); sys.{stream}.buffer.flush(); ticks.write(b'.'); time.sleep(0.01)\n")


def test_a_child_that_stays_within_its_limits_gives_its_output(tmp_path):
    rc, out, err = proc.run_capped(child("import sys; sys.stdout.write('x' * 1000); sys.stderr.write('e' * 500_000)"), dict(os.environ), str(tmp_path), 60, 1000)
    assert rc == 0 and len(out) == 1000 and len(err) == 20_000


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_a_child_that_never_stops_writing_is_ended_and_does_not_fill_the_disk(tmp_path, stream):
    ticks = tmp_path / "ticks"
    t0 = time.monotonic()
    with pytest.raises(proc.OutputTooLarge):
        proc.run_capped(child(_writer(stream, ticks)), dict(os.environ), str(tmp_path), 60, 100_000)
    assert time.monotonic() - t0 < 20                  # ended while it wrote, not after its 30 s
    first = ticks.stat().st_size
    assert first > 0
    time.sleep(1.0)
    assert ticks.stat().st_size == first               # it was ended: it does not go on writing for its 30 s


def test_more_stdout_than_the_limit_at_the_very_end_is_still_too_large(tmp_path):
    with pytest.raises(proc.OutputTooLarge):
        proc.run_capped(child("import sys; sys.stdout.write('x' * 3_000_000)"), dict(os.environ), str(tmp_path), 60, 100_000)


def test_the_time_limit_ends_a_child_that_does_not_write(tmp_path):
    t0 = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        proc.run_capped(child("import time; time.sleep(60)"), dict(os.environ), str(tmp_path), 0.6, 1000)
    assert time.monotonic() - t0 < 10


def test_more_stderr_than_the_limit_from_a_child_that_has_already_exited_is_too_large(tmp_path):
    code = "import sys; sys.stderr.write('e' * 3_000_000); sys.stdout.write('ok')"
    with pytest.raises(proc.OutputTooLarge):
        proc.run_capped(child(code), dict(os.environ), str(tmp_path), 60, 1000)
