import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


class FakeClaude:
    """Stands in for the Claude API on a local port, and keeps every request.

    `books` is the path the model gives; `text` replaces the text of its
    answer; `stop_reason` is why it stopped; another `status` than 200 is an
    error of the API.
    """

    def __init__(self):
        self.books = [{"book_id": 1, "reason": "The foundation."}]
        self.text = None
        self.stop_reason = "end_turn"
        self.status = 200
        self.sent = []
        self.paths = []
        self.keys = []
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        Thread(target=self._server.serve_forever, daemon=True).start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self._server.server_port}"

    def close(self):
        self._server.shutdown()
        self._server.server_close()

    def answer(self):
        if self.status != 200:
            error = {"type": "invalid_request_error", "message": "No such model."}
            return {"type": "error", "error": error}
        text = json.dumps({"books": self.books}) if self.text is None else self.text
        return {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": text}],
            "stop_reason": self.stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }

    def _handler(self):
        fake = self

        def post(handler):
            body = handler.rfile.read(int(handler.headers["Content-Length"]))
            fake.sent.append(json.loads(body))
            fake.paths.append(handler.path)
            fake.keys.append(handler.headers["Authorization"])
            answer = json.dumps(fake.answer()).encode()
            handler.send_response(fake.status)
            handler.send_header("Content-Type", "application/json")
            handler.send_header("Content-Length", str(len(answer)))
            handler.end_headers()
            handler.wfile.write(answer)

        # The server calls the handler by these names; the second keeps the
        # requests out of the test output.
        methods = {"do_POST": post, "log_message": lambda *_: None}
        return type("Handler", (BaseHTTPRequestHandler,), methods)
