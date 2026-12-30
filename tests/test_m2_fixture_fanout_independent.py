"""Exercise the fixture's connection backlog without a browser or capture worker."""

from contextlib import ExitStack
import errno
from http.client import HTTPResponse
from http.server import ThreadingHTTPServer
import select
import socket
from urllib.parse import urlsplit

from tests import m2_fixtures


def test_fixture_server_accepts_a_full_burst_in_its_backlog():
    # Successful responses alone can hide a full queue when the OS delays connections.
    assert m2_fixtures.FixtureServer.request_queue_size >= 60


def test_fixture_server_keeps_threaded_request_handling():
    assert issubclass(m2_fixtures.FixtureServer, ThreadingHTTPServer)


def test_fixture_site_answers_sixty_simultaneous_connections(fixture_site):
    site = urlsplit(fixture_site.url)
    expected = (fixture_site.root / "editorial" / "logo.svg").read_bytes()
    with ExitStack() as stack:
        clients = [stack.enter_context(socket.socket()) for _ in range(60)]
        # Start the entire burst before waiting for any handshake or response.
        for client in clients:
            client.setblocking(False)
            result = client.connect_ex((site.hostname, site.port))
            assert result in (0, errno.EINPROGRESS), errno.errorcode.get(result, result)

        for i, client in enumerate(clients):
            assert select.select([], [client], [], 10)[1], f"Connection {i} timed out"
            error = client.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
            assert error == 0, (i, errno.errorcode.get(error, error))
            client.settimeout(10)
            request = f"GET /fanout/image-{i % 36}.svg HTTP/1.0\r\nHost: {site.netloc}\r\n\r\n"
            client.sendall(request.encode("ascii"))

        for i, client in enumerate(clients):
            with HTTPResponse(client) as response:
                response.begin()
                assert response.status == 200, (i, response.status)
                assert response.read() == expected, f"Incomplete or incorrect response on connection {i}"
