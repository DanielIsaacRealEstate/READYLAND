# -*- coding: utf-8 -*-
"""Miro REST API v2 client + the idempotent frame builder.

Only the standard library is used (urllib), so nothing has to be installed.
Uses HIS OWN access token (boards:read + boards:write). Never prints it.

Idempotency: every board item is remembered by a logical key (state file +
a copy inside the lead folder). Re-running:
  * finds the same frame again (never a second one),
  * adds only the items that are new (e.g. a newly downloaded document),
  * refreshes a card's text ONLY if you have not edited it on the board,
  * re-colours person / flag cards from their STATUS: line,
  * leaves items you moved, resized or deleted alone (unless restore=True).
"""
import json, re, socket, time, urllib.error, urllib.parse, urllib.request
from cb_common import log, scrub
from cb_layout import norm_text, plain, parse_status, style_for, STATUS_PERSON, STATUS_FLAG, md_to_html


class MiroError(Exception):
    def __init__(self, msg, status=0, kind="error"):
        Exception.__init__(self, msg)
        self.status, self.kind = status, kind


class AuthError(MiroError):
    pass


class Client:
    def __init__(self, token, base="https://api.miro.com", pause=0.12, timeout=40, sleep=time.sleep):
        self.token, self.base, self.pause, self.timeout, self.sleep = token, base.rstrip("/"), pause, timeout, sleep
        self.calls = 0

    def req(self, method, path, body=None, params=None, ok404=False):
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        data = json.dumps(body).encode("utf-8") if body is not None else None
        last = None
        for attempt in range(7):
            rq = urllib.request.Request(url, data=data, method=method)
            rq.add_header("Authorization", "Bearer " + self.token)
            rq.add_header("Accept", "application/json")
            rq.add_header("User-Agent", "READYLAND-MiroCaseBoard/1.0")
            if data is not None:
                rq.add_header("Content-Type", "application/json")
            try:
                self.calls += 1
                with urllib.request.urlopen(rq, timeout=self.timeout) as r:
                    raw = r.read()
                    self.sleep(self.pause)
                    return json.loads(raw.decode("utf-8")) if raw.strip() else {}
            except urllib.error.HTTPError as e:
                raw = b""
                try:
                    raw = e.read()
                except Exception:
                    pass
                detail = scrub(raw.decode("utf-8", "replace")[:400])
                st = e.code
                if st == 401:
                    raise AuthError("Miro rejected the access token (401). It is wrong, expired or revoked.", 401, "auth")
                if st == 403:
                    raise MiroError("Miro refused (403): the token needs boards:read + boards:write and access to this board. %s" % detail, 403, "forbidden")
                if st == 404:
                    if ok404:
                        return None
                    raise MiroError("Not found (404): %s %s" % (path.split("?")[0], detail), 404, "notfound")
                if st == 429 or st >= 500:
                    wait = 0
                    try:
                        wait = float(e.headers.get("Retry-After") or 0)
                    except Exception:
                        wait = 0
                    wait = wait or min(60, 3 * (2 ** attempt))
                    log("HTTP %s on %s %s - waiting %.0fs (try %d)" % (st, method, path.split("?")[0], wait, attempt + 1))
                    last = MiroError("Miro is busy or down (HTTP %d)" % st, st, "busy")
                    self.sleep(wait)
                    continue
                raise MiroError("Miro rejected the request (HTTP %d): %s" % (st, detail), st, "bad")
            except (urllib.error.URLError, socket.timeout, ConnectionError, TimeoutError, OSError) as e:
                wait = min(45, 2 * (2 ** attempt))
                log("network error on %s %s: %s - waiting %.0fs" % (method, path.split("?")[0], scrub(e), wait))
                last = MiroError("Network problem talking to Miro: %s" % scrub(e), 0, "network")
                self.sleep(wait)
        raise last or MiroError("Miro did not answer", 0, "network")


def q(board_id):
    return urllib.parse.quote(board_id, safe="")


