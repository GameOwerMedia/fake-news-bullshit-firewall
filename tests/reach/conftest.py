import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))          # reach_helpers
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "fake-news-bullshit-firewall" / "scripts"))   # the modules under test

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_handles_process_state():
    import fnbf_handles
    fnbf_handles._reset_process_state_for_tests()
    yield
    fnbf_handles._reset_process_state_for_tests()


@pytest.fixture(autouse=True)
def _no_real_name_lookups(monkeypatch):
    """A name handed to a third party is resolved once by the guard; in the tests every name resolves to one public address
    unless a test patches the lookup itself, so no test asks a real name server."""
    import fnbf_netguard
    import socket

    def lookup(host, port, *a, **k):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
    monkeypatch.setattr(fnbf_netguard, "_getaddrinfo", lookup)
