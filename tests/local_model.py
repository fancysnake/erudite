import json
from io import BytesIO


class FakeOllama:
    """Stands in for `urlopen`: answers as Ollama does and keeps every request.

    `details` is what the model reads in the pages; `content` replaces the
    text of its answer, `body` the whole answer; `error` is raised in place of
    an answer.
    """

    def __init__(self):
        self.details = {"title": "Dune", "authors": ["Frank Herbert"]}
        self.content = None
        self.body = None
        self.error = None
        self.requests = []
        self.timeouts = []

    @property
    def sent(self):
        return [json.loads(request.data) for request in self.requests]

    def __call__(self, request, timeout):
        self.requests.append(request)
        self.timeouts.append(timeout)
        if self.error:
            raise self.error
        if self.body is not None:
            return BytesIO(self.body)
        content = json.dumps(self.details) if self.content is None else self.content
        answer = {"message": {"role": "assistant", "content": content}, "done": True}
        return BytesIO(json.dumps(answer).encode())
