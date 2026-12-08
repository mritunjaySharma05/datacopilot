"""Stub LLM for local end-to-end tests: speaks Groq's OpenAI-compatible chat API.

The API under test is started with LLM_PROVIDER=groq and GROQ_BASE_URL pointing here, so the real
provider code (HTTP call, error mapping, retry) runs, without using the Groq quota. The reply is
chosen from a marker in the question inside the prompt:

    [e2e:bad-sql]       SQL with an unknown column (every attempt -> "failed" after one retry)
    [e2e:rate-limit]    HTTP 429 with Retry-After: 3
    [e2e:server-error]  HTTP 500
    (no marker)         a valid query: distinct states for the crop data, else SELECT 1

Run:  python tests/e2e/stub_llm.py [port]     (standard library only)
"""
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

QUESTION = re.compile(r"Question:\s*(.*)", re.DOTALL)


def reply_for(prompt: str) -> tuple[int, dict, dict]:
    """(HTTP status, extra headers, JSON body) for one prompt."""
    match = QUESTION.search(prompt)
    question = match.group(1) if match else ""
    if "[e2e:rate-limit" in question:
        return 429, {"Retry-After": "3"}, {"error": {"message": "Rate limit reached (stub)"}}
    if "[e2e:server-error" in question:
        return 500, {}, {"error": {"message": "internal error (stub)"}}
    if "[e2e:bad-sql" in question:
        sql = "SELECT rainfall_mm FROM crop_production"
    elif "crop_production" in prompt:
        sql = "SELECT COUNT(DISTINCT state_name) AS states FROM crop_production"
    else:
        sql = "SELECT 1 AS one"
    content = f"```sql\n{sql}\n```"
    usage = {"prompt_tokens": len(prompt) // 4, "completion_tokens": len(content) // 4}   # rough, like Groq's field
    usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
    return 200, {}, {"choices": [{"message": {"role": "assistant", "content": content}}], "usage": usage}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802 (http.server naming)
        if not self.path.endswith("/chat/completions"):
            self.send_error(404)
            return
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        prompt = " ".join(m.get("content", "") for m in body.get("messages", []))
        status, headers, payload = reply_for(prompt)
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802
        self.send_response(200 if self.path == "/health" else 404)
        self.end_headers()

    def log_message(self, *args):  # keep test output quiet
        pass


def serve(port: int = 9000) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("0.0.0.0", port), Handler)


if __name__ == "__main__":
    server = serve(int(sys.argv[1]) if len(sys.argv) > 1 else 9000)
    print(f"stub LLM on :{server.server_address[1]}", flush=True)
    server.serve_forever()