class Result:
    def __init__(self):
        self.created = self.updated = self.unchanged = self.kept = self.recolored = 0
        self.restored = self.skipped_deleted = self.conns_created = 0
        self.errors, self.warnings = [], []
        self.frame_id = ""
        self.url = ""
        self.new_frame = False

    def as_dict(self):
        return dict(self.__dict__)


def board_url(board_id, frame_id=""):
    u = "https://miro.com/app/board/%s/" % board_id
    return u + ("?moveToWidget=%s" % frame_id if frame_id else "")


def shape_body(it, mode="relative", frame=None):
    """spec item -> /shapes payload. Positions are centres, relative to the frame's top-left."""
    cx, cy = it["x"] + it["w"] / 2.0, it["y"] + it["h"] / 2.0
    if mode == "absolute" and frame:
        cx += frame["cx"] - frame["w"] / 2.0
        cy += frame["cy"] - frame["h"] / 2.0
    style = {
        "fontFamily": "open_sans",
        "fontSize": str(int(it["fs"])),
        "color": it["color"],
        "textAlign": it["align"],
        "textAlignVertical": {"top": "top", "middle": "middle", "bottom": "bottom"}[it["valign"]],
        "fillOpacity": "1.0" if it["fill"] else "0.0",
        "borderOpacity": "1.0" if it["border"] else "0.0",
        "borderWidth": "%.1f" % max(1.0, float(it["bw"] or 1)),
        "borderStyle": "normal",
    }
    if it["fill"]:
        style["fillColor"] = it["fill"]
    if it["border"]:
        style["borderColor"] = it["border"]
    body = {"data": {"shape": it["shape"], "content": it["html"] if it["kind"] != "circle" else ""},
            "style": style,
            "position": {"x": round(cx, 1), "y": round(cy, 1)},
            "geometry": {"width": round(it["w"], 1), "height": round(it["h"], 1)}}
    return body


def connector_body(c, ida, idb):
    sa, sb = c.get("sa"), c.get("sb")
    st = {"strokeColor": c["color"], "strokeWidth": "%.1f" % c["w"], "strokeStyle": "dashed" if c["dash"] else "normal",
          "endStrokeCap": "stealth" if c["arrow"] == "end" else "none", "startStrokeCap": "none"}
    body = {"startItem": {"id": ida, "snapTo": sa or "auto"}, "endItem": {"id": idb, "snapTo": sb or "auto"},
            "shape": c["shape"], "style": st}
    if c.get("label"):
        body["captions"] = [{"content": c["label"]}]
    return body


