"""The real LangChain client against a stand-in server, to check what goes over the wire."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from app.config import Settings
from app.core.embeddings import embed, get_embedder, openai_compatible_embedder


class Stub(BaseHTTPRequestHandler):
    requests = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        Stub.requests.append((self.path, body))
        data = [
            {"object": "embedding", "index": i, "embedding": [float(i)] * 768}
            for i in range(len(body["input"]))
        ]
        reply = json.dumps({"object": "list", "model": body["model"], "data": data}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(reply)))
        self.end_headers()
        self.wfile.write(reply)

    def log_message(self, *args):
        pass


def test_plain_text_is_sent_to_the_configured_server_and_model(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    server = HTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/v1"
        vectors = embed(openai_compatible_embedder(url, "my-model", "key"), ["one", "two"])
    finally:
        server.shutdown()
    assert [v[0] for v in vectors] == [0.0, 1.0]
    path, body = Stub.requests[-1]
    assert (path, body["model"], body["input"]) == ("/v1/embeddings", "my-model", ["one", "two"])


def test_the_api_reuses_one_client():
    settings = Settings(_env_file=None, database_url="x", jwt_secret="s" * 40)
    assert get_embedder(settings) is get_embedder(settings)
