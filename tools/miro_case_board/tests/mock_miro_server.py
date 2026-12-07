# -*- coding: utf-8 -*-
"""Stand-in for the Miro REST API v2, used ONLY by the tests (no network, no real token).
Validates bearer token, board id, parent frame / connector ends exist, documented style keys,
numbers-as-strings, enums; can inject 429 / 5xx / dropped connections via /__ctl."""
import json, re, sys, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = "TEST-TOKEN-0123456789"
BOARD = "uXjVTESTBOARD="
SHAPES = {"rectangle", "round_rectangle", "circle"}
SHAPE_STYLE = {"borderColor", "borderOpacity", "borderStyle", "borderWidth", "color", "fillColor", "fillOpacity",
               "fontFamily", "fontSize", "textAlign", "textAlignVertical"}
CONN_STYLE = {"color", "endStrokeCap", "fontSize", "startStrokeCap", "strokeColor", "strokeStyle", "strokeWidth", "textOrientation"}
SNAP = {"auto", "top", "right", "bottom", "left"}
FONTS = {"arial", "open_sans", "roboto", "noto_sans", "georgia"}
STRICT = False
S = {"items": {}, "seq": 1000, "ctl": {"fail": [], "drop": 0, "slow429": 0}, "log": []}
LOCK = threading.Lock()


def nid():
    S["seq"] += 1
    return "3458764%012d" % S["seq"]


def send(h, code, obj, headers=None):
    body = json.dumps(obj).encode()
    h.send_response(code)
    h.send_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        h.send_header(k, v)
    h.send_header("Content-Length", str(len(body)))
    h.end_headers()
    h.wfile.write(body)


def err(h, code, msg, headers=None):
    send(h, code, {"type": "error", "code": str(code), "message": msg}, headers)


