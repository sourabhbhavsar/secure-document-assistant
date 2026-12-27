"""The storage code against a real SeaweedFS, started the same way as in Docker Compose."""

import os
import secrets
import time

import pytest

from app.core.storage import S3Storage

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def server():
    from testcontainers.core.container import DockerContainer

    access_key, secret_key = secrets.token_hex(8), secrets.token_hex(16)
    try:
        container = (
            DockerContainer("chrislusf/seaweedfs")
            .with_env("AWS_ACCESS_KEY_ID", access_key)
            .with_env("AWS_SECRET_ACCESS_KEY", secret_key)
            .with_exposed_ports(8333)
            .start()
        )
    except Exception as error:
        if os.environ.get("CI"):
            raise
        pytest.skip(f"Docker is not available: {error}")
    try:
        host, port = container.get_container_host_ip(), container.get_exposed_port(8333)
        yield f"http://{host}:{port}", access_key, secret_key
    finally:
        container.stop()


def _eventually(action, seconds=60):
    deadline = time.monotonic() + seconds
    while True:
        try:
            return action()
        except Exception:
            if time.monotonic() > deadline:
                raise
            time.sleep(1)


def test_put_get_delete(server):
    endpoint, access_key, secret_key = server
    store = S3Storage(endpoint, "documents", access_key, secret_key)
    _eventually(lambda: store.put("a/b", b"hello"))
    assert store.get("a/b") == b"hello"
    store.delete("a/b")
    with pytest.raises(store.client.exceptions.NoSuchKey):
        store.get("a/b")


def test_a_wrong_key_is_refused(server):
    endpoint, access_key, secret_key = server
    _eventually(lambda: S3Storage(endpoint, "documents", access_key, secret_key).put("x", b"x"))
    with pytest.raises(Exception, match="(?i)accessdenied|signature|invalid"):
        S3Storage(endpoint, "documents", access_key, "wrong").get("x")
