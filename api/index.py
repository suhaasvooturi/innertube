from flask import Flask, jsonify, request

app = Flask(__name__)


@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/api/health", methods=["GET", "OPTIONS"])
def health():
    if request.method == "OPTIONS":
        return ("", 204)
    return jsonify({
        "ok": True,
        "service": "innertube-search",
        "version": "1.0.1"
    })


@app.route("/api/search", methods=["GET", "OPTIONS"])
def search():
    if request.method == "OPTIONS":
        return ("", 204)

    query = (request.args.get("q") or "").strip()
    if not query:
        return jsonify({"error": "Missing required query parameter: q"}), 400
    if len(query) > 200:
        return jsonify({"error": "Query must be 200 characters or fewer"}), 400

    try:
        # Import lazily so a provider/library import issue cannot crash health checks.
        from innertube import InnerTube

        client = InnerTube("WEB_REMIX")
        result = client.search(query=query)
        return jsonify({"query": query, "results": result})
    except Exception as exc:
        app.logger.exception("InnerTube search failed")
        return jsonify({
            "error": "Search provider request failed",
            "detail": str(exc)[:300]
        }), 502
