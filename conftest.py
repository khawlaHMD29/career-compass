"""Block Python network sockets before project test collection, without dependencies.

Local socket pairs remain available for asyncio/TestClient on Windows. This is
an in-process test guard, not an OS firewall for child processes/native clients.
"""

import socket
import sys
import threading


class NetworkAccessBlocked(RuntimeError):
    """A test attempted network access instead of using a stub."""


_active = True
_pair_setup = threading.local()
_original_socketpair = socket.socketpair


def _network_guard(event, args):
    if not _active:
        return
    if event == "socket.__new__":
        if args[1] in (socket.AF_INET, socket.AF_INET6) and not getattr(_pair_setup, "active", False):
            raise NetworkAccessBlocked("Network sockets are disabled for the pytest suite")
    elif event in {"socket.connect", "socket.sendto", "socket.sendmsg"}:
        # Windows builds a local socketpair using a loopback TCP connection.
        address = args[1] if len(args) > 1 else None
        if getattr(_pair_setup, "active", False) and isinstance(address, tuple) and address[0] in {"127.0.0.1", "::1"}:
            return
        raise NetworkAccessBlocked("Socket connections and datagrams are disabled for the pytest suite")
    elif event in {"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "socket.getnameinfo"}:
        raise NetworkAccessBlocked("Network name resolution is disabled for the pytest suite")


def _local_socketpair(*args, **kwargs):
    previous = getattr(_pair_setup, "active", False)
    _pair_setup.active = True
    try:
        return _original_socketpair(*args, **kwargs)
    finally:
        _pair_setup.active = previous


# A function-scoped fixture would miss network calls during module collection.
sys.addaudithook(_network_guard)
socket.socketpair = _local_socketpair


def pytest_unconfigure(config):
    global _active
    _active = False
    socket.socketpair = _original_socketpair
