"""Exercise the suite guard without ever opening an external connection."""

import socket

import pytest

from conftest import NetworkAccessBlocked


# This executes during collection, before any test fixture can run.
with pytest.raises(NetworkAccessBlocked):
    socket.socket(socket.AF_INET, socket.SOCK_STREAM)


@pytest.mark.parametrize("family", [socket.AF_INET, socket.AF_INET6])
@pytest.mark.parametrize("kind", [socket.SOCK_STREAM, socket.SOCK_DGRAM])
def test_network_socket_creation_is_blocked(family, kind):
    with pytest.raises(NetworkAccessBlocked):
        socket.socket(family, kind)


def test_dns_is_blocked():
    with pytest.raises(NetworkAccessBlocked):
        socket.getaddrinfo("example.invalid", 443)


def test_connection_helper_is_blocked():
    with pytest.raises(NetworkAccessBlocked):
        socket.create_connection(("127.0.0.1", 9), timeout=0.1)


def test_local_socketpair_works_without_disabling_guard():
    left, right = socket.socketpair()
    try:
        left.sendall(b"local")
        assert right.recv(5) == b"local"
        with pytest.raises(NetworkAccessBlocked):
            socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    finally:
        left.close()
        right.close()
