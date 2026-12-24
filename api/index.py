import json
import logging
import re
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
DURATION = re.compile(r"^\\d{1,3}:\\d{2}(?::\\d{2})?$")


def text_value(value):
    if isinstance(value, str):
        return value
    if not isinstance(value, dict):
        return ""
    simple = value.get("simpleText")
    if isinstance(simple, str):
        return simple
    runs = value.get("runs")
    if isinstance(runs, list):
        return "".join(
            run.get("text", "")
            for run in runs
            if isinstance(run, dict) and isinstance(run.get("text"), str)
        )
    return ""


def first_text(node):
    if isinstance(node, dict):
        for key in ("text", "title"):
            value = text_value(node.get(key))
            if value:
                return value
        for child in node.values():
            value = first_text(child)
            if value:
                return value
    elif isinstance(node, list):
        for child in node:
            value = first_text(child)
            if value:
                return value
    return ""


def first_artist_text(node):
    if isinstance(node, dict):
        runs = node.get("runs")
        if isinstance(runs, list):
            for run in runs:
                if not isinstance(run, dict):
                    continue
                candidate = run.get("text", "")
                if not isinstance(candidate, str):
                    continue
                candidate = candidate.strip()
                if not candidate or candidate in ("•", "·", "-", "|"):
                    continue
                if candidate.lower() in ("song", "video", "album", "playlist", "artist", "episode"):
                    continue
                if DURATION.fullmatch(candidate) or re.search(r"\\bviews?\\b", candidate, re.I):
                    continue
                return candidate
        for key in ("text", "title"):
            candidate = node.get(key)
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
        for child in node.values():
            candidate = first_artist_text(child)
            if candidate:
                return candidate
    elif isinstance(node, list):
        for child in node:
            candidate = first_artist_text(child)
            if candidate:
                return candidate
    return ""


def first_video_id(node):
    if isinstance(node, dict):
        value = node.get("videoId")
        if isinstance(value, str) and VIDEO_ID.fullmatch(value):
            return value
        for child in node.values():
            value = first_video_id(child)
            if value:
                return value
    elif isinstance(node, list):
        for child in node:
            value = first_video_id(child)
            if value:
                return value
    return ""


def first_thumbnail(node):
    if isinstance(node, dict):
        thumbnails = node.get("thumbnails")
        if isinstance(thumbnails, list):
            for item in reversed(thumbnails):
                if isinstance(item, dict) and isinstance(item.get("url"), str):
                    url = item["url"].strip()
                    if url.startswith(("https://", "http://")):
                        return url
        for child in node.values():
            value = first_thumbnail(child)
            if value:
                return value
    elif isinstance(node, list):
        for child in node:
            value = first_thumbnail(child)
            if value:
                return value
    return ""


def find_duration(node):
    found = []
    def walk(value):
        if isinstance(value, str):
            candidate = value.strip()
            if DURATION.fullmatch(candidate):
                found.append(candidate)
        elif isinstance(value, dict):
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
    walk(node)
    return found[-1] if found else ""


def duration_seconds(value):
    parts = value.split(":")
    if len(parts) == 2:
        minutes, seconds = (int(part) for part in parts)
        return minutes * 60 + seconds if seconds < 60 else 0
    if len(parts) == 3:
        hours, minutes, seconds = (int(part) for part in parts)
        return hours * 3600 + minutes * 60 + seconds if minutes < 60 and seconds < 60 else 0
    return 0


def collect_renderers(node, found):
    if isinstance(node, dict):
        for key in (
            "videoRenderer",
            "compactVideoRenderer",
            "playlistVideoRenderer",
            "musicResponsiveListItemRenderer",
        ):
            renderer = node.get(key)
            if isinstance(renderer, dict):
                found.append(renderer)
        for child in node.values():
            collect_renderers(child, found)
    elif isinstance(node, list):
        for child in node:
            collect_renderers(child, found)


def renderer_to_item(renderer):
    video_id = first_video_id(renderer)
    if not video_id:
        return None

    columns = renderer.get("flexColumns", [])
    title = text_value(renderer.get("title"))
    if not title and isinstance(columns, list) and columns:
        title = first_text(columns[0])

    owner = (
        renderer.get("ownerText")
        or renderer.get("shortBylineText")
        or renderer.get("longBylineText")
    )
    artist = text_value(owner)
    if not artist and isinstance(columns, list) and len(columns) > 1:
        artist = first_artist_text(columns[1])

    duration_text = text_value(renderer.get("lengthText")) or find_duration(renderer)
    if not title.strip():
        return None

    return {
        "videoId": video_id,
        "title": title.strip(),
        "channelTitle": artist.strip() or "Unknown Artist",
        "thumbnailUrl": first_thumbnail(renderer),
        "durationSeconds": duration_seconds(duration_text) if duration_text else 0,
        "source": "innertube-metadata",
        "playbackAvailable": False,
    }


def parse_search_response(response, limit=15):
    renderers = []
    collect_renderers(response, renderers)
    items = []
    seen = set()
    for renderer in renderers:
        item = renderer_to_item(renderer)
        if not item or item["videoId"] in seen:
            continue
        seen.add(item["videoId"])
        items.append(item)
        if len(items) >= max(1, min(limit, 25)):
            break
    return items


class handler(BaseHTTPRequestHandler):
    def _send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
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
                "version": "1.3.1",
            })
            return

        if route != "search":
            self._send_json(404, {"error": "Unknown endpoint", "items": []})
            return

        query = (params.get("q") or [""])[0].strip()
        if not query:
            self._send_json(400, {"error": "Missing required query parameter: q", "items": []})
            return
        if len(query) > 200:
            self._send_json(400, {"error": "Query must be 200 characters or fewer", "items": []})
            return

        try:
            limit = int((params.get("limit") or ["15"])[0])
        except ValueError:
            self._send_json(400, {"error": "limit must be a number", "items": []})
            return
        limit = max(1, min(limit, 25))

        try:
            from innertube import InnerTube
            raw = InnerTube("WEB_REMIX").search(query=query)
            items = parse_search_response(raw, limit)
            self._send_json(200, {
                "query": query,
                "items": items,
                "playbackAvailable": False,
            })
        except Exception:
            logging.exception("InnerTube metadata search failed")
            self._send_json(502, {
                "error": "Search provider request failed",
                "items": [],
                "playbackAvailable": False,
            })

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