class Builder:
    def __init__(self, client, board_id, progress=None, save=None, restore=False):
        self.cl, self.bid = client, board_id
        self.bq = q(board_id)
        self.progress = progress or (lambda *a: None)
        self.save = save or (lambda: None)
        self.restore = restore
        self.mode = "relative"
        self.mode_checked = False

    # ---------------------------------------------------------------- board helpers
    def check_board(self):
        info = self.cl.req("GET", "/v2/boards/%s" % self.bq)
        return info or {}

    def list_items(self, params):
        items, cursor = [], None
        for _ in range(400):
            p = dict(params, limit="50")
            if cursor:
                p["cursor"] = cursor
            r = self.cl.req("GET", "/v2/boards/%s/items" % self.bq, params=p) or {}
            items += r.get("data", []) or []
            cursor = r.get("cursor")
            if not cursor or not (r.get("data") or []):
                break
        return items

    def free_origin(self, w, h, cfg, entry_board):
        """Top-left (x, y) in board coordinates for a new frame: below every existing frame."""
        gap = int(cfg.get("frame_gap") or 400)
        try:
            frames = self.list_items({"type": "frame"})
        except MiroError:
            frames = []
        bottom, left = None, None
        for f in frames:
            try:
                g, p = f.get("geometry") or {}, f.get("position") or {}
                fw, fh = float(g.get("width", 0)), float(g.get("height", 0))
                top, lf = float(p.get("y", 0)) - fh / 2, float(p.get("x", 0)) - fw / 2
                b = top + fh
                bottom = b if bottom is None else max(bottom, b)
                left = lf if left is None else min(left, lf)
            except Exception:
                continue
        x0 = cfg.get("origin_x")
        y0 = cfg.get("origin_y")
        col_x = entry_board.get("col_x")
        if col_x is None:
            col_x = x0 if x0 is not None else (left if left is not None else -w / 2.0)
            entry_board["col_x"] = col_x
        if bottom is None:
            y = y0 if y0 is not None else -h / 2.0
        else:
            y = bottom + gap
        if y0 is not None and bottom is not None:
            y = max(y, y0)
        return float(col_x), float(y)

    # ---------------------------------------------------------------- pieces
    def create_shape(self, it, frame, res, entry):
        body = shape_body(it, self.mode, frame)
        body["parent"] = {"id": frame["id"]}
        try:
            r = self.cl.req("POST", "/v2/boards/%s/shapes" % self.bq, body)
        except MiroError as e:
            if e.kind != "bad":
                raise
            # fall back to plain text content and no fancy styling
            log("create %s rejected (%s); retrying plain" % (it["key"], e))
            body["data"]["content"] = "<p>%s</p>" % plain(it["html"]).replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br/>")
            body["style"].pop("fontFamily", None)
            r = self.cl.req("POST", "/v2/boards/%s/shapes" % self.bq, body)
        if not self.mode_checked and it["kind"] != "circle":
            self.mode_checked = True
            rel = ((r or {}).get("position") or {}).get("relativeTo")
            if rel and rel != "parent_top_left":
                log("Miro returned relativeTo=%s: switching to absolute positions" % rel)
                self.mode = "absolute"
                pb = shape_body(it, "absolute", frame)
                self.cl.req("PATCH", "/v2/boards/%s/shapes/%s" % (self.bq, r["id"]), {"position": pb["position"], "parent": {"id": frame["id"]}})
        return r

    def person_circle(self, it_card_key, card_geo, frame, res, entry, spec_circle=None):
        """Create the red circle for a MISSING person card (position from the card's geometry)."""
        ck = "circle." + it_card_key
        e = entry["items"].get(ck)
        if e and not e.get("deleted"):
            return
        if spec_circle is None:
            cx, cy, w, h = card_geo
            cw, chh = w * 1.3, h * 1.5
            spec_circle = {"key": ck, "kind": "circle", "shape": "circle", "x": cx - cw / 2, "y": cy - chh / 2, "w": cw, "h": chh,
                           "fs": 14, "fill": None, "border": "#ff6464", "bw": 9, "align": "center", "valign": "middle",
                           "color": "#1a1a1a", "html": ""}
        r = self.create_shape(spec_circle, frame, res, entry)
        entry["items"][ck] = {"id": r["id"], "norm": "", "spec": "", "kind": "circle"}
        self.save()

    def drop_circle(self, key, entry):
        ck = "circle." + key
        e = entry["items"].get(ck)
        if e and not e.get("deleted"):
            try:
                self.cl.req("DELETE", "/v2/boards/%s/items/%s" % (self.bq, e["id"]), ok404=True)
            except MiroError as ex:
                log("could not delete circle %s: %s" % (ck, ex))
                return
            entry["items"].pop(ck, None)
            self.save()

    # ---------------------------------------------------------------- main
    def sync(self, spec, entry, cfg, entry_board):
        res = Result()
        entry.setdefault("items", {})
        entry.setdefault("conns", {})
        # ------- frame
        frame = None
        had_state = bool(entry.get("frame_id"))
        if entry.get("frame_id"):
            fr = self.cl.req("GET", "/v2/boards/%s/frames/%s" % (self.bq, entry["frame_id"]), ok404=True)
            if fr is None:
                res.warnings.append("The old frame was deleted in Miro - building a fresh one.")
                entry["items"], entry["conns"], entry["frame_id"] = {}, {}, ""
            else:
                g, p = fr.get("geometry") or {}, fr.get("position") or {}
                frame = {"id": fr["id"], "w": float(g.get("width", spec.w)), "h": float(g.get("height", spec.h)),
                         "cx": float(p.get("x", 0)), "cy": float(p.get("y", 0))}
                cur_title = ((fr.get("data") or {}).get("title")) or ""
                if cur_title == entry.get("title") and cur_title != spec.title:
                    try:
                        self.cl.req("PATCH", "/v2/boards/%s/frames/%s" % (self.bq, fr["id"]), {"data": {"title": spec.title}})
                        entry["title"] = spec.title
                    except MiroError as e:
                        log("title update failed: %s" % e)
        if frame is None:
            # recover a frame we built before but lost track of (state file deleted)
            if not had_state and not entry.get("_no_adopt"):
                try:
                    key = re.search(r"CASE \u00b7 .*? \u00b7 (\S+)", spec.title)
                    if key and key.group(1) != "no":
                        for f in self.list_items({"type": "frame"}):
                            t = ((f.get("data") or {}).get("title")) or ""
                            if t == spec.title:
                                entry.update({"frame_id": f["id"], "title": t, "adopted": True})
                                res.frame_id, res.url = f["id"], board_url(self.bid, f["id"])
                                res.warnings.append("Found this deal's existing frame by its title (local memory was lost). "
                                                    "I did NOT rebuild it, to avoid duplicates. Delete that frame in Miro and run again to rebuild.")
                                return res
                except MiroError as e:
                    log("adopt search failed: %s" % e)
            x, y = self.free_origin(spec.w, spec.h, cfg, entry_board)
            body = {"data": {"title": spec.title, "format": "custom", "type": "freeform"},
                    "style": {"fillColor": "#ffffff"},
                    "position": {"x": round(x + spec.w / 2.0, 1), "y": round(y + spec.h / 2.0, 1)},
                    "geometry": {"width": spec.w, "height": spec.h}}
            try:
                fr = self.cl.req("POST", "/v2/boards/%s/frames" % self.bq, body)
            except MiroError as e:
                if e.kind != "bad":
                    raise
                body["data"]["title"] = spec.title[:60]
                fr = self.cl.req("POST", "/v2/boards/%s/frames" % self.bq, body)
            frame = {"id": fr["id"], "w": spec.w, "h": spec.h, "cx": body["position"]["x"], "cy": body["position"]["y"]}
            entry["frame_id"], entry["title"] = fr["id"], (fr.get("data") or {}).get("title") or body["data"]["title"]
            entry["frame_xy"] = [x, y]
            res.new_frame = True
            self.save()
        res.frame_id, res.url = frame["id"], board_url(self.bid, frame["id"])

        # ------- existing children (one listing instead of one GET per item)
        children, listed = {}, True
        try:
            for it in self.list_items({"parent_item_id": frame["id"]}):
                children[it.get("id")] = it
        except MiroError as e:
            listed = False
            log("child listing failed (%s) - falling back to per-item GET" % e)

        items = [i for i in spec.items if i["kind"] != "circle"]
        circles = {i["key"]: i for i in spec.items if i["kind"] == "circle"}
        total = len(items) + len(spec.conns)
        done = 0
        for it in items:
            done += 1
            self.progress(done, total, it["key"])
            try:
                self._one(it, circles.get("circle." + it["key"]), frame, children, listed, entry, res)
            except AuthError:
                raise
            except MiroError as e:
                if e.kind in ("network", "busy", "forbidden"):
                    res.errors.append("%s: %s" % (it["key"], e))
                    if e.kind in ("forbidden",):
                        raise
                    continue
                res.errors.append("%s: %s" % (it["key"], e))
                log("item %s failed: %s" % (it["key"], e))
            except Exception as e:  # never let one card end the run
                res.errors.append("%s: unexpected %s" % (it["key"], e))
                log("item %s unexpected: %r" % (it["key"], e))
            self.save()

        # ------- connectors
        for c in spec.conns:
            done += 1
            self.progress(done, total, c["key"])
            try:
                ea, eb = entry["items"].get(c["a"]), entry["items"].get(c["b"])
                if not ea or not eb or ea.get("deleted") or eb.get("deleted"):
                    continue
                ce = entry["conns"].get(c["key"])
                if ce and ce.get("a") == ea["id"] and ce.get("b") == eb["id"]:
                    continue
                if ce and ce.get("id"):
                    try:
                        self.cl.req("DELETE", "/v2/boards/%s/connectors/%s" % (self.bq, ce["id"]), ok404=True)
                    except MiroError:
                        pass
                r = self.cl.req("POST", "/v2/boards/%s/connectors" % self.bq, connector_body(c, ea["id"], eb["id"]))
                entry["conns"][c["key"]] = {"id": r["id"], "a": ea["id"], "b": eb["id"]}
                res.conns_created += 1
                self.save()
            except AuthError:
                raise
            except MiroError as e:
                res.errors.append("connector %s: %s" % (c["key"], e))
                log("connector %s failed: %s" % (c["key"], e))
            except Exception as e:
                res.errors.append("connector %s: unexpected %s" % (c["key"], e))
        return res

    def _one(self, it, circle_spec, frame, children, listed, entry, res):
        key = it["key"]
        e = entry["items"].get(key)
        cur = None
        if e and not e.get("deleted"):
            cur = children.get(e["id"])
            if cur is None and not listed:
                cur = self.cl.req("GET", "/v2/boards/%s/shapes/%s" % (self.bq, e["id"]), ok404=True)
            if cur is None:
                if self.restore:
                    e = None
                else:
                    e["deleted"] = True
                    res.skipped_deleted += 1
                    return
        elif e and e.get("deleted"):
            if self.restore:
                e = None
            else:
                res.skipped_deleted += 1
                return
        if e is None:
            # new item (circle goes first so it sits behind the card)
            if it.get("status_kind") == "person" and it.get("status") == "MISSING" and circle_spec is not None:
                self.person_circle(key, None, frame, res, entry, spec_circle=circle_spec)
            r = self.create_shape(it, frame, res, entry)
            content = ((r.get("data") or {}).get("content")) or it["html"]
            entry["items"][key] = {"id": r["id"], "norm": norm_text(content), "spec": it["spec_hash"], "kind": it["kind"],
                                   "applied": it.get("status")}
            if self.restore and entry["items"].get(key):
                res.restored += 1
            else:
                res.created += 1
            return
        # existing: refresh text only if the user has not touched it
        data = cur.get("data") or {}
        cur_content = data.get("content", "")
        if norm_text(cur_content) == e.get("norm"):
            if it["spec_hash"] != e.get("spec"):
                r = self.cl.req("PATCH", "/v2/boards/%s/shapes/%s" % (self.bq, e["id"]), {"data": {"content": it["html"]}})
                e["norm"] = norm_text(((r.get("data") or {}).get("content")) or it["html"])
                e["spec"] = it["spec_hash"]
                res.updated += 1
                cur_content = it["html"]
            else:
                res.unchanged += 1
        else:
            res.kept += 1
        # status colours follow the STATUS: line (what is on the board now)
        if it.get("status_kind"):
            kind = it["status_kind"]
            st = parse_status(cur_content, kind) or e.get("applied") or it.get("status")
            if st != e.get("applied"):
                sty = style_for(kind, st)
                if sty:
                    self.cl.req("PATCH", "/v2/boards/%s/shapes/%s" % (self.bq, e["id"]),
                                {"style": {"fillColor": sty[0], "borderColor": sty[1]}})
                    e["applied"] = st
                    res.recolored += 1
            if kind == "person":
                pos, geo = cur.get("position") or {}, cur.get("geometry") or {}
                if st == "MISSING":
                    self.person_circle(key, (float(pos.get("x", 0)), float(pos.get("y", 0)), float(geo.get("width", it["w"])),
                                             float(geo.get("height", it["h"]))), frame, res, entry)
                else:
                    self.drop_circle(key, entry)