def check_style(style, allowed):
    for k, v in (style or {}).items():
        if k not in allowed:
            return "unknown style key %r" % k
        if k in ("fontSize", "borderWidth", "borderOpacity", "fillOpacity", "strokeWidth") and not isinstance(v, str):
            return "%s must be a string" % k
        if k == "fontFamily" and v not in FONTS:
            return "bad fontFamily %r" % v
        if (k.endswith("Color") or k == "color") and not re.match(r"^#[0-9a-fA-F]{6}$", str(v)):
            return "bad colour %r" % v
        if k in ("fillOpacity", "borderOpacity") and not (0 <= float(v) <= 1):
            return "bad opacity"
        if k == "borderWidth" and not (1 <= float(v) <= 24):
            return "bad borderWidth"
        if k == "fontSize" and not (10 <= float(v) <= 288):
            return "bad fontSize"
    return None


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    def log_message(self, *a):
        pass

    def _go(self, method):
        u = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(u.path)
        qs = dict(urllib.parse.parse_qsl(u.query))
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            body = json.loads(raw) if raw else None
        except Exception:
            return err(self, 400, "invalid json")
        with LOCK:
            if path.startswith("/__"):
                return self.ctl(path, body)
            S["log"].append((method, path))
            if self.headers.get("Authorization", "") != "Bearer " + TOKEN:
                return err(self, 401, "invalid token")
            c = S["ctl"]
            if c["drop"] > 0:
                c["drop"] -= 1
                self.connection.close()
                return
            if c["slow429"] > 0:
                c["slow429"] -= 1
                return err(self, 429, "rate limit", {"Retry-After": "0"})
            if c["fail"]:
                return err(self, c["fail"].pop(0), "injected failure")
            return self.route(method, path, body, qs)

    def ctl(self, path, body):
        if path == "/__dump":
            return send(self, 200, {"items": S["items"], "log": S["log"][-5000:], "calls": len(S["log"])})
        if path == "/__reset":
            S["items"].clear(); S["log"].clear(); S["ctl"].update({"fail": [], "drop": 0, "slow429": 0})
            return send(self, 200, {})
        if path == "/__ctl":
            S["ctl"].update(body or {})
            return send(self, 200, S["ctl"])
        if path == "/__user":
            op, it = body["op"], S["items"].get(body.get("id"))
            if op == "set_content":
                it["data"]["content"] = body["content"]
            elif op == "delete":
                S["items"].pop(body["id"], None)
                for k in [k for k, c in S["items"].items() if c["type"] == "connector" and body["id"] in (c["startItem"]["id"], c["endItem"]["id"])]:
                    S["items"].pop(k)
            elif op == "move":
                it["position"]["x"] += body["dx"]; it["position"]["y"] += body["dy"]
            elif op == "delete_frame":
                for k in [k for k, v in S["items"].items() if (v.get("parent") or {}).get("id") == body["id"]]:
                    S["items"].pop(k)
                S["items"].pop(body["id"], None)
            return send(self, 200, {})
        return err(self, 404, "no ctl")

    def route(self, method, path, body, qs):
        m = re.match(r"^/v2/boards/([^/]+)(/.*)?$", path)
        if not m or m.group(1) != BOARD:
            return err(self, 404, "board not found")
        rest = m.group(2) or ""
        if rest == "":
            return send(self, 200, {"id": BOARD, "name": "TEST BOARD", "type": "board"})
        if rest == "/items" and method == "GET":
            items = [v for v in S["items"].values() if v["type"] != "connector"]
            if qs.get("type"):
                items = [v for v in items if v["type"] == qs["type"]]
            if qs.get("parent_item_id"):
                items = [v for v in items if (v.get("parent") or {}).get("id") == qs["parent_item_id"]]
            lim = int(qs.get("limit", 10))
            if not 10 <= lim <= 50:
                return err(self, 400, "limit must be 10..50")
            start = int(qs.get("cursor", 0) or 0)
            page = items[start:start + lim]
            r = {"data": page, "size": len(page), "limit": lim, "total": len(items)}
            if start + lim < len(items):
                r["cursor"] = str(start + lim)
            return send(self, 200, r)
        mm = re.match(r"^/(frames|shapes)(?:/([^/]+))?$", rest)
        if mm:
            typ, iid = mm.group(1)[:-1], mm.group(2)
            if method == "POST" and iid is None:
                return self.create(typ, body)
            it = S["items"].get(iid)
            if it is None or it["type"] != typ:
                return err(self, 404, "item not found")
            if method == "GET":
                return send(self, 200, it)
            if method == "DELETE":
                S["items"].pop(iid)
                return send(self, 200, {})
            if method == "PATCH":
                for k, v in (body or {}).items():
                    if k == "data":
                        it["data"].update({x: y for x, y in v.items() if x in ("content", "title")})
                    elif k == "style":
                        e = check_style(v, SHAPE_STYLE)
                        if e:
                            return err(self, 400, e)
                        it["style"].update(v)
                    elif k in ("position", "geometry"):
                        it[k].update(v)
                    elif k == "parent":
                        it["parent"] = v
                    else:
                        return err(self, 400, "unknown patch key")
                return send(self, 200, it)
        mm = re.match(r"^/items/([^/]+)$", rest)
        if mm and method == "DELETE":
            if mm.group(1) not in S["items"]:
                return err(self, 404, "item not found")
            S["items"].pop(mm.group(1))
            return send(self, 200, {})
        if rest == "/connectors" and method == "POST":
            for side in ("startItem", "endItem"):
                it = body.get(side) or {}
                if it.get("id") not in S["items"]:
                    return err(self, 400, "connector item does not exist")
                if it.get("snapTo", "auto") not in SNAP:
                    return err(self, 400, "bad snapTo")
            if body.get("shape", "curved") not in ("straight", "elbowed", "curved"):
                return err(self, 400, "bad connector shape")
            e = check_style(body.get("style"), CONN_STYLE)
            if e:
                return err(self, 400, e)
            c = dict(body, id=nid(), type="connector")
            S["items"][c["id"]] = c
            return send(self, 201, c)
        mm = re.match(r"^/connectors/([^/]+)$", rest)
        if mm:
            c = S["items"].get(mm.group(1))
            if c is None or c["type"] != "connector":
                return err(self, 404, "connector not found")
            if method == "GET":
                return send(self, 200, c)
            if method == "DELETE":
                S["items"].pop(mm.group(1))
                return send(self, 200, {})
        return err(self, 404, "no route")

    def create(self, typ, body):
        data, parent = body.get("data") or {}, body.get("parent")
        if typ == "frame":
            if not data.get("title"):
                return err(self, 400, "title required")
            g = body.get("geometry") or {}
            if not g.get("width") or not g.get("height"):
                return err(self, 400, "geometry required")
            it = {"id": nid(), "type": "frame", "data": {"title": data["title"], "format": "custom", "type": "freeform"},
                  "style": body.get("style") or {}, "geometry": g,
                  "position": dict(body.get("position") or {"x": 0, "y": 0}, origin="center", relativeTo="canvas_center")}
            S["items"][it["id"]] = it
            return send(self, 201, it)
        if set(body) - {"data", "style", "position", "geometry", "parent"}:
            return err(self, 400, "unknown shape keys")
        if data.get("shape", "rectangle") not in SHAPES or set(data) - {"shape", "content"}:
            return err(self, 400, "bad shape data")
        e = check_style(body.get("style"), SHAPE_STYLE)
        if e:
            return err(self, 400, e)
        if parent and (parent.get("id") not in S["items"] or S["items"][parent["id"]]["type"] != "frame"):
            return err(self, 400, "parent frame does not exist")
        g = body.get("geometry") or {}
        if (g.get("width") or 0) < 8 or (g.get("height") or 0) < 8:
            return err(self, 400, "geometry too small")
        it = {"id": nid(), "type": "shape", "data": {"shape": data.get("shape", "rectangle"), "content": data.get("content", "")},
              "style": body.get("style") or {}, "geometry": g,
              "position": dict(body.get("position") or {"x": 0, "y": 0}, origin="center",
                               relativeTo="parent_top_left" if parent else "canvas_center")}
        if parent:
            it["parent"] = {"id": parent["id"]}
        S["items"][it["id"]] = it
        return send(self, 201, it)

    def do_GET(self): self._go("GET")
    def do_POST(self): self._go("POST")
    def do_PATCH(self): self._go("PATCH")
    def do_DELETE(self): self._go("DELETE")


def serve(port=0):
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
