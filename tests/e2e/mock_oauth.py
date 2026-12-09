"""Local stdlib HTTP server mocking GitHub OAuth 2.0 (Authorization Code + PKCE S256) and /user."""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import secrets
import socketserver
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from urllib.parse import parse_qs, urlencode, urlparse


class _MockGitHubServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.codes: dict[str, dict[str, str]] = {}
        self.tokens: set[str] = set()
        super().__init__(("127.0.0.1", 0), _MockGitHubHandler)


class _MockGitHubHandler(http.server.BaseHTTPRequestHandler):
    server: _MockGitHubServer

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _send_json(self, status: int, body: dict[str, object]) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/login/oauth/authorize":
            qs = parse_qs(parsed.query)
            redirect_uri = qs.get("redirect_uri", [""])[0]
            state = qs.get("state", [""])[0]
            challenge = qs.get("code_challenge", [""])[0]
            client_id = qs.get("client_id", [""])[0]
            if not redirect_uri or not state or not challenge or not client_id:
                self._send_json(400, {"error": "invalid_request"})
                return
            code = secrets.token_urlsafe(16)
            with self.server.lock:
                self.server.codes[code] = {
                    "challenge": challenge,
                    "client_id": client_id,
                    "redirect_uri": redirect_uri,
                }
            sep = "&" if "?" in redirect_uri else "?"
            target = f"{redirect_uri}{sep}{urlencode({'code': code, 'state': state})}"
            self.send_response(302)
            self.send_header("Location", target)
            self.end_headers()
            return

        if parsed.path == "/user":
            auth = self.headers.get("Authorization", "")
            token = auth[len("Bearer "):] if auth.startswith("Bearer ") else ""
            with self.server.lock:
                valid = bool(token and token in self.server.tokens)
            if not valid:
                self._send_json(401, {"message": "Bad credentials"})
                return
            self._send_json(200, {"id": 4242, "login": "e2e-alice"})
            return

        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/login/oauth/access_token":
            self._send_json(404, {"error": "not_found"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        form = parse_qs(self.rfile.read(length).decode("utf-8"))
        client_id = form.get("client_id", [""])[0]
        client_secret = form.get("client_secret", [""])[0]
        code = form.get("code", [""])[0]
        redirect_uri = form.get("redirect_uri", [""])[0]
        verifier = form.get("code_verifier", [""])[0]

        with self.server.lock:
            entry = self.server.codes.pop(code, None)

        if not entry or not client_secret or entry["client_id"] != client_id or entry["redirect_uri"] != redirect_uri:
            self._send_json(400, {"error": "invalid_grant"})
            return

        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
        if not verifier or expected != entry["challenge"]:
            self._send_json(400, {"error": "invalid_grant"})
            return

        token = secrets.token_urlsafe(24)
        with self.server.lock:
            self.server.tokens.add(token)
        self._send_json(200, {"access_token": token, "token_type": "bearer"})


@contextmanager
def mock_github() -> Iterator[str]:
    """Run a temporary local GitHub OAuth mock server on 127.0.0.1 and yield its origin."""
    server = _MockGitHubServer()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()
