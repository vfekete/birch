import json
import socket
import threading

from birch.splash_client import SOCKET_ENV, SplashClient


def test_without_socket_env_is_noop(monkeypatch):
    monkeypatch.delenv(SOCKET_ENV, raising=False)
    client = SplashClient.connect_from_env()
    assert not client.connected
    client.send("starting")
    client.stage("x")
    client.running()


def test_missing_socket_gives_up_without_raising(monkeypatch, tmp_path):
    monkeypatch.setenv(SOCKET_ENV, str(tmp_path / "nobody.sock"))
    client = SplashClient.connect_from_env(attempts=3, retry_delay=0.001)
    assert not client.connected
    client.running()


def test_messages_reach_listener(monkeypatch, tmp_path):
    path = str(tmp_path / "splash.sock")
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(path)
    server.listen(1)
    received = []

    def accept():
        connection, _ = server.accept()
        with connection:
            while chunk := connection.recv(1024):
                received.append(chunk)

    thread = threading.Thread(target=accept)
    thread.start()
    monkeypatch.setenv(SOCKET_ENV, path)
    client = SplashClient.connect_from_env()
    assert client.connected
    client.send("starting")
    client.stage("loading_qt", "detail")
    client.running()
    thread.join(timeout=2)
    server.close()

    lines = b"".join(received).decode().splitlines()
    assert lines[0] == "starting"
    assert json.loads(lines[1]) == {"stage": "loading_qt", "detail": "detail"}
    assert lines[2] == "running"
    assert not client.connected


def test_send_after_peer_closed_does_not_raise(monkeypatch, tmp_path):
    path = str(tmp_path / "splash.sock")
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(path)
    server.listen(1)
    monkeypatch.setenv(SOCKET_ENV, path)
    client = SplashClient.connect_from_env()
    connection, _ = server.accept()
    connection.close()
    server.close()
    for _ in range(5):
        client.send("x" * 65536)
    client.running()
