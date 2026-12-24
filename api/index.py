import json
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse


class handler(BaseHTTPRequestHandler):
    def _send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        params = parse_qs(urlparse(self.path).query)
        route = (params.get("route") or [""])[0]
        if route == "health":
            self._send_json(200, {
                "ok": True,
                "service": "innertube-search",
                "version": "1.2.0"
            })
            return
        if route != "search":
            self._send_json(404, {"error": "Unknown endpoint"})
            return

        query = (params.get("q") or [""])[0].strip()
        if not query:
            self._send_json(400, {"error": "Missing required query parameter: q"})
            return
        if len(query) > 200:
            self._send_json(400, {"error": "Query must be 200 characters or fewer"})
            return

        try:
            from innertube import InnerTube
            result = InnerTube("WEB_REMIX").search(query=query)
            self._send_json(200, {"query": query, "results": result})
        except Exception as exc:
            self._send_json(502, {
                "error": "Search provider request failed",
                "detail": str(exc)[:300]
            })

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
