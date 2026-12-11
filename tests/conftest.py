"""Test setup: put the engine scripts on sys.path. Tests are offline and also run under plain unittest."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "fake-news-bullshit-firewall" / "scripts"
for p in (str(SCRIPTS),):
    if p not in sys.path:
        sys.path.insert(0, p)


# The copied tests of the shared modules (guru, trend, deepfake) run with the network closed: a module must never open a socket. Other tests
# keep their own rules (some of them talk to a local server), so this applies by module name only.
import socket  # noqa: E402

try:
    import pytest
except ImportError:      # plain unittest without pytest installed: nothing to register
    pytest = None

SHARED_MODULE_TESTS = ("test_guru", "test_trend", "test_deepfake")

if pytest is not None:
    class NetworkBlocked(RuntimeError):
        pass

    def _blocked(*args, **kwargs):
        raise NetworkBlocked("tests of the shared modules are offline: a network call was attempted")

    @pytest.fixture(autouse=True)
    def _offline_for_shared_modules(request, monkeypatch):
        if request.module.__name__.startswith(SHARED_MODULE_TESTS):
            monkeypatch.setattr(socket.socket, "connect", _blocked)
            monkeypatch.setattr(socket.socket, "connect_ex", _blocked)
            monkeypatch.setattr(socket, "create_connection", _blocked)
            monkeypatch.setattr(socket, "getaddrinfo", _blocked)
        yield
