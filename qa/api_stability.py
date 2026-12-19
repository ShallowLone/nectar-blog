#!/usr/bin/env python3
"""
NECTAR 博客 — API 稳定性测试蜂（tester-api）

职责：只测试、不改产品代码。默认流程：
  1. 在独立端口 8899 + 临时数据库 /tmp/nectar-qa-api/qa.db 上 seed 干净种子数据并启动后端；
  2. 对生产 http://localhost:8787 做只读基础/静态/SPA 检查（不产生写操作）；
  3. 在独立实例上执行 B–J 全部读写/鉴权/CRUD/错误处理/并发/持久化测试；
  4. 清理临时数据与进程，输出 qa/evidence/api-results.json 与清晰的 PASS/FAIL 日志。

用法：
  python3 qa/api_stability.py
  python3 qa/api_stability.py --no-prod                 # 跳过生产只读检查
  python3 qa/api_stability.py --prod-url http://localhost:8787 --port 8899
  python3 qa/api_stability.py --base-url http://127.0.0.1:8899   # 对已启动的“一次性、干净种子”实例执行 B–I（跳过自起/seed/重启测试 J）

退出码：全部检查通过为 0，否则非 0。
"""

from __future__ import annotations

import argparse
import base64
import concurrent.futures
import datetime as dt
import hashlib
import hmac
import json
import math
import os
import re
import shutil
import signal
import socket
import sqlite3
import statistics
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE_DIR = ROOT / "qa" / "evidence"
RESULTS_PATH = EVIDENCE_DIR / "api-results.json"
SERVER_LOG_PATH = EVIDENCE_DIR / "api-isolated-server.log"
TMP_DIR = Path("/tmp/nectar-qa-api")
TMP_DB_PATH = TMP_DIR / "qa.db"
DEFAULT_PORT = 8899
DEFAULT_PROD_URL = "http://localhost:8787"
DEFAULT_PASSWORD = "honeycomb"
DEFAULT_SESSION_SECRET = "nectar-local-dev-secret"
NODE_BIN = "node"
DB_PATH_DEFAULT = ROOT / "backend" / "data" / "nectar.db"
GALLERY_MANIFEST_PATH = ROOT / "shared" / "gallery.json"
DIST_GALLERY_DIR = ROOT / "frontend" / "dist" / "images" / "gallery"

# ---------------------------------------------------------------------------
# 契约真值表（来自 API_CONTRACT.md）
# ---------------------------------------------------------------------------

GAMES = [
    ("pgr", "Punishing: Gray Raven", "PGR", "Kuro Games", 2019, "#E5484D", 3),
    ("wuwa", "Wuthering Waves", "WuWa", "Kuro Games", 2024, "#1E9E8A", 3),
    ("genshin", "Genshin Impact", "Genshin", "HoYoverse", 2020, "#C98A2E", 2),
    ("hsr", "Honkai: Star Rail", "HSR", "HoYoverse", 2023, "#6F5BD3", 2),
    ("zzz", "Zenless Zone Zero", "ZZZ", "HoYoverse", 2024, "#A8C63A", 2),
]
GAME_IDS = [g[0] for g in GAMES]
GAME_POST_COUNTS = {g[0]: g[6] for g in GAMES}

SEED_POSTS = [
    {
        "slug": "the-long-winter-of-babylonia",
        "game": "pgr",
        "cover": "/images/gallery/pgr-cover.jpg",
        "title": "The Long Winter of Babylonia: How Punishing: Gray Raven Turned Bleakness Into Tenderness",
        "author": "Mira Voss",
        "authorRole": "Editor-at-Large",
        "readTime": 8,
        "featured": True,
        "tags": ["Cover Story", "Narrative", "PGR"],
        "views": 864,
        "likes": 72,
        "createdAt": "2026-12-18T09:00:00.000Z",
        "commentCount": 2,
    },
    {
        "slug": "beyond-the-tides-wuthering-waves",
        "game": "wuwa",
        "cover": "/images/gallery/wuwa-cover.jpg",
        "title": "Beyond the Tides: The Quiet Confidence of Wuthering Waves",
        "author": "Ren Isobe",
        "authorRole": "Features Writer",
        "readTime": 7,
        "featured": True,
        "tags": ["Worldbuilding", "Open World", "WuWa"],
        "views": 731,
        "likes": 58,
        "createdAt": "2026-12-17T09:00:00.000Z",
        "commentCount": 2,
    },
    {
        "slug": "penacony-after-dark",
        "game": "hsr",
        "cover": "/images/gallery/hsr-penacony.jpg",
        "title": "Penacony After Dark: A City That Dreams in Neon",
        "author": "Sable Quinn",
        "authorRole": "Culture Critic",
        "readTime": 6,
        "featured": True,
        "tags": ["Travelogue", "Penacony", "HSR"],
        "views": 688,
        "likes": 51,
        "createdAt": "2026-12-16T09:00:00.000Z",
        "commentCount": 1,
    },
    {
        "slug": "the-quiet-radicalism-of-teyvat",
        "game": "genshin",
        "cover": "/images/gallery/genshin-cover.jpg",
        "title": "The Quiet Radicalism of Genshin Impact's Smallest Stories",
        "author": "Mira Voss",
        "authorRole": "Editor-at-Large",
        "readTime": 6,
        "featured": False,
        "tags": ["Essay", "Teyvat", "Genshin"],
        "views": 542,
        "likes": 44,
        "createdAt": "2026-12-15T09:00:00.000Z",
        "commentCount": 0,
    },
    {
        "slug": "new-eridu-style-guide",
        "game": "zzz",
        "cover": "/images/gallery/zzz-cover.jpg",
        "title": "New Eridu Style Guide: Streetwear, Static, and the Swagger of Zenless Zone Zero",
        "author": "Juno Park",
        "authorRole": "Style Editor",
        "readTime": 5,
        "featured": False,
        "tags": ["Style", "New Eridu", "ZZZ"],
        "views": 498,
        "likes": 39,
        "createdAt": "2026-12-14T09:00:00.000Z",
        "commentCount": 0,
    },
    {
        "slug": "gray-raven-crew-field-guide",
        "game": "pgr",
        "cover": "/images/gallery/pgr-crew.jpg",
        "title": "From Construct to Comrade: A Field Guide to the Gray Raven Crew",
        "author": "Kael Arden",
        "authorRole": "Staff Writer",
        "readTime": 5,
        "featured": False,
        "tags": ["Guide", "Characters", "PGR"],
        "views": 421,
        "likes": 31,
        "createdAt": "2026-12-13T09:00:00.000Z",
        "commentCount": 0,
    },
    {
        "slug": "combat-as-choreography",
        "game": "wuwa",
        "cover": "/images/gallery/wuwa-combat.jpg",
        "title": "Combat as Choreography: Why Wuthering Waves Feels Different in the Hands",
        "author": "Ren Isobe",
        "authorRole": "Features Writer",
        "readTime": 6,
        "featured": False,
        "tags": ["Craft", "Combat", "WuWa"],
        "views": 377,
        "likes": 35,
        "createdAt": "2026-12-12T09:00:00.000Z",
        "commentCount": 0,
    },
    {
        "slug": "seven-tracks-for-the-astral-express",
        "game": "hsr",
        "cover": "/images/gallery/hsr-express.jpg",
        "title": "The Trailblazer's Playlist: Seven Tracks for the Astral Express",
        "author": "Sable Quinn",
        "authorRole": "Culture Critic",
        "readTime": 4,
        "featured": False,
        "tags": ["Culture", "Music", "HSR"],
        "views": 310,
        "likes": 27,
        "createdAt": "2026-12-11T09:00:00.000Z",
        "commentCount": 0,
    },
    {
        "slug": "teyvats-table",
        "game": "genshin",
        "cover": "/images/gallery/genshin-teyvat.jpg",
        "title": "Teyvat's Table: What Genshin's Food Says About Its People",
        "author": "Juno Park",
        "authorRole": "Style Editor",
        "readTime": 4,
        "featured": False,
        "tags": ["Culture", "Food", "Genshin"],
        "views": 286,
        "likes": 23,
        "createdAt": "2026-12-10T09:00:00.000Z",
        "commentCount": 0,
    },
    {
        "slug": "ridu-after-hours",
        "game": "zzz",
        "cover": "/images/gallery/zzz-street.jpg",
        "title": "Ridu After Hours: A Late-Night Walk Through Sixth Street",
        "author": "Juno Park",
        "authorRole": "Style Editor",
        "readTime": 5,
        "featured": False,
        "tags": ["City Guide", "New Eridu", "ZZZ"],
        "views": 244,
        "likes": 19,
        "createdAt": "2026-12-09T09:00:00.000Z",
        "commentCount": 0,
    },
    {
        "slug": "crimson-weave-and-other-reasons",
        "game": "pgr",
        "cover": "/images/gallery/pgr-crimson.jpg",
        "title": "Crimson Weave and Other Reasons We Still Log In",
        "author": "Kael Arden",
        "authorRole": "Staff Writer",
        "readTime": 4,
        "featured": False,
        "tags": ["Patch Notes", "Combat", "PGR"],
        "views": 208,
        "likes": 17,
        "createdAt": "2026-12-08T09:00:00.000Z",
        "commentCount": 0,
    },
    {
        "slug": "the-shorekeepers-garden",
        "game": "wuwa",
        "cover": "/images/gallery/wuwa-shorekeeper.jpg",
        "title": "The Shorekeeper's Garden: Notes on Grace, Grief, and the Black Shores",
        "author": "Ren Isobe",
        "authorRole": "Features Writer",
        "readTime": 5,
        "featured": False,
        "tags": ["Character Study", "Black Shores", "WuWa"],
        "views": 192,
        "likes": 21,
        "createdAt": "2026-12-07T09:00:00.000Z",
        "commentCount": 0,
    },
]
SEED_SLUGS = [p["slug"] for p in SEED_POSTS]
SEED_BY_SLUG = {p["slug"]: p for p in SEED_POSTS}
INLINE_IMAGES = {
    "the-long-winter-of-babylonia": "![Liv in the snowbound city](/images/gallery/pgr-liv.jpg)",
    "beyond-the-tides-wuthering-waves": "![The open world of Wuthering Waves](/images/gallery/wuwa-world.jpg)",
    "penacony-after-dark": "![Acheron in the neon hush of Penacony](/images/gallery/hsr-acheron.jpg)",
    "the-quiet-radicalism-of-teyvat": "![The landscapes of Natlan](/images/gallery/genshin-natlan.jpg)",
    "new-eridu-style-guide": "![Anby on the streets of New Eridu](/images/gallery/zzz-anby.jpg)",
}

GROUP_TITLES = {
    "S": "测试环境准备（独立实例/seed）",
    "A": "生产只读：健康、静态/SPA 与数据同步",
    "B": "只读公共 API：Health / Games / Posts",
    "C": "Gallery",
    "D": "点赞",
    "E": "评论",
    "F": "订阅",
    "G": "鉴权与 Studio CRUD",
    "H": "错误处理与安全",
    "I": "并发与负载",
    "J": "持久化与重启",
    "Z": "执行完整性",
}

MALFORMED_MARKERS = [
    "<html",
    "<!doctype",
    "at object.",
    "at module.",
    "at function.",
    "/workspace",
    "node_modules",
    "sqlite_busy",
    "unhandled error",
]


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_iso(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:
        return None


def trunc(value, limit=700):
    """把任意对象裁剪成适合写入 JSON/日志的短表示。"""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    try:
        if isinstance(value, str):
            text = value
        else:
            text = json.dumps(value, ensure_ascii=False, sort_keys=False)
    except Exception:
        text = repr(value)
    if len(text) > limit:
        return text[:limit] + f"…(+{len(text) - limit} chars)"
    return text


def short_body(resp, limit=260):
    try:
        return trunc(resp.text, limit)
    except Exception:
        return "<no body>"


def jbody(resp):
    try:
        return resp.json(), None
    except Exception as exc:  # noqa: BLE001
        return None, f"{type(exc).__name__}: {exc}; body={short_body(resp, 160)}"


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def C(ok, expected=None, actual=None, **extra):
    out = {"ok": bool(ok), "expected": expected, "actual": actual}
    out.update(extra)
    return out


def http_summary(resp):
    return {"status": resp.status_code, "contentType": resp.headers.get("content-type", ""), "body": short_body(resp)}


def percentile_nearest_rank(sorted_values, p):
    if not sorted_values:
        return None
    idx = max(0, min(len(sorted_values) - 1, math.ceil(p * len(sorted_values)) - 1))
    return sorted_values[idx]


def latency_stats(latencies):
    if not latencies:
        return {"count": 0}
    s = sorted(latencies)
    return {
        "count": len(s),
        "minMs": round(s[0], 3),
        "medianMs": round(percentile_nearest_rank(s, 0.5), 3),
        "p95Ms": round(percentile_nearest_rank(s, 0.95), 3),
        "maxMs": round(s[-1], 3),
        "meanMs": round(sum(s) / len(s), 3),
        "p95Method": "nearest-rank",
    }


def port_open(port, host="127.0.0.1"):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        return sock.connect_ex((host, port)) == 0


def wait_health(base_url, timeout=15.0):
    deadline = time.time() + timeout
    last_err = None
    while time.time() < deadline:
        try:
            r = requests.get(base_url.rstrip("/") + "/api/health", timeout=1.0)
            if r.status_code == 200:
                return True, None
            last_err = f"HTTP {r.status_code}"
        except Exception as exc:  # noqa: BLE001
            last_err = f"{type(exc).__name__}: {exc}"
        time.sleep(0.12)
    return False, last_err


def db_query_one(db_path, sql, params=()):
    con = sqlite3.connect(str(db_path), timeout=5)
    try:
        cur = con.execute(sql, params)
        return cur.fetchone()
    finally:
        con.close()


def mode_tag(port):
    return f"qa-{port}"


# ---------------------------------------------------------------------------
# 结果记录器
# ---------------------------------------------------------------------------


class Recorder:
    def __init__(self):
        self.group_titles = dict(GROUP_TITLES)
        self.checks = []
        self.notes = []

    def check(self, gid, cid, name, fn):
        started = time.perf_counter()
        try:
            res = fn()
            if isinstance(res, dict):
                ok = bool(res.get("ok"))
                expected = res.get("expected")
                actual = res.get("actual")
                extra = {k: v for k, v in res.items() if k not in ("ok", "expected", "actual")}
            elif isinstance(res, tuple):
                vals = list(res) + [None, None, None]
                ok, expected, actual, extra = bool(vals[0]), vals[1], vals[2], {}
            else:
                ok, expected, actual, extra = bool(res), None, None, {}
            err = None
        except Exception as exc:  # noqa: BLE001
            ok, expected, actual, extra = False, None, None, {}
            err = f"{type(exc).__name__}: {exc}"
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        entry = {
            "id": cid,
            "group": gid,
            "name": name,
            "status": "PASS" if ok else "FAIL",
            "expected": trunc(expected),
            "actual": trunc(actual),
            "durationMs": elapsed_ms,
        }
        if err:
            entry["error"] = err
        for k, v in extra.items():
            entry[k] = trunc(v)
        self.checks.append(entry)
        if ok:
            print(f"[PASS] {cid} {name} ({elapsed_ms} ms)")
        else:
            tail = f" | expected={trunc(expected, 300)!r} actual={trunc(actual, 300)!r}"
            if err:
                tail += f" error={err}"
            print(f"[FAIL] {cid} {name}{tail}")
        return ok

    def note(self, gid, name, detail):
        self.notes.append({"group": gid, "name": name, "detail": trunc(detail, 3000)})
        print(f"[INFO] {name}: {trunc(detail, 220)}")

    def group_stats(self):
        out = {}
        for gid, title in self.group_titles.items():
            gs = [c for c in self.checks if c["group"] == gid]
            if not gs:
                continue
            out[gid] = {
                "title": title,
                "total": len(gs),
                "passed": sum(1 for c in gs if c["status"] == "PASS"),
                "failed": sum(1 for c in gs if c["status"] == "FAIL"),
            }
        return out

    def summary(self):
        total = len(self.checks)
        passed = sum(1 for c in self.checks if c["status"] == "PASS")
        failed = total - passed
        return {
            "total": total,
            "passed": passed,
            "failed": failed,
            "groups": self.group_stats(),
            "failedChecks": [
                {"id": c["id"], "name": c["name"], "expected": c["expected"], "actual": c["actual"], "error": c.get("error")}
                for c in self.checks
                if c["status"] == "FAIL"
            ],
        }


# ---------------------------------------------------------------------------
# HTTP 客户端
# ---------------------------------------------------------------------------

_UNSET = object()


class HttpClient:
    def __init__(self, base_url, timeout=15):
        self.base = base_url.rstrip("/")
        self.timeout = timeout
        self.error_log = []
        self.request_count = 0
        self.s = None
        self.reset()

    def reset(self):
        """重建 Session（服务端重启后丢弃旧 keep-alive 连接）。"""
        if self.s is not None:
            try:
                self.s.close()
            except Exception:  # noqa: BLE001
                pass
        self.s = requests.Session()
        adapter = requests.adapters.HTTPAdapter(pool_connections=32, pool_maxsize=32)
        self.s.mount("http://", adapter)
        self.s.mount("https://", adapter)

    def request(self, method, path, *, headers=None, json_body=_UNSET, data=None, params=None, timeout=None):
        url = path if path.startswith("http") else self.base + path
        kw = {"timeout": timeout or self.timeout}
        if headers is not None:
            kw["headers"] = headers
        if json_body is not _UNSET:
            kw["json"] = json_body
        if data is not None:
            kw["data"] = data
        if params is not None:
            kw["params"] = params
        self.request_count += 1
        resp = self.s.request(method, url, **kw)
        if resp.status_code >= 400:
            self.error_log.append(
                {
                    "method": method,
                    "url": url,
                    "status": resp.status_code,
                    "contentType": resp.headers.get("content-type", ""),
                    "body": resp.text[:2000],
                }
            )
        return resp

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, **kw):
        return self.request("POST", path, **kw)

    def put(self, path, **kw):
        return self.request("PUT", path, **kw)

    def delete(self, path, **kw):
        return self.request("DELETE", path, **kw)

    def options(self, path, **kw):
        return self.request("OPTIONS", path, **kw)


# ---------------------------------------------------------------------------
# 被测服务管理
# ---------------------------------------------------------------------------


class ServerManager:
    def __init__(self, port, db_path, log_path):
        self.port = port
        self.db_path = db_path
        self.log_path = log_path
        self.proc = None
        self.log_handle = None
        self.starts = []
        self.stops = []
        self.seed_runs = []

    def base_url(self):
        return f"http://127.0.0.1:{self.port}"

    def read_log(self):
        try:
            return self.log_path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            return ""

    def reset_log(self):
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_path.write_text("", encoding="utf-8")

    def seed(self):
        env = os.environ.copy()
        env["DB_PATH"] = str(self.db_path)
        proc = subprocess.run(
            [NODE_BIN, "--disable-warning=ExperimentalWarning", "backend/src/seed.js"],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=90,
        )
        run = {
            "returncode": proc.returncode,
            "stdout": proc.stdout.strip(),
            "stderr": proc.stderr.strip(),
            "at": now_iso(),
        }
        self.seed_runs.append(run)
        return proc

    def start(self, wait_timeout=15.0):
        env = os.environ.copy()
        env["PORT"] = str(self.port)
        env["DB_PATH"] = str(self.db_path)
        env.pop("STUDIO_PASSWORD", None)
        env.pop("SESSION_SECRET", None)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_handle = open(self.log_path, "ab", buffering=0)
        self.log_handle.write(f"\n===== START {now_iso()} PORT={self.port} DB={self.db_path} =====\n".encode())
        self.proc = subprocess.Popen(
            [NODE_BIN, "--disable-warning=ExperimentalWarning", "backend/src/server.js"],
            cwd=str(ROOT),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=self.log_handle,
            stderr=subprocess.STDOUT,
        )
        self.starts.append({"at": now_iso(), "pid": self.proc.pid})
        deadline = time.time() + wait_timeout
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(
                    f"服务进程提前退出 rc={self.proc.returncode}; log_tail={self.read_log()[-800:]!r}"
                )
            try:
                r = requests.get(self.base_url() + "/api/health", timeout=1.0)
                if r.status_code == 200:
                    return True
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.12)
        raise RuntimeError(f"服务在 {wait_timeout}s 内未就绪; log_tail={self.read_log()[-800:]!r}")

    def stop(self, sig=signal.SIGTERM, timeout=8.0):
        if self.proc is None:
            return {"already_stopped": True}
        t0 = time.perf_counter()
        pid = self.proc.pid
        self.proc.send_signal(sig)
        killed = False
        try:
            rc = self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            killed = True
            self.proc.kill()
            rc = self.proc.wait(timeout=3)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        if self.log_handle is not None:
            try:
                self.log_handle.write(f"\n===== STOP {now_iso()} rc={rc} elapsed_ms={elapsed_ms} =====\n".encode())
                self.log_handle.close()
            except Exception:  # noqa: BLE001
                pass
            self.log_handle = None
        self.proc = None
        info = {
            "at": now_iso(),
            "pid": pid,
            "signal": signal.Signals(sig).name if hasattr(signal, "Signals") else str(sig),
            "returncode": rc,
            "elapsedMs": elapsed_ms,
            "killed": killed,
        }
        self.stops.append(info)
        return info


# ---------------------------------------------------------------------------
# 测试上下文
# ---------------------------------------------------------------------------


class Ctx:
    def __init__(self, mode, base_url, prod_url, port, db_path, timeout=15):
        self.mode = mode  # 'self' | 'base-url'
        self.base = base_url.rstrip("/")
        self.prod = prod_url.rstrip("/") if prod_url else None
        self.port = port
        self.db_path = db_path
        self.can_db = mode == "self"
        self.client = HttpClient(self.base, timeout=timeout)
        self.prod_client = HttpClient(self.prod, timeout=timeout) if self.prod else None
        self.runid = time.strftime("%m%d%H%M%S") + f"{int(time.time() * 1000) % 1000:03d}"
        self.token = None
        self.created_ids = set()
        self.fixture = None
        self.draft = None
        self.minimal = None
        self._details = None
        self.metrics = {}
        self.seed_default_stat_before = None

    # ---- auth ----
    def auth(self, token=None):
        tok = token if token is not None else self.token
        return {"Authorization": f"Bearer {tok}"}

    def login(self, password=DEFAULT_PASSWORD):
        r = self.client.post("/api/auth/login", json_body={"password": password})
        data, err = jbody(r)
        if r.status_code == 200 and isinstance(data, dict) and isinstance(data.get("token"), str):
            self.token = data["token"]
        return r, data, err

    # ---- posts bookkeeping ----
    def adopt(self, post):
        if isinstance(post, dict) and is_int(post.get("id")):
            self.created_ids.add(post["id"])
        return post

    def delete_post(self, pid):
        r = self.client.delete(f"/api/posts/{pid}", headers=self.auth())
        if r.status_code in (204, 404):
            self.created_ids.discard(pid)
        return r

    # ---- seed details cache ----
    def seed_details(self):
        if self._details is None:
            details = {}
            for p in SEED_POSTS:
                slug = p["slug"]
                r = self.client.get(f"/api/posts/{slug}")
                if r.status_code != 200:
                    raise AssertionError(f"GET /api/posts/{slug} -> HTTP {r.status_code}")
                details[slug] = r.json()
            self._details = details
        return self._details

    # ---- db ----
    def db_one(self, sql, params=()):
        return db_query_one(self.db_path, sql, params)


# ---------------------------------------------------------------------------
# S: 测试环境准备（独立实例）
# ---------------------------------------------------------------------------


def ensure_fixtures(ctx, rec):
    """登录并创建 published fixture + draft，供 D/E/G/H/I 使用。"""
    r, data, err = ctx.login()
    if r.status_code != 200 or not ctx.token:
        raise RuntimeError(f"fixture 登录失败: HTTP {r.status_code} {short_body(r)}")
    body = (
        "## Fixture\n\n"
        "This is a disposable test article created by the NECTAR QA API stability script "
        "for likes, comments and concurrency checks.\n\n"
        "- item one\n"
        "- item two\n\n"
        "> Disposable fixture content, safe to delete.\n"
    )
    fixture_payload = {
        "title": f"QA API Stability Fixture {ctx.runid}",
        "excerpt": "Disposable published fixture post used by the API stability harness.",
        "body": body,
        "game": "pgr",
        "slug": f"qa-api-fixture-{ctx.runid}",
        "status": "published",
        "tags": ["QA Fixture"],
        "author": "QA Harness",
        "authorRole": "Automation",
        "readTime": 3,
    }
    r = ctx.client.post("/api/posts", json_body=fixture_payload, headers=ctx.auth())
    data, err = jbody(r)
    if r.status_code != 201 or not isinstance(data, dict) or not isinstance(data.get("post"), dict):
        raise RuntimeError(f"创建 fixture 失败: HTTP {r.status_code} {short_body(r)}")
    ctx.fixture = ctx.adopt(data["post"])

    draft_payload = {
        "title": f"QA API Hidden Draft {ctx.runid}",
        "excerpt": "Disposable hidden draft used by the API stability harness.",
        "body": body + "\nDraft only.\n",
        "game": "wuwa",
        "slug": f"qa-api-draft-{ctx.runid}",
        "status": "draft",
    }
    r = ctx.client.post("/api/posts", json_body=draft_payload, headers=ctx.auth())
    data, err = jbody(r)
    if r.status_code != 201 or not isinstance(data, dict) or not isinstance(data.get("post"), dict):
        raise RuntimeError(f"创建 draft fixture 失败: HTTP {r.status_code} {short_body(r)}")
    ctx.draft = ctx.adopt(data["post"])
    rec.note(
        "D",
        "测试夹具（fixture）",
        f"published id={ctx.fixture['id']} slug={ctx.fixture['slug']}; draft id={ctx.draft['id']} slug={ctx.draft['slug']}",
    )


# ---------------------------------------------------------------------------
# A: 生产只读检查
# ---------------------------------------------------------------------------


def section_a(ctx, rec):
    gid = "A"
    if ctx.prod_client is None:
        rec.note(gid, "生产只读检查已跳过", "--no-prod 生效，未检查生产站")
        return

    home_holder = {}

    def a01():
        r = ctx.prod_client.get("/api/health")
        d, err = jbody(r)
        counts = d.get("counts") if isinstance(d, dict) else None
        keys = ["posts", "published", "drafts", "comments", "gallery", "subscribers"]
        num_ok = isinstance(counts, dict) and all(is_int(counts.get(k)) and counts.get(k) >= 0 for k in keys)
        ts = parse_iso(d.get("timestamp")) if isinstance(d, dict) else None
        uptime_ok = isinstance(d, dict) and is_num(d.get("uptime")) and d.get("uptime") >= 0
        counts_ok = num_ok and counts["published"] + counts["drafts"] == counts["posts"] and counts["published"] <= counts["posts"]
        ok = (
            r.status_code == 200
            and err is None
            and isinstance(d, dict)
            and d.get("status") == "ok"
            and d.get("service") == "nectar-api"
            and isinstance(d.get("version"), str)
            and bool(d.get("version"))
            and uptime_ok
            and ts is not None
            and d.get("database") == "connected"
            and counts_ok
        )
        return C(
            ok,
            expected="200 JSON；status=ok, service=nectar-api, uptime 数字>=0, timestamp ISO, database=connected, counts 六项数字且 published+drafts=posts",
            actual={"http": r.status_code, "error": err, "body": d},
        )

    rec.check(gid, "A01", "生产 /api/health 200 且字段/类型/计数自洽", a01)

    def a02():
        r = ctx.prod_client.get("/")
        home_holder["html"] = r.text
        low = r.text.lower()
        ok = (
            r.status_code == 200
            and "text/html" in r.headers.get("content-type", "").lower()
            and "<!doctype html" in low
            and '<div id="root">' in low
        )
        return C(ok, expected="200 text/html，含 <!doctype html> 与 <div id=\"root\">", actual=http_summary(r))

    rec.check(gid, "A02", "生产 GET / 返回 200 HTML", a02)

    def a03():
        home = home_holder.get("html")
        if not home:
            home = ctx.prod_client.get("/").text
        routes = [
            "/journal",
            "/gallery",
            "/studio",
            "/journal/the-long-winter-of-babylonia",
            f"/this-route-does-not-exist-{ctx.runid}",
        ]
        cases = []
        for path in routes:
            r = ctx.prod_client.get(path)
            ok = (
                r.status_code == 200
                and "text/html" in r.headers.get("content-type", "").lower()
                and '<div id="root">' in r.text.lower()
                and r.text == home
            )
            cases.append((path, ok, {"http": r.status_code, "ct": r.headers.get("content-type"), "sameAsHome": r.text == home}))
        bad = [(p, v) for p, ok, v in cases if not ok]
        return C(not bad, expected="全部 200 HTML 且与 / 返回同一 SPA index.html", actual={"checked": cases if bad else len(cases), "failed": bad})

    rec.check(gid, "A03", "生产 SPA 客户端路由回退 index.html（含随机不存在路径）", a03)

    def a04():
        r = ctx.prod_client.get("/api/nope")
        d, err = jbody(r)
        ct = r.headers.get("content-type", "").lower()
        ok = (
            r.status_code == 404
            and "application/json" in ct
            and err is None
            and isinstance(d, dict)
            and isinstance(d.get("error"), str)
            and "html" not in ct
        )
        return C(ok, expected="404 application/json（非 HTML）", actual=http_summary(r))

    rec.check(gid, "A04", "生产 /api/nope 返回 JSON 404 而非 HTML", a04)

    def a05():
        targets = ["/api/health", "/journal"]
        cases = []
        for path in targets:
            r = ctx.prod_client.get(path)
            h = {k.lower(): v for k, v in r.headers.items()}
            ok = (
                "x-powered-by" not in h
                and h.get("x-content-type-options", "").lower() == "nosniff"
                and "access-control-allow-origin" in h
            )
            cases.append((path, ok, {"status": r.status_code, "x-powered-by": h.get("x-powered-by"), "nosniff": h.get("x-content-type-options"), "cors": h.get("access-control-allow-origin")}))
        bad = [(p, v) for p, ok, v in cases if not ok]
        return C(not bad, expected="无 x-powered-by；x-content-type-options=nosniff；存在 access-control-allow-origin", actual={"cases": cases, "failed": bad})

    rec.check(gid, "A05", "生产响应头无 x-powered-by 且有 nosniff/CORS", a05)

    def a06():
        problems = []
        health = ctx.prod_client.get("/api/health")
        hd, herr = jbody(health)
        counts = hd.get("counts") if isinstance(hd, dict) else None
        expected_counts = {"posts": 12, "published": 12, "drafts": 0, "comments": 5, "gallery": 37, "subscribers": 0}
        if health.status_code != 200 or herr is not None or counts != expected_counts:
            problems.append({"health": {"http": health.status_code, "err": herr, "counts": counts, "expected": expected_counts}})
        checked = 0
        penacony = None
        for p in SEED_POSTS:
            slug = p["slug"]
            r = ctx.prod_client.get(f"/api/posts/{slug}")
            d, err = jbody(r)
            if r.status_code != 200 or err is not None or not isinstance(d, dict):
                problems.append({"slug": slug, "http": r.status_code, "err": err})
                continue
            checked += 1
            if slug == "penacony-after-dark":
                penacony = {"cover": d.get("cover"), "inlineOk": INLINE_IMAGES[slug] in (d.get("body") or "")}
            for k in ("title", "game", "cover", "author", "authorRole", "readTime", "featured", "tags", "views", "likes", "commentCount"):
                if d.get(k) != p[k]:
                    problems.append({"slug": slug, "field": k, "actual": d.get(k), "expected": p[k]})
            if d.get("status") != "published":
                problems.append({"slug": slug, "status": d.get("status")})
            md = INLINE_IMAGES.get(slug)
            if md and md not in (d.get("body") or ""):
                problems.append({"slug": slug, "inlineImageMissing": md})
        return C(
            not problems,
            expected={"counts": expected_counts, "postsChecked": 12, "penaconyCover": "/images/gallery/hsr-penacony.jpg", "penaconyInline": INLINE_IMAGES["penacony-after-dark"]},
            actual={"checked": checked, "penacony": penacony, "problems": problems[:20], "problemCount": len(problems)},
        )

    rec.check(gid, "A06", "生产 8787 健康计数与 12 篇种子内容已同步最新契约（penacony 封面/内联图）", a06)

    def a07():
        manifest = load_manifest()
        problems = []
        r = ctx.prod_client.get("/api/gallery")
        d, err = jbody(r)
        items = d.get("items") if isinstance(d, dict) else None
        if r.status_code != 200 or err is not None or not isinstance(d, dict):
            problems.append({"http": r.status_code, "err": err})
        else:
            if d.get("total") != len(manifest) or not isinstance(items, list) or len(items) != len(manifest):
                problems.append({"total": d.get("total"), "len": len(items) if isinstance(items, list) else None, "expected": len(manifest)})
            else:
                for i, (got, want) in enumerate(zip(items, manifest)):
                    if got != want:
                        diffs = {k: {"actual": got.get(k), "expected": want.get(k)} for k in want if got.get(k) != want.get(k)}
                        problems.append({"index": i, "file": want["file"], "diffs": diffs})
        hsr_want = [it for it in manifest if it["game"] == "hsr"]
        hsr = ctx.prod_client.get("/api/gallery", params={"game": "hsr"})
        hd, herr = jbody(hsr)
        hitems = hd.get("items") if isinstance(hd, dict) else None
        if hsr.status_code != 200 or herr is not None or not isinstance(hd, dict) or hd.get("total") != len(hsr_want) or hitems != hsr_want:
            problems.append(
                {
                    "game": "hsr",
                    "http": hsr.status_code,
                    "err": herr,
                    "total": hd.get("total") if isinstance(hd, dict) else None,
                    "expected": len(hsr_want),
                    "files": [x.get("file") for x in hitems] if isinstance(hitems, list) else None,
                }
            )
        spot = {}
        if isinstance(items, list):
            by_file = {it.get("file"): it for it in items if isinstance(it, dict)}
            for file_, expected_title in [
                ("pgr-cover.jpg", "Dusk on the Broken Overpass"),
                ("wuwa-cover.jpg", "The Cast Before the Lament"),
                ("hsr-penacony.jpg", "Golden Hour over Penacony"),
                ("hsr-acheron.jpg", "Acheron: Violet Stillness"),
            ]:
                got = by_file.get(file_) or {}
                spot[file_] = {"title": got.get("title"), "credit": got.get("credit")}
                if got.get("title") != expected_title:
                    problems.append({"file": file_, "title": got.get("title"), "expectedTitle": expected_title})
        return C(
            not problems,
            expected={"total": len(manifest), "exactManifest": True, "hsrCount": len(hsr_want), "hsrFiles": [x["file"] for x in hsr_want], "spotTitles": True},
            actual={"problems": problems[:20], "problemCount": len(problems), "spot": spot},
        )

    rec.check(gid, "A07", "生产 /api/gallery 37 条及 ?game=hsr 与 shared/gallery.json 逐字段一致（真实标题/credit）", a07)


# ---------------------------------------------------------------------------
# B: 公共只读 API
# ---------------------------------------------------------------------------


def section_b(ctx, rec):
    gid = "B"
    c = ctx.client

    def b01():
        r = c.get("/api/health")
        d, err = jbody(r)
        expected_counts = {"posts": 12, "published": 12, "drafts": 0, "comments": 5, "gallery": 37, "subscribers": 0}
        counts = d.get("counts") if isinstance(d, dict) else None
        ts = parse_iso(d.get("timestamp")) if isinstance(d, dict) else None
        ok = (
            r.status_code == 200
            and err is None
            and isinstance(d, dict)
            and d.get("status") == "ok"
            and d.get("service") == "nectar-api"
            and d.get("version") == "1.0.0"
            and is_num(d.get("uptime"))
            and d.get("uptime") >= 0
            and ts is not None
            and d.get("database") == "connected"
            and counts == expected_counts
        )
        return C(ok, expected={"http": 200, "counts": expected_counts, "uptime": "number>=0", "timestamp": "ISO"}, actual={"http": r.status_code, "error": err, "counts": counts, "uptime": d.get("uptime") if isinstance(d, dict) else None, "timestamp": d.get("timestamp") if isinstance(d, dict) else None})

    rec.check(gid, "B01", "独立实例 /api/health 返回精确种子计数（12/12/0/5/37/0）", b01)

    def b02():
        r = c.get("/api/games")
        d, err = jbody(r)
        problems = []
        counts = {}
        if r.status_code != 200:
            problems.append(f"http={r.status_code}")
        if err or not isinstance(d, list):
            problems.append(f"not list: {err}")
            d = []
        expected = {g[0]: g for g in GAMES}
        for item in d:
            gid_ = item.get("id")
            if gid_ not in expected:
                problems.append(f"unknown game {gid_!r}")
                continue
            _, name, short_name, studio, year, color, cnt = expected[gid_]
            counts[gid_] = item.get("postCount")
            for k, v in (("name", name), ("shortName", short_name), ("studio", studio), ("year", year), ("color", color)):
                if item.get(k) != v:
                    problems.append(f"{gid_}.{k}={item.get(k)!r} expected {v!r}")
            if not isinstance(item.get("tagline"), str) or not item.get("tagline"):
                problems.append(f"{gid_}.tagline invalid")
            if not isinstance(item.get("description"), str) or not item.get("description"):
                problems.append(f"{gid_}.description invalid")
            if not is_int(item.get("postCount")):
                problems.append(f"{gid_}.postCount type {type(item.get('postCount')).__name__}")
        if len(d) != 5:
            problems.append(f"len={len(d)} expected 5")
        if counts != GAME_POST_COUNTS:
            problems.append(f"postCount map={counts} expected {GAME_POST_COUNTS}")
        total = sum(v for v in counts.values() if is_int(v))
        if total != 12:
            problems.append(f"postCount sum={total}")
        return C(not problems, expected={"count": 5, "postCounts": GAME_POST_COUNTS, "sum": 12, "canonical fields": "exact"}, actual={"problems": problems, "items": d})

    rec.check(gid, "B02", "/api/games 返回 5 个游戏、规范字段与 postCount（总和 12）", b02)

    default_holder = {}

    def b03():
        r = c.get("/api/posts")
        d, err = jbody(r)
        problems = []
        if r.status_code != 200:
            problems.append(f"http={r.status_code}")
        if not isinstance(d, dict):
            problems.append(f"not object: {err}")
            return C(False, expected="200 {items,total,limit,offset}", actual=http_summary(r))
        items = d.get("items")
        if not isinstance(items, list):
            return C(False, expected="items 数组", actual=d)
        default_holder["items"] = items
        if d.get("total") != 12 or d.get("limit") != 12 or d.get("offset") != 0:
            problems.append(f"meta total={d.get('total')} limit={d.get('limit')} offset={d.get('offset')}")
        if len(items) != 12:
            problems.append(f"items len={len(items)}")
        req_fields = {
            "id": is_int, "slug": lambda v: isinstance(v, str) and v, "title": lambda v: isinstance(v, str) and v,
            "excerpt": lambda v: isinstance(v, str) and v, "cover": lambda v: isinstance(v, str) and v.startswith("/images/"),
            "coverAlt": lambda v: isinstance(v, str) and v, "game": lambda v: v in GAME_IDS,
            "tags": lambda v: isinstance(v, list) and all(isinstance(t, str) for t in v),
            "author": lambda v: isinstance(v, str) and v, "authorRole": lambda v: isinstance(v, str) and v,
            "readTime": is_int, "status": lambda v: v == "published", "featured": lambda v: isinstance(v, bool),
            "createdAt": lambda v: parse_iso(v) is not None, "updatedAt": lambda v: parse_iso(v) is not None,
            "views": lambda v: is_int(v) and v >= 0, "likes": lambda v: is_int(v) and v >= 0,
            "commentCount": lambda v: is_int(v) and v >= 0,
        }
        for i, item in enumerate(items):
            if not isinstance(item, dict):
                problems.append(f"item[{i}] not object")
                continue
            for key, pred in req_fields.items():
                if key not in item:
                    problems.append(f"{item.get('slug', i)} missing {key}")
                elif not pred(item[key]):
                    problems.append(f"{item.get('slug', i)}.{key}={item[key]!r} invalid")
        created = [item.get("createdAt") for item in items if isinstance(item, dict)]
        if created != sorted(created, reverse=True):
            problems.append("createdAt not descending")
        slugs = [item.get("slug") for item in items]
        if slugs != SEED_SLUGS:
            problems.append(f"latest order mismatch: {slugs}")
        comment_counts = {item.get("slug"): item.get("commentCount") for item in items if isinstance(item, dict)}
        expected_cc = {p["slug"]: p["commentCount"] for p in SEED_POSTS}
        if comment_counts != expected_cc:
            problems.append(f"commentCount mismatch: {comment_counts}")
        return C(not problems, expected="12 篇 published、createdAt 倒序、PostSummary 形状完整、commentCount 正确", actual={"problems": problems, "slugs": slugs})

    rec.check(gid, "B03", "/api/posts 默认 12 篇、形状完整、仅 published、按 createdAt 倒序", b03)

    def b04():
        items = default_holder.get("items")
        if not items:
            r = c.get("/api/posts")
            items = r.json().get("items", [])
        full_slugs = [i["slug"] for i in items]
        cases = [(5, 0), (5, 5), (5, 10), (3, 11), (50, 0), (1, 0), (12, 12)]
        problems = []
        for limit, offset in cases:
            r = c.get("/api/posts", params={"limit": limit, "offset": offset})
            d, err = jbody(r)
            want_slugs = full_slugs[offset: offset + limit]
            ok = (
                r.status_code == 200
                and err is None
                and isinstance(d, dict)
                and d.get("total") == 12
                and d.get("limit") == limit
                and d.get("offset") == offset
                and [i.get("slug") for i in d.get("items", [])] == want_slugs
            )
            if not ok:
                problems.append(
                    {
                        "limit": limit,
                        "offset": offset,
                        "http": r.status_code,
                        "meta": {"total": d.get("total"), "limit": d.get("limit"), "offset": d.get("offset")} if isinstance(d, dict) else None,
                        "slugs": [i.get("slug") for i in d.get("items", [])] if isinstance(d, dict) else None,
                        "expectedSlugs": want_slugs,
                    }
                )
        return C(not problems, expected="各 limit/offset 组合返回对应切片、total 恒为 12、响应 limit/offset 回显", actual={"cases": len(cases), "problems": problems})

    rec.check(gid, "B04", "分页 limit/offset 组合与 total 正确", b04)

    def b05():
        cases = [
            ("0", 1, 1),
            ("1", 1, 1),
            ("50", 50, 12),
            ("999", 50, 12),
            ("-5", 1, 1),
            ("abc", 12, 12),
            ("", 12, 12),
            ("2.9", 2, 2),
        ]
        problems = []
        for raw, want_limit, want_len in cases:
            r = c.get("/api/posts", params={"limit": raw})
            d, err = jbody(r)
            ok = (
                r.status_code == 200
                and err is None
                and isinstance(d, dict)
                and d.get("limit") == want_limit
                and len(d.get("items", [])) == want_len
                and d.get("total") == 12
            )
            if not ok:
                problems.append({"limit": raw, "http": r.status_code, "resp": {"limit": d.get("limit"), "len": len(d.get("items", [])) if isinstance(d, dict) else None, "total": d.get("total")} if isinstance(d, dict) else short_body(r), "expected": {"limit": want_limit, "len": want_len}})
        return C(not problems, expected="limit clamp 到 1–50，非法/空回退 12，非整数截断，均不 500", actual={"cases": len(cases), "problems": problems})

    rec.check(gid, "B05", "limit 边界（0/1/50/999/负数/非数字/空）合理 clamp 或默认", b05)

    def b06():
        cases = [
            ("-3", 0, 12),
            ("abc", 0, 12),
            ("999", 999, 0),
            ("", 0, 12),
            ("5", 5, 7),
            ("2.9", 2, 10),
        ]
        problems = []
        for raw, want_offset, want_len in cases:
            r = c.get("/api/posts", params={"offset": raw})
            d, err = jbody(r)
            ok = (
                r.status_code == 200
                and err is None
                and isinstance(d, dict)
                and d.get("offset") == want_offset
                and len(d.get("items", [])) == want_len
                and d.get("total") == 12
            )
            if not ok:
                problems.append({"offset": raw, "http": r.status_code, "resp": {"offset": d.get("offset"), "len": len(d.get("items", [])) if isinstance(d, dict) else None, "total": d.get("total")} if isinstance(d, dict) else short_body(r), "expected": {"offset": want_offset, "len": want_len}})
        return C(not problems, expected="offset 负数/非数字回退 0，超过 total 返回空数组且 200", actual={"cases": len(cases), "problems": problems})

    rec.check(gid, "B06", "offset 边界（负数/非法/超大）合理 clamp 且不 500", b06)

    def b07():
        problems = []
        latest = c.get("/api/posts", params={"sort": "latest"})
        d_latest, _ = jbody(latest)
        if latest.status_code != 200 or [i.get("slug") for i in (d_latest or {}).get("items", [])] != SEED_SLUGS:
            problems.append({"sort": "latest", "http": latest.status_code})

        expected_popular = [p["slug"] for p in sorted(SEED_POSTS, key=lambda p: (-p["likes"], -p["views"]))]
        r = c.get("/api/posts", params={"sort": "popular"})
        d, err = jbody(r)
        slugs = [i.get("slug") for i in (d or {}).get("items", [])] if isinstance(d, dict) else None
        likes_seq = [i.get("likes") for i in (d or {}).get("items", [])] if isinstance(d, dict) else None
        if r.status_code != 200 or err or slugs != expected_popular or likes_seq != sorted(likes_seq, reverse=True):
            problems.append({"sort": "popular", "http": r.status_code, "slugs": slugs, "expected": expected_popular, "likes": likes_seq})

        expected_quick = [
            p["slug"]
            for p in sorted(
                SEED_POSTS,
                key=lambda p: (p["readTime"], -parse_iso(p["createdAt"]).timestamp()),
            )
        ]
        r = c.get("/api/posts", params={"sort": "quick"})
        d, err = jbody(r)
        slugs = [i.get("slug") for i in (d or {}).get("items", [])] if isinstance(d, dict) else None
        rts = [i.get("readTime") for i in (d or {}).get("items", [])] if isinstance(d, dict) else None
        if r.status_code != 200 or err or slugs != expected_quick or rts != sorted(rts):
            problems.append({"sort": "quick", "http": r.status_code, "slugs": slugs, "expected": expected_quick, "readTime": rts})

        r = c.get("/api/posts", params={"sort": "totally-unknown"})
        d, err = jbody(r)
        slugs = [i.get("slug") for i in (d or {}).get("items", [])] if isinstance(d, dict) else None
        if r.status_code != 200 or err or slugs != SEED_SLUGS:
            problems.append({"sort": "totally-unknown", "http": r.status_code, "slugs": slugs})

        return C(not problems, expected={"popular": expected_popular, "quick": expected_quick, "unknown": "fallback latest"}, actual={"problems": problems})

    rec.check(gid, "B07", "sort=latest/popular/quick/未知值 排序断言", b07)

    def b08():
        problems = []
        expected_counts = {}
        for gid_ in GAME_IDS:
            expected_slugs = [p["slug"] for p in SEED_POSTS if p["game"] == gid_]
            expected_counts[gid_] = len(expected_slugs)
            r = c.get("/api/posts", params={"game": gid_, "limit": 50})
            d, err = jbody(r)
            slugs = [i.get("slug") for i in (d or {}).get("items", [])] if isinstance(d, dict) else None
            if r.status_code != 200 or err or d.get("total") != len(expected_slugs) or slugs != expected_slugs or not all(i.get("game") == gid_ for i in d.get("items", [])):
                problems.append({"game": gid_, "http": r.status_code, "total": d.get("total") if isinstance(d, dict) else None, "slugs": slugs, "expected": expected_slugs})
        r = c.get("/api/posts", params={"game": "unknown-game"})
        d, err = jbody(r)
        if r.status_code != 200 or err is not None or not isinstance(d, dict) or d.get("total") != 0 or d.get("items") != []:
            problems.append({"game": "unknown-game", "http": r.status_code, "body": short_body(r)})
        return C(not problems, expected={"perGame": expected_counts, "sum": 12, "unknown": "200 empty"}, actual={"problems": problems})

    rec.check(gid, "B08", "game= 过滤每个游戏 2/3 篇，未知 game 返回 200 空数组", b08)

    def b09():
        def expected_slugs(tag):
            tl = tag.lower()
            return [p["slug"] for p in SEED_POSTS if any(t.lower() == tl for t in p["tags"])]

        queries = [
            ("cover story", expected_slugs("cover story")),
            ("COVER STORY", expected_slugs("cover story")),
            ("Culture", expected_slugs("Culture")),
            ("CULTURE", expected_slugs("Culture")),
            ("PGR", expected_slugs("PGR")),
            ("cul", []),
            ("no-such-tag", []),
        ]
        problems = []
        for tag, want in queries:
            r = c.get("/api/posts", params={"tag": tag})
            d, err = jbody(r)
            slugs = [i.get("slug") for i in (d or {}).get("items", [])] if isinstance(d, dict) else None
            if r.status_code != 200 or err or slugs != want or d.get("total") != len(want):
                problems.append({"tag": tag, "http": r.status_code, "slugs": slugs, "expected": want})
        return C(not problems, expected="tag 大小写不敏感、精确匹配（cul 不应匹配 Culture）", actual={"checks": len(queries), "problems": problems})

    rec.check(gid, "B09", "tag= 大小写不敏感精确匹配，无结果返回空数组", b09)

    # --- q 搜索 ---
    def matches_q(q):
        details = ctx.seed_details()
        ql = q.lower()
        out = []
        for p in SEED_POSTS:
            d = details[p["slug"]]
            fields = [d.get("title", ""), d.get("excerpt", ""), d.get("body", ""), d.get("author", "")] + list(d.get("tags", []))
            if any(ql in str(f).lower() for f in fields):
                out.append(p["slug"])
        return out

    def q_check_single(q, expect_exact=True):
        r = c.get("/api/posts", params={"q": q})
        d, err = jbody(r)
        slugs = [i.get("slug") for i in (d or {}).get("items", [])] if isinstance(d, dict) else None
        want = matches_q(q)
        if expect_exact:
            ok = r.status_code == 200 and err is None and slugs == want and d.get("total") == len(want)
        else:
            ok = r.status_code == 200 and err is None and isinstance(d, dict) and isinstance(d.get("items"), list)
        return ok, {"q": q, "http": r.status_code, "slugs": slugs, "total": d.get("total") if isinstance(d, dict) else None, "expectedSlugs": want if expect_exact else None, "err": err}

    def b10a():
        problems = []
        for q in ["penacony", "PENACONY", "quiet", "Mira Voss", "mira voss", "worldbuilding", "NEW ERIDU", "Cover Story"]:
            ok, info = q_check_single(q)
            if not ok:
                problems.append(info)
        # 确认覆盖标题/摘要/正文/标签/作者五类字段
        q1 = c.get("/api/posts", params={"q": "penacony"}).json()
        q2 = c.get("/api/posts", params={"q": "Mira Voss"}).json()
        q3 = c.get("/api/posts", params={"q": "worldbuilding"}).json()
        coverage = {
            "title": "penacony-after-dark" in [i["slug"] for i in q1.get("items", [])],
            "author": {"the-long-winter-of-babylonia", "the-quiet-radicalism-of-teyvat"} <= {i["slug"] for i in q2.get("items", [])},
            "tags": "beyond-the-tides-wuthering-waves" in [i["slug"] for i in q3.get("items", [])],
        }
        if not all(coverage.values()):
            problems.append({"coverage": coverage})
        # 摘要/正文匹配在动态 q 中验证；此处在下方 body-only 检查专门覆盖正文
        return C(not problems, expected="q 对标题/摘要/正文/标签/作者大小写不敏感，结果集合与契约语义一致", actual={"cases": 8, "coverage": coverage, "problems": problems})

    rec.check(gid, "B10a", "q= 搜索标题/摘要/正文/标签/作者且大小写不敏感", b10a)

    def b10b():
        details = ctx.seed_details()

        def non_body_haystack(p):
            d = details[p["slug"]]
            return " ".join([d["title"], d["excerpt"], d["author"]] + list(d["tags"])).lower()

        outside_words = set(re.findall(r"[a-z]{6,}", " ".join(non_body_haystack(p) for p in SEED_POSTS)))
        body_only_word = None
        for p in SEED_POSTS:
            body = details[p["slug"]]["body"].lower()
            for w in re.findall(r"[a-z]{7,}", body):
                if w not in outside_words:
                    body_only_word = w
                    break
            if body_only_word:
                break
        if not body_only_word:
            return C(False, expected="能从正文中找到一个不出现在任何标题/摘要/作者/标签中的英文词", actual=None)
        want = matches_q(body_only_word)
        r = c.get("/api/posts", params={"q": body_only_word})
        d, err = jbody(r)
        slugs = [i.get("slug") for i in (d or {}).get("items", [])] if isinstance(d, dict) else None
        ok = r.status_code == 200 and err is None and len(want) >= 1 and slugs == want and d.get("total") == len(want)
        return C(ok, expected={"word": body_only_word, "slugs": want}, actual={"http": r.status_code, "slugs": slugs, "total": d.get("total") if isinstance(d, dict) else None})

    rec.check(gid, "B10b", "q= 仅命中正文的搜索（动态选取正文独有词）", b10b)

    def b10c():
        problems = []
        details_notes = {}
        # SQL 通配符与单引号：字面匹配（不得当通配符/注入）
        for q in ["%", "_", "'", "a_b", "%' UNION SELECT * FROM posts --", "' OR 1=1 --"]:
            ok, info = q_check_single(q)
            if not ok:
                problems.append(info)
        # JSON 结构字符/片段：标签已按 json_each 展开为元素文本参与匹配，
        # tags 列的 JSON 序列化结构（"、[、]、, 以及 ["、"]、"," 等组合）不再被命中。
        # 注意：正文 Markdown 图片语法合法含 [ 与 ]（6 篇），正文/摘要/标题合法含逗号（12 篇），
        # 因此以全字段真值 matches_q 精确断言，并额外确认结构片段 [" / "] / "," / , " 精确为 0。
        for q, exact_zero in [('"', True), ("[", False), ("]", False), (",", False), ('["', True), ('"]', True), ('","', True), (', "', True)]:
            ok, info = q_check_single(q)
            if not ok:
                problems.append(info)
            want = matches_q(q)
            if exact_zero and (want != [] or info["total"] != 0 or info["slugs"] != []):
                problems.append({"q": q, "expectedZero": True, **info})
            if q in ("[", "]") and (info["total"] == 12 or not (0 < info["total"] < 12)):
                problems.append({"q": q, "expectedSubsetNotAll": True, "total": info["total"], "expectedTotal": len(want)})
            if q == "," and (info["total"] != len(want) or info["total"] == 0):
                problems.append({"q": q, "expectedLiteralCommaMatches": len(want), **info})
            details_notes[q] = {"http": info["http"], "total": info["total"], "expectedTotal": len(want), "slugs": info["slugs"]}
        # unicode：安全 + 字面匹配
        ok_u, info_u = q_check_single("雪")
        if not ok_u:
            problems.append(info_u)
        # 纯空格：trim 后视为空 → 默认 12 篇
        r = c.get("/api/posts", params={"q": "   "})
        d, err = jbody(r)
        if r.status_code != 200 or err or not isinstance(d, dict) or d.get("total") != 12 or len(d.get("items", [])) != 12:
            problems.append({"q": "   ", "http": r.status_code, "body": short_body(r)})
        # 超长字符串：截断到 100 字符，不 500
        long_q = "a" * 500
        r = c.get("/api/posts", params={"q": long_q})
        d, err = jbody(r)
        want_long = matches_q("a" * 100)
        if r.status_code != 200 or err or not isinstance(d, dict) or [i.get("slug") for i in d.get("items", [])] != want_long:
            problems.append({"q": "a*500", "http": r.status_code, "total": d.get("total") if isinstance(d, dict) else None, "expectedTotal": len(want_long)})
        # unicode 长串
        r = c.get("/api/posts", params={"q": "雪" * 300})
        d, err = jbody(r)
        if r.status_code != 200 or err is not None or not isinstance(d, dict):
            problems.append({"q": "雪*300", "http": r.status_code, "body": short_body(r)})
        return C(not problems, expected="特殊字符均 200 JSON、无 500/注入；%、_、' 等按字面匹配；q=\" 与 JSON 片段 [\"/ \"]/ \",\" 精确 0；[ ] , 命中结果等于全字段真值（不因 JSON 结构误命中全库）；纯空格=默认 12 篇；超长不 500", actual={"problems": problems, "notes": details_notes})

    rec.check(gid, "B10c", "q= 特殊字符（%/​_/'/JSON 结构字符/unicode/纯空格/超长/注入）不 500 不注入且语义精确", b10c)

    def b10d():
        details = ctx.seed_details()

        def words(text):
            return set(re.findall(r"[a-z]{6,}", text.lower()))

        other_words = set()
        for p in SEED_POSTS:
            d = details[p["slug"]]
            for field in [d["title"], d["body"], d["author"], " ".join(d["tags"])]:
                other_words |= words(field)
        chosen = None
        for p in SEED_POSTS:
            d = details[p["slug"]]
            uniq = sorted(words(d["excerpt"]) - other_words)
            if uniq:
                chosen = uniq[0]
                break
        if not chosen:
            return C(False, expected="能从摘要中找到一个不出现在任何标题/正文/作者/标签中的英文词", actual=None)
        want = matches_q(chosen)
        r = c.get("/api/posts", params={"q": chosen})
        d, err = jbody(r)
        slugs = [i.get("slug") for i in (d or {}).get("items", [])] if isinstance(d, dict) else None
        ok = r.status_code == 200 and err is None and len(want) >= 1 and slugs == want and d.get("total") == len(want)
        return C(ok, expected={"word": chosen, "slugs": want}, actual={"http": r.status_code, "slugs": slugs, "total": d.get("total") if isinstance(d, dict) else None})

    rec.check(gid, "B10d", "q= 仅命中摘要的搜索（动态选取摘要独有词）", b10d)

    def b10e():
        problems = []
        details = ctx.seed_details()
        p1 = details["the-long-winter-of-babylonia"]
        p1_non_tag = " ".join([p1["title"], p1["excerpt"], p1["body"], p1["author"]]).lower()
        tag_phrase = "Cover Story"
        tag_only = tag_phrase.lower() not in p1_non_tag and tag_phrase in p1["tags"]
        if not tag_only:
            problems.append({"precondition": "Cover Story 应为 post1 标签独有短语（不在标题/摘要/正文/作者中出现）"})
        # 标签独有短语：只能经标签文字命中 post1
        ok_phrase, info_phrase = q_check_single(tag_phrase)
        if not ok_phrase or info_phrase["slugs"] != ["the-long-winter-of-babylonia"] or info_phrase["total"] != 1:
            problems.append({"q": tag_phrase, **info_phrase, "expectedSlugs": ["the-long-winter-of-babylonia"]})
        # q=Cover / q=story 仍需命中 post1；q=Penacony 仍需命中 penacony-after-dark
        for q, must_hit in [("Cover", "the-long-winter-of-babylonia"), ("story", "the-long-winter-of-babylonia"), ("Penacony", "penacony-after-dark")]:
            ok, info = q_check_single(q)
            if not ok or must_hit not in (info["slugs"] or []):
                problems.append({"q": q, "mustHit": must_hit, **info})
        # Cover 对 post1 而言仅存在于标签（excerpt/body/author/title 均无），属标签文字命中
        cover_tag_only = "cover" not in p1_non_tag and any("cover" in t.lower() for t in p1["tags"])
        if not cover_tag_only:
            problems.append({"q": "Cover", "note": "post1 中 cover 应仅存在于标签文本"})
        pen = details["penacony-after-dark"]
        pen_tags = [t.lower() for t in pen["tags"]]
        if not any("penacony" in t.lower() for t in pen_tags):
            problems.append({"q": "Penacony", "note": "penacony-after-dark 标签应含 Penacony 文字"})
        return C(
            not problems,
            expected={"Cover Story": ["the-long-winter-of-babylonia"], "Cover/story 必含 post1": True, "Penacony 必含 penacony-after-dark": True, "post1_cover_tag_only": True},
            actual={"penacony_tags": pen["tags"], "post1_tags": p1["tags"], "problems": problems},
        )

    rec.check(gid, "B10e", "q= 标签文字搜索保持正常（Cover/story→post1 标签，Penacony→penacony-after-dark）", b10e)

    def b11():
        problems = []
        details = {}
        for p in SEED_POSTS:
            slug = p["slug"]
            r = c.get(f"/api/posts/{slug}")
            d, err = jbody(r)
            if r.status_code != 200 or err or not isinstance(d, dict):
                problems.append({"slug": slug, "http": r.status_code, "err": err})
                continue
            details[slug] = d
            expected_fields = {
                "slug": p["slug"], "title": p["title"], "game": p["game"], "cover": p["cover"],
                "author": p["author"], "authorRole": p["authorRole"], "readTime": p["readTime"],
                "featured": p["featured"], "tags": p["tags"], "views": p["views"], "likes": p["likes"],
                "status": "published", "commentCount": p["commentCount"],
            }
            for k, v in expected_fields.items():
                if d.get(k) != v:
                    problems.append({"slug": slug, "field": k, "actual": d.get(k), "expected": v})
            if parse_iso(d.get("createdAt")) is None or parse_iso(d.get("updatedAt")) is None:
                problems.append({"slug": slug, "field": "createdAt/updatedAt", "actual": [d.get("createdAt"), d.get("updatedAt")]})
            body = d.get("body")
            if not isinstance(body, str) or len(body) < 1000:
                problems.append({"slug": slug, "body": "missing or too short", "len": len(body) if isinstance(body, str) else None})
                continue
            h2 = len(re.findall(r"^## ", body, flags=re.M))
            bq = len(re.findall(r"^> ", body, flags=re.M))
            li = len(re.findall(r"^\s*(?:[-*+] |\d+\. )", body, flags=re.M))
            if h2 < 3 or bq < 1 or li < 1:
                problems.append({"slug": slug, "markdown": {"h2": h2, "blockquote": bq, "list": li}})
            markdown_image = INLINE_IMAGES.get(slug)
            if markdown_image and markdown_image not in body:
                problems.append({"slug": slug, "inlineImage": markdown_image, "present": False})
            elif markdown_image:
                image_path = markdown_image.split("](", 1)[1].rstrip(")")
                if f"]({image_path})" not in body:
                    problems.append({"slug": slug, "inlineImagePath": image_path, "present": False})
        ctx._details = details if len(details) == 12 else ctx._details
        return C(not problems, expected="12 个 slug 全部 200；字段/标签/封面/作者/readTime/featured/计数匹配契约；正文含 Markdown（≥3 个 ##、引用、列表）；1–5 含指定内联图", actual={"checked": len(details), "problems": problems})

    rec.check(gid, "B11", "12 个 slug 详情 200 且字段/正文 Markdown/内联图匹配契约", b11)

    def b12():
        slug = "the-long-winter-of-babylonia"
        r1 = c.get(f"/api/posts/{slug}")
        r2 = c.get(f"/api/posts/{slug}")
        d1, e1 = jbody(r1)
        d2, e2 = jbody(r2)
        ok = (
            r1.status_code == 200 and r2.status_code == 200 and e1 is None and e2 is None
            and d1.get("views") == 864 and d2.get("views") == 864 and d1.get("likes") == d2.get("likes")
        )
        return C(ok, expected={"views": 864, "unchanged": True}, actual={"views1": d1.get("views") if isinstance(d1, dict) else None, "views2": d2.get("views") if isinstance(d2, dict) else None})

    rec.check(gid, "B12", "GET 详情不修改 views/likes", b12)

    def b13():
        r = c.get("/api/posts/this-slug-does-not-exist")
        d, err = jbody(r)
        ok = (
            r.status_code == 404 and err is None and isinstance(d, dict)
            and d.get("code") == "POST_NOT_FOUND" and isinstance(d.get("error"), str)
            and "application/json" in r.headers.get("content-type", "").lower()
        )
        return C(ok, expected={"http": 404, "code": "POST_NOT_FOUND", "contentType": "application/json"}, actual=http_summary(r))

    rec.check(gid, "B13", "未知 slug 详情返回 JSON 404", b13)

    def b14():
        problems = []
        # 1) game + tag + sort + limit + offset
        r = c.get("/api/posts", params={"game": "pgr", "tag": "PGR", "sort": "popular", "limit": 2, "offset": 1})
        d, err = jbody(r)
        want1 = ["gray-raven-crew-field-guide", "crimson-weave-and-other-reasons"]
        if not (
            r.status_code == 200 and err is None and isinstance(d, dict)
            and d.get("total") == 3 and d.get("limit") == 2 and d.get("offset") == 1
            and [i.get("slug") for i in d.get("items", [])] == want1
        ):
            problems.append({"case": "pgr+PGR+popular+limit2+offset1", "http": r.status_code, "body": d if d is not None else short_body(r), "expected": {"total": 3, "slugs": want1}})
        # 2) q + game + sort=quick（动态计算期望）
        details = ctx.seed_details()

        def post_matches_q(p, ql):
            dd = details[p["slug"]]
            fields = [dd["title"], dd["excerpt"], dd["body"], dd["author"]] + list(dd["tags"])
            return any(ql in str(f).lower() for f in fields)

        want2 = [
            p["slug"]
            for p in sorted(
                [p for p in SEED_POSTS if p["game"] == "wuwa" and post_matches_q(p, "the")],
                key=lambda p: (p["readTime"], -parse_iso(p["createdAt"]).timestamp()),
            )
        ]
        r = c.get("/api/posts", params={"q": "the", "game": "wuwa", "sort": "quick", "limit": 50})
        d, err = jbody(r)
        if not (
            r.status_code == 200 and err is None and isinstance(d, dict)
            and d.get("total") == len(want2) and [i.get("slug") for i in d.get("items", [])] == want2
        ):
            problems.append({"case": "q=the+game=wuwa+quick", "http": r.status_code, "slugs": [i.get("slug") for i in (d or {}).get("items", [])] if isinstance(d, dict) else None, "expected": want2})
        # 3) q + game + tag
        r = c.get("/api/posts", params={"q": "penacony", "game": "hsr", "tag": "Travelogue"})
        d, err = jbody(r)
        if not (
            r.status_code == 200 and err is None and isinstance(d, dict)
            and d.get("total") == 1 and [i.get("slug") for i in d.get("items", [])] == ["penacony-after-dark"]
        ):
            problems.append({"case": "q=penacony+game=hsr+tag=Travelogue", "http": r.status_code, "body": d if d is not None else short_body(r)})
        # 4) 冲突组合 → 空结果 200
        r = c.get("/api/posts", params={"game": "pgr", "tag": "Music"})
        d, err = jbody(r)
        if not (r.status_code == 200 and err is None and isinstance(d, dict) and d.get("total") == 0 and d.get("items") == []):
            problems.append({"case": "game=pgr+tag=Music", "http": r.status_code, "body": d if d is not None else short_body(r)})
        return C(not problems, expected="组合筛选（game+tag+sort+分页、q+game+sort、q+game+tag、冲突组合为空）结果与 total 正确", actual={"cases": 4, "problems": problems})

    rec.check(gid, "B14", "组合筛选：q/game/tag/sort/limit/offset 联合生效", b14)


# ---------------------------------------------------------------------------
# C: Gallery
# ---------------------------------------------------------------------------


def load_manifest():
    raw = json.loads(GALLERY_MANIFEST_PATH.read_text(encoding="utf-8"))
    items = []
    for i, r in enumerate(raw):
        if not isinstance(r, dict):
            continue
        file_ = str(r.get("file", "")).strip()
        game = str(r.get("game", "")).strip()
        if not file_ or not game:
            continue
        try:
            order_num = float(r.get("order"))
            order = int(order_num) if math.isfinite(order_num) else i + 1
        except Exception:  # noqa: BLE001
            order = i + 1
        items.append(
            {
                "id": i + 1,
                "file": file_,
                "src": f"/images/gallery/{file_}",
                "title": str(r.get("title", file_)).strip() or file_,
                "game": game,
                "credit": str(r.get("credit", "")).strip(),
                "sourceUrl": str(r.get("sourceUrl", "")).strip(),
                "caption": str(r.get("caption", "")).strip(),
                "orientation": "portrait" if r.get("orientation") == "portrait" else "landscape",
                "order": order,
                "featured": r.get("featured") is True,
            }
        )
    items.sort(key=lambda x: (x["order"], x["id"]))
    return items


def section_c(ctx, rec):
    gid = "C"
    c = ctx.client
    manifest = load_manifest()
    if len(manifest) != 37:
        rec.note(gid, "gallery manifest 数量变化", f"当前 shared/gallery.json 有效条目为 {len(manifest)}（预期基准 37），后续断言以 manifest 为准")
    full_holder = {}

    def c01():
        r = c.get("/api/gallery")
        d, err = jbody(r)
        problems = []
        if r.status_code != 200 or err or not isinstance(d, dict):
            return C(False, expected="200 JSON {items,total}", actual=http_summary(r))
        items = d.get("items")
        if not isinstance(items, list):
            return C(False, expected="items 数组", actual=d)
        full_holder["items"] = items
        if d.get("total") != len(manifest) or len(items) != len(manifest):
            problems.append({"total": d.get("total"), "len": len(items), "expected": len(manifest)})
        want_keys = ["id", "file", "src", "title", "game", "credit", "sourceUrl", "caption", "orientation", "order", "featured"]
        for i, (got, want) in enumerate(zip(items, manifest)):
            if not isinstance(got, dict):
                problems.append(f"item[{i}] not object")
                continue
            for k in want_keys:
                if k not in got:
                    problems.append(f"item[{i}] missing {k}")
            for k in want_keys:
                if k in got and got.get(k) != want.get(k):
                    problems.append({"index": i, "field": k, "actual": got.get(k), "expected": want.get(k)})
            if not str(got.get("src", "")).startswith("/images/gallery/"):
                problems.append({"index": i, "src": got.get("src")})
            if got.get("orientation") not in ("landscape", "portrait"):
                problems.append({"index": i, "orientation": got.get("orientation")})
            if not isinstance(got.get("featured"), bool):
                problems.append({"index": i, "featured": got.get("featured")})
        orders = [(it.get("order"), it.get("id")) for it in items if isinstance(it, dict)]
        if orders != sorted(orders):
            problems.append("not sorted by (order asc, id asc)")
        return C(not problems, expected={"total": len(manifest), "shape": "GalleryItem 全字段", "srcPrefix": "/images/gallery/", "sort": "order ASC, id ASC"}, actual={"total": d.get("total"), "problems": problems[:20], "problemCount": len(problems)})

    rec.check(gid, "C01", f"/api/gallery 默认 {len(manifest)} 条且形状/排序/src 与 manifest 一致（预期 37）", c01)

    def c02():
        problems = []
        for game in GAME_IDS:
            want_items = [it for it in manifest if it["game"] == game]
            r = c.get("/api/gallery", params={"game": game})
            d, err = jbody(r)
            items = (d or {}).get("items", []) if isinstance(d, dict) else []
            if r.status_code != 200 or err or d.get("total") != len(want_items) or [it.get("id") for it in items] != [it["id"] for it in want_items] or not all(it.get("game") == game for it in items):
                problems.append({"game": game, "http": r.status_code, "total": d.get("total") if isinstance(d, dict) else None, "expected": len(want_items)})
            if not (7 <= len(want_items) <= 8):
                problems.append({"game": game, "manifestCount": len(want_items), "expected": "7-8"})
        r = c.get("/api/gallery", params={"game": "unknown-game"})
        d, err = jbody(r)
        if r.status_code != 200 or err is not None or not isinstance(d, dict) or d.get("total") != 0 or d.get("items") != []:
            problems.append({"game": "unknown-game", "http": r.status_code, "body": short_body(r)})
        counts = {g: sum(1 for it in manifest if it["game"] == g) for g in GAME_IDS}
        return C(not problems, expected={"perGame": counts, "unknown": "200 []"}, actual={"problems": problems})

    rec.check(gid, "C02", "Gallery game 过滤每个 7–8 条，未知 game 返回空", c02)

    def c03():
        featured = [it for it in manifest if it["featured"]]
        r = c.get("/api/gallery", params={"featured": "true"})
        d, err = jbody(r)
        items = (d or {}).get("items", []) if isinstance(d, dict) else []
        ok = (
            r.status_code == 200 and err is None and isinstance(d, dict)
            and d.get("total") == len(featured) and len(items) == len(featured)
            and [it.get("id") for it in items] == [it["id"] for it in featured]
            and all(it.get("featured") is True for it in items)
        )
        return C(ok, expected={"total": len(featured), "allFeatured": True}, actual={"http": r.status_code, "total": d.get("total") if isinstance(d, dict) else None, "ids": [it.get("id") for it in items]})

    rec.check(gid, "C03", "Gallery featured=true 仅返回 featured 条目且顺序一致", c03)

    def c04():
        problems = []
        summary = {}
        for game in GAME_IDS:
            want = [it for it in manifest if it["game"] == game and it["featured"]]
            summary[game] = len(want)
            r = c.get("/api/gallery", params={"game": game, "featured": "true"})
            d, err = jbody(r)
            items = (d or {}).get("items", []) if isinstance(d, dict) else []
            if r.status_code != 200 or err or d.get("total") != len(want) or [it.get("id") for it in items] != [it["id"] for it in want] or not all(it.get("featured") is True and it.get("game") == game for it in items):
                problems.append({"game": game, "http": r.status_code, "total": d.get("total") if isinstance(d, dict) else None, "expected": len(want)})
        return C(not problems, expected={"perGameFeatured": summary}, actual={"problems": problems})

    rec.check(gid, "C04", "Gallery game+featured 组合过滤正确", c04)

    def c05():
        r = c.get("/api/gallery", params={"game": "unknown-game", "featured": "true"})
        d, err = jbody(r)
        ok = r.status_code == 200 and err is None and isinstance(d, dict) and d.get("total") == 0 and d.get("items") == []
        return C(ok, expected={"http": 200, "total": 0, "items": []}, actual=http_summary(r))

    rec.check(gid, "C05", "Gallery 未知 game+featured 返回 200 空结果", c05)

    existing = sum(1 for it in manifest if (DIST_GALLERY_DIR / it["file"]).exists())
    rec.note(
        gid,
        "Gallery 静态文件存在情况（仅记录，不判定失败）",
        f"{existing}/{len(manifest)} 个 src 对应文件存在于 frontend/dist/images/gallery（生产可能处于图片收集/重建收尾期，不属于本次 API 稳定性失败）",
    )


# ---------------------------------------------------------------------------
# D: 点赞
# ---------------------------------------------------------------------------


def section_d(ctx, rec):
    gid = "D"
    c = ctx.client
    slug = ctx.fixture["slug"]
    fixture = ctx.fixture

    def detail_likes():
        r = c.get(f"/api/posts/{slug}")
        d, err = jbody(r)
        return r.status_code, d, err

    def invalid_client_check(payloads):
        problems = []
        for payload in payloads:
            r = c.post(f"/api/posts/{slug}/like", json_body=payload)
            d, err = jbody(r)
            ok = (
                r.status_code == 400 and err is None and isinstance(d, dict)
                and d.get("code") == "VALIDATION_ERROR"
                and isinstance((d.get("fields") or {}).get("clientId"), str)
            )
            if not ok:
                problems.append({"payload": payload, "http": r.status_code, "body": d if d is not None else short_body(r)})
        _, det, _ = detail_likes()
        if isinstance(det, dict) and det.get("likes") != 0:
            problems.append({"likes after invalid attempts": det.get("likes")})
        return problems

    rec.check(gid, "D01", "缺少/空 clientId → 400 VALIDATION_ERROR（fields.clientId）", lambda: (lambda p: C(not p, expected="400 VALIDATION_ERROR fields.clientId，likes 保持 0", actual={"problems": p}))(invalid_client_check([{}, {"clientId": ""}])))
    rec.check(gid, "D02", "clientId 过短（5 字符/trim 后 3 字符）→ 400", lambda: (lambda p: C(not p, expected="400 VALIDATION_ERROR", actual={"problems": p}))(invalid_client_check([{"clientId": "abc12"}, {"clientId": "  abc  "}])))
    rec.check(gid, "D03", "clientId 过长（81 字符）→ 400", lambda: (lambda p: C(not p, expected="400 VALIDATION_ERROR", actual={"problems": p}))(invalid_client_check([{"clientId": "c" * 81}])))
    rec.check(
        gid,
        "D04",
        "clientId 非字符串（数字/数组/null/对象/布尔）→ 400",
        lambda: (lambda p: C(not p, expected="400 VALIDATION_ERROR，无点赞写入", actual={"problems": p}))(
            invalid_client_check([{"clientId": 123456}, {"clientId": ["abcdef"]}, {"clientId": None}, {"clientId": {"id": "abcdef"}}, {"clientId": True}])
        ),
    )

    def d05():
        r = c.post("/api/posts/no-such-post-xyz/like", json_body={"clientId": "qa-client-xyz"})
        d, err = jbody(r)
        ok = r.status_code == 404 and err is None and isinstance(d, dict) and d.get("code") == "POST_NOT_FOUND"
        return C(ok, expected={"http": 404, "code": "POST_NOT_FOUND"}, actual=http_summary(r))

    rec.check(gid, "D05", "未知 slug 点赞 → 404 JSON", d05)

    def d06():
        r = c.post(f"/api/posts/{ctx.draft['slug']}/like", json_body={"clientId": "qa-client-draft"})
        d, err = jbody(r)
        admin = c.get("/api/admin/posts", headers=ctx.auth())
        ad, _ = jbody(admin)
        draft_row = next((it for it in (ad or {}).get("items", []) if it.get("slug") == ctx.draft["slug"]), None)
        ok = (
            r.status_code == 404 and err is None and isinstance(d, dict) and d.get("code") == "POST_NOT_FOUND"
            and isinstance(draft_row, dict) and draft_row.get("likes") == 0
        )
        return C(ok, expected={"http": 404, "code": "POST_NOT_FOUND", "draftLikes": 0}, actual={"http": r.status_code, "body": d if d is not None else short_body(r), "draftLikes": draft_row.get("likes") if draft_row else None})

    rec.check(gid, "D06", "draft slug 点赞 → 404 且草稿计数不变", d06)

    client_a = f"qa-client-a-{ctx.runid}"
    client_b = f"qa-client-b-{ctx.runid}"
    client_c = f"qa-client-c-{ctx.runid}"

    def d07():
        r = c.post(f"/api/posts/{slug}/like", json_body={"clientId": client_a})
        d, err = jbody(r)
        status, det, derr = detail_likes()
        lst = c.get("/api/posts", params={"game": fixture["game"], "limit": 50})
        ld, _ = jbody(lst)
        item = next((it for it in (ld or {}).get("items", []) if it.get("slug") == slug), None)
        ok = (
            r.status_code == 200 and err is None and isinstance(d, dict)
            and d.get("liked") is True and is_int(d.get("likes")) and d.get("likes") == 1
            and status == 200 and isinstance(det, dict) and det.get("likes") == 1 and det.get("commentCount") == 0
            and isinstance(item, dict) and item.get("likes") == 1
        )
        return C(ok, expected={"liked": True, "likes": 1, "detailLikes": 1, "listLikes": 1}, actual={"http": r.status_code, "body": d if d is not None else short_body(r), "detailLikes": det.get("likes") if isinstance(det, dict) else None, "listLikes": item.get("likes") if item else None, "err": err or derr})

    rec.check(gid, "D07", "首次点赞 liked:true 且 likes+1（响应/详情/列表联动、类型正确）", d07)

    def d08():
        r = c.post(f"/api/posts/{slug}/like", json_body={"clientId": client_a})
        d, err = jbody(r)
        status, det, derr = detail_likes()
        ok = (
            r.status_code == 200 and err is None and isinstance(d, dict)
            and d.get("liked") is False and is_int(d.get("likes")) and d.get("likes") == 0
            and status == 200 and isinstance(det, dict) and det.get("likes") == 0
        )
        return C(ok, expected={"liked": False, "likes": 0, "detailLikes": 0}, actual={"http": r.status_code, "body": d if d is not None else short_body(r), "detailLikes": det.get("likes") if isinstance(det, dict) else None})

    rec.check(gid, "D08", "再次同 clientId 取消点赞 liked:false 且 likes 还原 0", d08)

    def d09():
        steps = [(client_a, True, 1), (client_b, True, 2), (client_c, True, 3)]
        problems = []
        for cid, want_liked, want_likes in steps:
            r = c.post(f"/api/posts/{slug}/like", json_body={"clientId": cid})
            d, err = jbody(r)
            if not (r.status_code == 200 and err is None and isinstance(d, dict) and d.get("liked") is want_liked and d.get("likes") == want_likes and isinstance(d.get("likes"), int) and not isinstance(d.get("likes"), bool)):
                problems.append({"clientId": cid, "http": r.status_code, "body": d if d is not None else short_body(r)})
        status, det, _ = detail_likes()
        if not (status == 200 and isinstance(det, dict) and det.get("likes") == 3):
            problems.append({"detailLikes": det.get("likes") if isinstance(det, dict) else None})
        return C(not problems, expected="A/B/C 三个不同 clientId 依次点赞 → likes 1/2/3，详情 likes=3", actual={"problems": problems})

    rec.check(gid, "D09", "A/B/C 不同 clientId 独立累加点赞（+3）", d09)

    def d10():
        steps = [(client_b, False, 2), (client_c, False, 1), (client_a, False, 0)]
        problems = []
        for cid, want_liked, want_likes in steps:
            r = c.post(f"/api/posts/{slug}/like", json_body={"clientId": cid})
            d, err = jbody(r)
            if not (r.status_code == 200 and err is None and isinstance(d, dict) and d.get("liked") is want_liked and d.get("likes") == want_likes):
                problems.append({"clientId": cid, "http": r.status_code, "body": d if d is not None else short_body(r)})
        status, det, _ = detail_likes()
        if not (status == 200 and isinstance(det, dict) and det.get("likes") == 0):
            problems.append({"detailLikes": det.get("likes") if isinstance(det, dict) else None})
        if ctx.can_db:
            pid = ctx.fixture["id"]
            row = ctx.db_one("SELECT COUNT(*) FROM post_likes WHERE post_id = ?", (pid,))
            if row[0] != 0:
                problems.append({"dbPostLikes": row[0]})
        return C(not problems, expected="依次取消后 likes 2→1→0，互不影响；DB post_likes 行数=0", actual={"problems": problems})

    rec.check(gid, "D10", "依次取消点赞还原 0 且互不影响（DB 行清理）", d10)


# ---------------------------------------------------------------------------
# E: 评论
# ---------------------------------------------------------------------------


def section_e(ctx, rec):
    gid = "E"
    c = ctx.client
    slug = ctx.fixture["slug"]

    def e01():
        expected = {
            "the-long-winter-of-babylonia": (2, ["Mono", "Aster"]),
            "beyond-the-tides-wuthering-waves": (2, ["Wren", "Kite"]),
            "penacony-after-dark": (1, ["Halo"]),
        }
        problems = []
        for post_slug, (count, first_authors) in expected.items():
            r = c.get(f"/api/posts/{post_slug}/comments")
            d, err = jbody(r)
            if r.status_code != 200 or err or not isinstance(d, dict):
                problems.append({"slug": post_slug, "http": r.status_code, "err": err})
                continue
            items = d.get("items", [])
            if d.get("total") != count or len(items) != count:
                problems.append({"slug": post_slug, "total": d.get("total"), "len": len(items), "expected": count})
            times = [it.get("createdAt") for it in items if isinstance(it, dict)]
            if times != sorted(times, reverse=True) or any(parse_iso(x) is None for x in times):
                problems.append({"slug": post_slug, "createdAt": times})
            if [it.get("author") for it in items][: len(first_authors)] != first_authors:
                problems.append({"slug": post_slug, "authors": [it.get("author") for it in items], "expectedFirst": first_authors})
            for it in items:
                req = {"id": is_int, "postSlug": lambda v: v == post_slug, "author": lambda v: isinstance(v, str) and v, "body": lambda v: isinstance(v, str) and v, "createdAt": lambda v: parse_iso(v) is not None}
                for k, pred in req.items():
                    if k not in it or not pred(it[k]):
                        problems.append({"slug": post_slug, "field": k, "value": it.get(k)})
        return C(not problems, expected={"post1": "2 条（Mono 最新、Aster）", "post2": "2 条（Wren 最新、Kite）", "post3": "1 条（Halo）", "order": "createdAt DESC"}, actual={"problems": problems})

    rec.check(gid, "E01", "种子评论：post1=2、post2=2、post3=1，按时间倒序且形状正确", e01)

    def e02():
        problems = []
        r = c.get("/api/posts/the-quiet-radicalism-of-teyvat/comments")
        d, err = jbody(r)
        if not (r.status_code == 200 and err is None and isinstance(d, dict) and d.get("total") == 0 and d.get("items") == []):
            problems.append({"post4": http_summary(r)})
        for path in [f"/api/posts/no-such-post-xyz/comments", f"/api/posts/{ctx.draft['slug']}/comments"]:
            r = c.get(path)
            d, err = jbody(r)
            if not (r.status_code == 404 and err is None and isinstance(d, dict) and d.get("code") == "POST_NOT_FOUND"):
                problems.append({"path": path, "http": r.status_code, "body": d if d is not None else short_body(r)})
        return C(not problems, expected="无评论帖 200 空；未知/草稿 slug 404 POST_NOT_FOUND", actual={"problems": problems})

    rec.check(gid, "E02", "无评论帖返回空列表；未知/草稿 slug 评论列表 → 404", e02)

    holder = {}

    def e03():
        payload = {"author": "  QA Tester  ", "body": "  A perfectly valid comment for stability testing.  "}
        r = c.post(f"/api/posts/{slug}/comments", json_body=payload)
        d, err = jbody(r)
        comment = d.get("comment") if isinstance(d, dict) else None
        holder["c1"] = comment
        ok_payload = (
            r.status_code == 201 and err is None and isinstance(comment, dict)
            and comment.get("author") == "QA Tester"
            and comment.get("body") == "A perfectly valid comment for stability testing."
            and comment.get("postSlug") == slug and is_int(comment.get("id")) and parse_iso(comment.get("createdAt")) is not None
        )
        lst = c.get(f"/api/posts/{slug}/comments")
        ld, _ = jbody(lst)
        det = c.get(f"/api/posts/{slug}")
        dd, _ = jbody(det)
        ok_link = (
            lst.status_code == 200 and isinstance(ld, dict) and ld.get("total") == 1
            and isinstance(ld.get("items"), list) and len(ld["items"]) == 1
            and ld["items"][0].get("id") == (comment or {}).get("id")
            and det.status_code == 200 and isinstance(dd, dict) and dd.get("commentCount") == 1
        )
        return C(ok_payload and ok_link, expected={"http": 201, "comment": {"author": "QA Tester", "body": "A perfectly valid comment for stability testing."}, "listTotal": 1, "commentCount": 1}, actual={"http": r.status_code, "body": d if d is not None else short_body(r), "list": ld, "commentCount": dd.get("commentCount") if isinstance(dd, dict) else None, "err": err})

    rec.check(gid, "E03", "合法评论 201、author/body 两端空格被 trim、列表出现且 commentCount=1", e03)

    def e04():
        time.sleep(0.02)
        r = c.post(f"/api/posts/{slug}/comments", json_body={"author": "Second Reader", "body": "Second comment should sort to the top."})
        d, err = jbody(r)
        c2 = d.get("comment") if isinstance(d, dict) else None
        holder["c2"] = c2
        lst = c.get(f"/api/posts/{slug}/comments")
        ld, _ = jbody(lst)
        items = (ld or {}).get("items", []) if isinstance(ld, dict) else []
        ok = (
            r.status_code == 201 and err is None and isinstance(c2, dict)
            and lst.status_code == 200 and (ld or {}).get("total") == 2
            and len(items) == 2 and items[0].get("id") == c2.get("id")
            and items[0].get("author") == "Second Reader"
        )
        return C(ok, expected={"http": 201, "order": "newest first (Second Reader 在前)", "total": 2}, actual={"http": r.status_code, "ids": [it.get("id") for it in items], "total": (ld or {}).get("total")})

    rec.check(gid, "E04", "新评论创建 201 并按时间/id 倒序排在最前", e04)

    def post_comment(payload):
        r = c.post(f"/api/posts/{slug}/comments", json_body=payload)
        d, err = jbody(r)
        return r, d, err

    def comment_problems(cases, admin_unchanged):
        problems = []
        for payload, need_fields in cases:
            r = c.post(f"/api/posts/{slug}/comments", json_body=payload)
            d, err = jbody(r)
            fields = (d or {}).get("fields") if isinstance(d, dict) else None
            ok = (
                r.status_code == 400 and err is None and isinstance(d, dict)
                and d.get("code") == "VALIDATION_ERROR"
                and isinstance(fields, dict)
                and all(k in fields for k in need_fields)
            )
            if not ok:
                problems.append({"payload": trunc(payload, 140), "http": r.status_code, "body": d if d is not None else short_body(r)})
        lst = c.get(f"/api/posts/{slug}/comments")
        ld, _ = jbody(lst)
        if not isinstance(ld, dict) or ld.get("total") != admin_unchanged:
            problems.append({"commentsTotalAfterInvalid": ld.get("total") if isinstance(ld, dict) else None, "expected": admin_unchanged})
        return problems

    def e05():
        cases = [
            ({"body": "A valid comment body without author"}, ["author"]),
            ({"author": "Valid Author"}, ["body"]),
            ({"author": "A", "body": "A valid comment body"}, ["author"]),
            ({"author": "Valid Author", "body": "x"}, ["body"]),
            ({"author": "", "body": ""}, ["author", "body"]),
        ]
        p = comment_problems(cases, 2)
        return C(not p, expected="缺失/空字符串/过短 → 400 VALIDATION_ERROR 且带 fields.author/body；评论数不变", actual={"problems": p})

    rec.check(gid, "E05", "评论 author/body 缺失、空或过短 → 400 VALIDATION_ERROR", e05)

    def e06():
        cases = [
            ({"author": "A" * 41, "body": "A valid comment body"}, ["author"]),
            ({"author": "Valid Author", "body": "x" * 801}, ["body"]),
        ]
        p = comment_problems(cases, 2)
        return C(not p, expected="author>40 / body>800 → 400 VALIDATION_ERROR 且带 fields；评论数不变", actual={"problems": p})

    rec.check(gid, "E06", "评论 author>40 或 body>800 → 400 且 fields 指明字段", e06)

    def e07():
        cases = [
            ({"author": "   ", "body": "A valid comment body"}, ["author"]),
            ({"author": "Valid Author", "body": "   "}, ["body"]),
            ({"author": 123, "body": "A valid comment body"}, ["author"]),
            ({"author": ["Valid", "Author"], "body": "A valid comment body"}, ["author"]),
            ({"author": "Valid Author", "body": 12345}, ["body"]),
            ({"author": "Valid Author", "body": {"x": 1}}, ["body"]),
        ]
        p = comment_problems(cases, 2)
        return C(not p, expected="纯空白/非字符串 → 400 VALIDATION_ERROR 且带 fields；评论数不变", actual={"problems": p})

    rec.check(gid, "E07", "评论纯空白/非字符串 → 400 且 fields 指明字段", e07)

    def e08():
        r = c.post(f"/api/posts/{slug}/comments", json_body={"author": "  " + "A" * 40 + "  ", "body": "  " + "b" * 800 + "  "})
        d, err = jbody(r)
        comment = d.get("comment") if isinstance(d, dict) else None
        ok = (
            r.status_code == 201 and err is None and isinstance(comment, dict)
            and comment.get("author") == "A" * 40 and comment.get("body") == "b" * 800
        )
        lst = c.get(f"/api/posts/{slug}/comments")
        ld, _ = jbody(lst)
        det = c.get(f"/api/posts/{slug}")
        dd, _ = jbody(det)
        ok = ok and ld.get("total") == 3 and dd.get("commentCount") == 3
        return C(ok, expected={"http": 201, "trimmedAuthorLen": 40, "trimmedBodyLen": 800, "total": 3, "commentCount": 3}, actual={"http": r.status_code, "authorLen": len(comment.get("author", "")) if isinstance(comment, dict) else None, "bodyLen": len(comment.get("body", "")) if isinstance(comment, dict) else None, "total": (ld or {}).get("total"), "commentCount": dd.get("commentCount") if isinstance(dd, dict) else None})

    rec.check(gid, "E08", "评论最大合法边界（author 40、body 800、带首尾空格）→ 201", e08)

    def e09():
        problems = []
        for path in ["no-such-post-xyz", ctx.draft["slug"]]:
            r = c.post(f"/api/posts/{path}/comments", json_body={"author": "QA Reader", "body": "Valid body for unknown slug test."})
            d, err = jbody(r)
            if not (r.status_code == 404 and err is None and isinstance(d, dict) and d.get("code") == "POST_NOT_FOUND"):
                problems.append({"slug": path, "http": r.status_code, "body": d if d is not None else short_body(r)})
        return C(not problems, expected="未知/草稿 slug → 404 POST_NOT_FOUND", actual={"problems": problems})

    rec.check(gid, "E09", "未知/草稿 slug 创建评论 → 404 JSON", e09)

    xss_payload = '<script>alert(1)</script><img src=x onerror="alert(2)">'

    def e10():
        r = c.post(f"/api/posts/{slug}/comments", json_body={"author": "QA XSS", "body": xss_payload})
        d, err = jbody(r)
        comment = d.get("comment") if isinstance(d, dict) else None
        lst = c.get(f"/api/posts/{slug}/comments")
        ld, _ = jbody(lst)
        item = next((it for it in (ld or {}).get("items", []) if isinstance(it, dict) and it.get("author") == "QA XSS"), None)
        det = c.get(f"/api/posts/{slug}")
        dd, _ = jbody(det)
        ok = (
            r.status_code == 201 and err is None and isinstance(comment, dict)
            and comment.get("body") == xss_payload
            and isinstance(item, dict) and item.get("body") == xss_payload
            and "application/json" in r.headers.get("content-type", "").lower()
            and dd.get("commentCount") == 4
            and ld.get("total") == 4
        )
        return C(ok, expected={"http": 201, "storedBody": xss_payload, "listTotal": 4, "commentCount": 4}, actual={"http": r.status_code, "body": comment, "listTotal": (ld or {}).get("total"), "commentCount": dd.get("commentCount") if isinstance(dd, dict) else None})

    rec.check(gid, "E10", "XSS payload 原样存取（API 层不执行/不改写，JSON 响应）", e10)

    def e11():
        problems = []
        for seed_slug, count in [("the-long-winter-of-babylonia", 2), ("beyond-the-tides-wuthering-waves", 2), ("penacony-after-dark", 1), ("the-quiet-radicalism-of-teyvat", 0)]:
            r = c.get(f"/api/posts/{seed_slug}/comments")
            d, _ = jbody(r)
            if d.get("total") != count:
                problems.append({"slug": seed_slug, "total": d.get("total"), "expected": count})
        h = c.get("/api/health")
        hd, _ = jbody(h)
        counts = hd.get("counts") if isinstance(hd, dict) else {}
        expected_counts = {"posts": 14, "published": 13, "drafts": 1, "comments": 9, "gallery": 37, "subscribers": 0}
        if counts != expected_counts:
            problems.append({"healthCounts": counts, "expected": expected_counts})
        det = c.get(f"/api/posts/{slug}")
        dd, _ = jbody(det)
        if dd.get("commentCount") != 4:
            problems.append({"fixtureCommentCount": dd.get("commentCount")})
        return C(not problems, expected="其他文章评论数不变；health comments=5+4=9, posts=14, published=13, drafts=1, subscribers=0", actual={"problems": problems})

    rec.check(gid, "E11", "评论不影响其他文章，health/list 计数一致", e11)


# ---------------------------------------------------------------------------
# F: 订阅
# ---------------------------------------------------------------------------


def section_f(ctx, rec):
    gid = "F"
    c = ctx.client

    def get_count():
        r = c.get("/api/subscribers/count")
        d, err = jbody(r)
        return r, d, err

    def f01():
        r, d, err = get_count()
        ok = r.status_code == 200 and err is None and isinstance(d, dict) and is_int(d.get("count")) and d.get("count") == 0
        return C(ok, expected={"http": 200, "count": 0}, actual=http_summary(r))

    rec.check(gid, "F01", "初始 /api/subscribers/count 为 0（数字）", f01)

    email1 = f"qa.api.{ctx.runid}@example.com"

    def f02():
        r = c.post("/api/subscribers", json_body={"email": email1})
        d, err = jbody(r)
        _, cd, _ = get_count()
        ok = r.status_code == 201 and err is None and d == {"ok": True, "alreadySubscribed": False} and cd.get("count") == 1
        return C(ok, expected={"http": 201, "body": {"ok": True, "alreadySubscribed": False}, "count": 1}, actual={"http": r.status_code, "body": d if d is not None else short_body(r), "count": cd.get("count") if isinstance(cd, dict) else None})

    rec.check(gid, "F02", "合法新邮箱 201 alreadySubscribed:false 且 count 自增到 1", f02)

    def f03():
        r = c.post("/api/subscribers", json_body={"email": email1})
        d, err = jbody(r)
        _, cd, _ = get_count()
        ok = r.status_code == 200 and err is None and d == {"ok": True, "alreadySubscribed": True} and cd.get("count") == 1
        return C(ok, expected={"http": 200, "body": {"ok": True, "alreadySubscribed": True}, "count": 1}, actual={"http": r.status_code, "body": d if d is not None else short_body(r), "count": cd.get("count") if isinstance(cd, dict) else None})

    rec.check(gid, "F03", "同邮箱重复提交 200 alreadySubscribed:true 且 count 不重复增加", f03)

    def f04():
        problems = []
        variants = [email1.upper(), "  " + email1.upper() + "  ", "  " + email1 + "  "]
        for v in variants:
            r = c.post("/api/subscribers", json_body={"email": v})
            d, err = jbody(r)
            if not (r.status_code == 200 and err is None and d == {"ok": True, "alreadySubscribed": True}):
                problems.append({"email": v, "http": r.status_code, "body": d if d is not None else short_body(r)})
        _, cd, _ = get_count()
        if cd.get("count") != 1:
            problems.append({"count": cd.get("count"), "expected": 1})
        return C(not problems, expected="大小写/首尾空格变体均 200 alreadySubscribed:true，count 仍为 1", actual={"problems": problems})

    rec.check(gid, "F04", "邮箱大小写与首尾空格变体判重（200 alreadySubscribed:true）", f04)

    def f05():
        invalid = [
            "not-an-email",
            "user@",
            "@example.com",
            "user@localhost",
            "user name@example.com",
            "",
            "   ",
            "a" * 250 + "@example.com",
            12345,
            None,
            ["a@b.co"],
        ]
        problems = []
        for bad in invalid:
            r = c.post("/api/subscribers", json_body={"email": bad})
            d, err = jbody(r)
            fields = (d or {}).get("fields") if isinstance(d, dict) else None
            ok = (
                r.status_code == 400 and err is None and isinstance(d, dict)
                and d.get("code") == "VALIDATION_ERROR" and isinstance(fields, dict) and "email" in fields
            )
            if not ok:
                problems.append({"email": bad if not isinstance(bad, str) or len(bad) <= 60 else f"<{len(bad)} chars>", "http": r.status_code, "body": d if d is not None else short_body(r)})
        _, cd, _ = get_count()
        if cd.get("count") != 1:
            problems.append({"countAfterInvalid": cd.get("count")})
        return C(not problems, expected="无 @/无域名/内部空格/空/纯空白/>254 字符/非字符串 → 400 VALIDATION_ERROR fields.email；count 不变", actual={"cases": len(invalid), "problems": problems})

    rec.check(gid, "F05", "非法邮箱（无 @/无域名/空格/空/>254/非字符串）→ 400 VALIDATION_ERROR", f05)

    def f06():
        problems = []
        email2 = f"Second.{ctx.runid}@Example.COM"
        r = c.post("/api/subscribers", json_body={"email": "  " + email2 + "  "})
        d, err = jbody(r)
        if not (r.status_code == 201 and err is None and d == {"ok": True, "alreadySubscribed": False}):
            problems.append({"first": {"http": r.status_code, "body": d if d is not None else short_body(r)}})
        r2 = c.post("/api/subscribers", json_body={"email": email2.lower()})
        d2, err2 = jbody(r2)
        if not (r2.status_code == 200 and err2 is None and d2 == {"ok": True, "alreadySubscribed": True}):
            problems.append({"dup": {"http": r2.status_code, "body": d2 if d2 is not None else short_body(r2)}})
        _, cd, _ = get_count()
        if cd.get("count") != 2:
            problems.append({"count": cd.get("count"), "expected": 2})
        return C(not problems, expected="第二个邮箱（带空格/混合大小写）201，重复小写 200，count=2", actual={"problems": problems})

    rec.check(gid, "F06", "第二个邮箱规范化后 201、重复 200，count 递增到 2", f06)

    def f07():
        r, d, err = get_count()
        h = c.get("/api/health")
        hd, _ = jbody(h)
        counts = hd.get("counts") if isinstance(hd, dict) else {}
        ok = (
            r.status_code == 200 and err is None and d == {"count": 2}
            and counts.get("subscribers") == 2
            and counts == {"posts": 14, "published": 13, "drafts": 1, "comments": 9, "gallery": 37, "subscribers": 2}
        )
        return C(ok, expected={"count": {"count": 2}, "healthCounts": {"posts": 14, "published": 13, "drafts": 1, "comments": 9, "gallery": 37, "subscribers": 2}}, actual={"countBody": d, "healthCounts": counts})

    rec.check(gid, "F07", "/api/subscribers/count 与 health counts.subscribers 一致（=2）", f07)


# ---------------------------------------------------------------------------
# G: 鉴权与 Studio CRUD
# ---------------------------------------------------------------------------


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def make_token(payload, secret=DEFAULT_SESSION_SECRET):
    part = b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = b64url(hmac.new(secret.encode("utf-8"), part.encode("utf-8"), hashlib.sha256).digest())
    return f"{part}.{sig}"


def valid_create_payload(runid, **overrides):
    base = {
        "title": f"QA Validation Case {runid}",
        "excerpt": "A valid excerpt used for QA API validation payloads.",
        "body": "## QA Section\n\nThis is a sufficiently long body used for API validation tests.\n\n- one\n- two\n\n> Quote for QA.\n",
        "game": "pgr",
    }
    base.update(overrides)
    return base


def section_g(ctx, rec):
    gid = "G"
    c = ctx.client

    def g01():
        r = c.post("/api/auth/login", json_body={"password": "definitely-wrong"})
        d, err = jbody(r)
        ok = (
            r.status_code == 401 and err is None and isinstance(d, dict)
            and d.get("code") == "INVALID_CREDENTIALS" and isinstance(d.get("error"), str) and "token" not in d
        )
        return C(ok, expected={"http": 401, "code": "INVALID_CREDENTIALS", "token": "absent"}, actual=http_summary(r))

    rec.check(gid, "G01", "错误密码登录 → 401 INVALID_CREDENTIALS", g01)

    def g02():
        problems = []
        for payload in [{"password": ""}, {"password": 123456}, {"password": None}, {}]:
            r = c.post("/api/auth/login", json_body=payload)
            d, err = jbody(r)
            ok = (
                r.status_code in (400, 401) and err is None and isinstance(d, dict)
                and isinstance(d.get("error"), str) and "token" not in d
            )
            if not ok:
                problems.append({"payload": payload, "http": r.status_code, "body": d if d is not None else short_body(r)})
        return C(not problems, expected="空/非字符串/缺失密码 → 400 或 401 JSON 且不发 token", actual={"problems": problems})

    rec.check(gid, "G02", "空/非字符串/缺失密码 → 400 或 401 且不返回 token", g02)

    holder = {}

    def g03():
        before = dt.datetime.now(dt.timezone.utc)
        r, d, err = ctx.login()
        after = dt.datetime.now(dt.timezone.utc)
        exp = parse_iso((d or {}).get("expiresAt")) if isinstance(d, dict) else None
        delta = (exp - before).total_seconds() if exp else None
        ok = (
            r.status_code == 200 and err is None and isinstance(d, dict)
            and isinstance(d.get("token"), str) and len(d["token"]) > 20
            and d.get("role") == "editor" and exp is not None
            and delta is not None and 11.5 * 3600 <= delta <= 12 * 3600 + 120
            and (after - before).total_seconds() < 5
        )
        holder["login"] = d
        return C(ok, expected={"http": 200, "token": "非空字符串", "role": "editor", "expiresAt": "约 12 小时后"}, actual={"http": r.status_code, "role": d.get("role") if isinstance(d, dict) else None, "expiresAt": d.get("expiresAt") if isinstance(d, dict) else None, "expiresInSeconds": round(delta, 1) if delta is not None else None, "token": trunc((d or {}).get("token"), 40) if isinstance(d, dict) else None})

    rec.check(gid, "G03", "默认密码 honeycomb 登录 200，返回 token/expiresAt/role", g03)

    def g04():
        r = c.get("/api/auth/me", headers=ctx.auth())
        d, err = jbody(r)
        login = holder.get("login") or {}
        ok = (
            r.status_code == 200 and err is None and isinstance(d, dict)
            and d.get("authenticated") is True and d.get("role") == "editor"
            and d.get("expiresAt") == login.get("expiresAt")
        )
        return C(ok, expected={"http": 200, "body": {"authenticated": True, "role": "editor", "expiresAt": login.get("expiresAt")}}, actual=http_summary(r))

    rec.check(gid, "G04", "/api/auth/me 携带 Bearer token → 200 且字段一致", g04)

    def g05():
        token = ctx.token
        payload_part, sig_part = token.split(".")
        tamper_payload = ("A" if payload_part[0] != "A" else "B") + payload_part[1:] + "." + sig_part
        tamper_sig = payload_part + "." + sig_part[:-1] + ("A" if sig_part[-1] != "A" else "B")
        now_s = int(time.time())
        expired = make_token({"sub": "editor", "role": "editor", "iat": now_s - 1000, "exp": now_s - 60})
        wrong_role = make_token({"sub": "viewer", "role": "viewer", "iat": now_s, "exp": now_s + 3600})
        wrong_secret = make_token({"sub": "editor", "role": "editor", "iat": now_s, "exp": now_s + 3600}, secret="wrong-secret")
        future_wrong_secret = wrong_secret
        cases = [
            ("missing header", {}),
            ("empty Bearer", {"Authorization": "Bearer "}),
            ("Basic scheme", {"Authorization": "Basic " + token}),
            ("garbage token", {"Authorization": "Bearer garbage"}),
            ("tampered payload", {"Authorization": "Bearer " + tamper_payload}),
            ("tampered signature", {"Authorization": "Bearer " + tamper_sig}),
            ("extra signature char", {"Authorization": "Bearer " + token + "x"}),
            ("wrong secret", {"Authorization": "Bearer " + future_wrong_secret}),
            ("expired token", {"Authorization": "Bearer " + expired}),
            ("wrong role", {"Authorization": "Bearer " + wrong_role}),
            ("three parts", {"Authorization": "Bearer a.b.c"}),
        ]
        problems = []
        for label, headers in cases:
            r = c.get("/api/auth/me", headers=headers)
            d, err = jbody(r)
            ok = (
                r.status_code == 401 and err is None and isinstance(d, dict)
                and isinstance(d.get("error"), str)
            )
            if not ok:
                problems.append({"case": label, "http": r.status_code, "body": d if d is not None else short_body(r)})
        return C(not problems, expected="缺失/乱码/篡改签名/错误密钥/过期/错误角色 token → 全部 401 JSON", actual={"cases": len(cases), "problems": problems})

    rec.check(gid, "G05", "缺失/乱码/篡改签名/错误密钥/过期/错误角色 token → 401", g05)

    def g06():
        token = ctx.token
        payload_part, sig_part = token.split(".")
        tampered = ("A" if payload_part[0] != "A" else "B") + payload_part[1:] + "." + sig_part
        valid_payload = valid_create_payload(ctx.runid)
        cases = [
            ("GET", "/api/admin/posts", {}, None, "admin list no auth"),
            ("GET", "/api/admin/posts", {"Authorization": "Bearer garbage"}, None, "admin list garbage"),
            ("GET", "/api/admin/posts", {"Authorization": "Bearer " + tampered}, None, "admin list tampered"),
            ("POST", "/api/posts", {}, valid_payload, "create no auth"),
            ("POST", "/api/posts", {"Authorization": "Bearer " + tampered}, valid_payload, "create tampered"),
            ("PUT", "/api/posts/1", {}, {"title": "Hacked Title"}, "update no auth"),
            ("PUT", "/api/posts/1", {"Authorization": "Bearer garbage"}, {"title": "Hacked Title"}, "update garbage"),
            ("DELETE", "/api/posts/1", {}, None, "delete no auth"),
            ("DELETE", "/api/posts/1", {"Authorization": "Bearer " + tampered}, None, "delete tampered"),
        ]
        problems = []
        for method, path, headers, body, label in cases:
            r = c.request(method, path, headers=headers, json_body=body if body is not None else _UNSET)
            d, err = jbody(r)
            ok = r.status_code == 401 and err is None and isinstance(d, dict) and isinstance(d.get("error"), str) and "token" not in d
            if not ok:
                problems.append({"case": label, "http": r.status_code, "body": d if d is not None else short_body(r)})
        det = c.get("/api/posts/the-long-winter-of-babylonia")
        dd, _ = jbody(det)
        admin = c.get("/api/admin/posts", headers=ctx.auth())
        ad, _ = jbody(admin)
        if det.status_code != 200 or not isinstance(dd, dict) or dd.get("title") != SEED_BY_SLUG["the-long-winter-of-babylonia"]["title"]:
            problems.append({"seed post 1 altered/deleted": http_summary(det)})
        if not isinstance(ad, dict) or ad.get("total") != 14:
            problems.append({"adminTotal": ad.get("total") if isinstance(ad, dict) else None, "expected": 14})
        return C(not problems, expected="9 个未授权请求全部 401 JSON；种子文章未被改写/删除；admin total 仍为 14", actual={"cases": len(cases), "problems": problems})

    rec.check(gid, "G06", "管理接口与写接口未授权全部 401 且无副作用", g06)

    def admin_items():
        r = c.get("/api/admin/posts", headers=ctx.auth())
        d, err = jbody(r)
        return r, d, err

    def g07():
        r, d, err = admin_items()
        problems = []
        if r.status_code != 200 or err or not isinstance(d, dict):
            return C(False, expected="200 {items,total}", actual=http_summary(r))
        items = d.get("items", [])
        if d.get("total") != 14 or len(items) != 14:
            problems.append({"total": d.get("total"), "len": len(items), "expected": 14})
        slugs = [it.get("slug") for it in items]
        for slug in SEED_SLUGS:
            if slug not in slugs:
                problems.append(f"missing seed slug {slug}")
        if ctx.fixture["slug"] not in slugs or ctx.draft["slug"] not in slugs:
            problems.append("missing fixture/draft")
        draft_row = next((it for it in items if it.get("slug") == ctx.draft["slug"]), None)
        if not draft_row or draft_row.get("status") != "draft":
            problems.append({"draftRow": draft_row})
        published_rows = [it for it in items if it.get("slug") in SEED_BY_SLUG]
        if not all(it.get("status") == "published" for it in published_rows):
            problems.append("seed posts status not published")
        updated = [it.get("updatedAt") for it in items]
        if updated != sorted(updated, reverse=True):
            problems.append("not sorted updatedAt DESC")
        statuses = sorted({it.get("status") for it in items})
        if statuses != ["draft", "published"]:
            problems.append({"statuses": statuses})
        return C(not problems, expected={"total": 14, "includes": "12 seed + fixture + draft，状态含 draft/published，updatedAt DESC"}, actual={"problems": problems, "top3": [(it.get("slug"), it.get("status"), it.get("updatedAt")) for it in items[:3]]})

    rec.check(gid, "G07", "GET /api/admin/posts 包含所有状态并按 updatedAt 倒序", g07)

    def g08():
        problems = []
        r = c.get("/api/posts", params={"limit": 50})
        d, err = jbody(r)
        slugs = [it.get("slug") for it in (d or {}).get("items", [])] if isinstance(d, dict) else None
        if r.status_code != 200 or err or d.get("total") != 13 or ctx.draft["slug"] in slugs or ctx.fixture["slug"] not in slugs:
            problems.append({"public": {"http": r.status_code, "total": d.get("total") if isinstance(d, dict) else None, "hasDraft": ctx.draft["slug"] in (slugs or []), "hasFixture": ctx.fixture["slug"] in (slugs or [])}})
        r2 = c.get(f"/api/posts/{ctx.draft['slug']}")
        d2, err2 = jbody(r2)
        if not (r2.status_code == 404 and err2 is None and isinstance(d2, dict) and d2.get("code") == "POST_NOT_FOUND"):
            problems.append({"draftDetail": http_summary(r2)})
        return C(not problems, expected={"publicTotal": 13, "draftInPublic": False, "draftDetail": 404, "fixtureInPublic": True}, actual={"problems": problems})

    rec.check(gid, "G08", "文档：草稿不出现在公共列表、详情 404，admin 可见", g08)

    def g09():
        title = f"  QA Minimal Dispatch {ctx.runid}  "
        excerpt = "  A short excerpt for the minimal dispatch test.  "
        body = "  " + "## Section\n\nMinimal body content for QA dispatch creation checks. " * 2 + "  "
        payload = {"title": title, "excerpt": excerpt, "body": body, "game": "wuwa"}
        r = c.post("/api/posts", json_body=payload, headers=ctx.auth())
        d, err = jbody(r)
        post = d.get("post") if isinstance(d, dict) else None
        if r.status_code != 201 or err or not isinstance(post, dict):
            return C(False, expected="201 {post}", actual=http_summary(r))
        ctx.minimal = ctx.adopt(post)
        want_slug = f"qa-minimal-dispatch-{ctx.runid}"
        expected = {
            "slug": want_slug, "title": title.strip(), "excerpt": excerpt.strip(), "body": body.strip(),
            "game": "wuwa", "status": "draft", "tags": [], "cover": "/images/gallery/wuwa-cover.jpg",
            "coverAlt": title.strip(), "author": "Nectar Desk", "authorRole": "Contributor",
            "readTime": 5, "featured": False, "views": 0, "likes": 0, "commentCount": 0,
        }
        problems = []
        for k, v in expected.items():
            if post.get(k) != v:
                problems.append({"field": k, "actual": post.get(k), "expected": v})
        if parse_iso(post.get("createdAt")) is None or post.get("createdAt") != post.get("updatedAt"):
            problems.append({"createdAt": post.get("createdAt"), "updatedAt": post.get("updatedAt")})
        if not is_int(post.get("id")):
            problems.append({"id": post.get("id")})
        # 草稿不可见
        pub_detail = c.get(f"/api/posts/{post['slug']}")
        pub_list = c.get("/api/posts", params={"limit": 50})
        pl, _ = jbody(pub_list)
        if pub_detail.status_code != 404 or (pl or {}).get("total") != 13 or any(it.get("slug") == post["slug"] for it in (pl or {}).get("items", [])):
            problems.append({"draftVisibility": {"detailHttp": pub_detail.status_code, "publicTotal": (pl or {}).get("total")}})
        _, ad, _ = admin_items()
        if not any(it.get("id") == post["id"] and it.get("status") == "draft" for it in (ad or {}).get("items", [])):
            problems.append("not visible in admin")
        return C(not problems, expected={**expected, "createdAt=updatedAt": True, "draftPublic": "404/不在列表", "draftAdmin": "可见"}, actual={"problems": problems, "post": post})

    rec.check(gid, "G09", "POST 最小必填创建：201、slug 派生、draft 及全部默认值、trim、草稿隔离", g09)

    def g10():
        before = (admin_items()[1] or {}).get("total")
        payload = valid_create_payload(ctx.runid, slug="the-long-winter-of-babylonia")
        r = c.post("/api/posts", json_body=payload, headers=ctx.auth())
        d, err = jbody(r)
        after = (admin_items()[1] or {}).get("total")
        ok = (
            r.status_code == 409 and err is None and isinstance(d, dict)
            and d.get("code") == "SLUG_TAKEN" and isinstance(d.get("error"), str)
            and before == after
        )
        return C(ok, expected={"http": 409, "code": "SLUG_TAKEN", "totalUnchanged": before}, actual={"http": r.status_code, "body": d if d is not None else short_body(r), "before": before, "after": after})

    rec.check(gid, "G10", "显式重复 slug 创建 → 409 SLUG_TAKEN 且不新增文章", g10)

    def g11():
        base_title = f"QA Suffix Collision {ctx.runid}"
        slugs = []
        problems = []
        for i in range(3):
            r = c.post("/api/posts", json_body=valid_create_payload(ctx.runid, title=base_title), headers=ctx.auth())
            d, err = jbody(r)
            post = d.get("post") if isinstance(d, dict) else None
            if r.status_code != 201 or err or not isinstance(post, dict):
                problems.append({"iteration": i, "http": r.status_code, "body": short_body(r)})
                continue
            ctx.adopt(post)
            slugs.append(post.get("slug"))
        base_slug = f"qa-suffix-collision-{ctx.runid}"
        want = [base_slug, base_slug + "-2", base_slug + "-3"]
        if slugs != want:
            problems.append({"slugs": slugs, "expected": want})
        return C(not problems, expected={"slugs": want}, actual={"slugs": slugs, "problems": problems})

    rec.check(gid, "G11", "不传 slug 派生重复自动追加 -2/-3", g11)

    def g12():
        before = (admin_items()[1] or {}).get("total")
        bad_slugs = ["Bad-Slug", "bad slug", "bad_slug", "-leading", "double--hyphen", "a" * 81, 123]
        problems = []
        for slug in bad_slugs:
            payload = valid_create_payload(ctx.runid, slug=slug)
            r = c.post("/api/posts", json_body=payload, headers=ctx.auth())
            d, err = jbody(r)
            fields = (d or {}).get("fields") if isinstance(d, dict) else None
            ok = (
                r.status_code == 400 and err is None and isinstance(d, dict)
                and d.get("code") == "VALIDATION_ERROR" and isinstance(fields, dict) and "slug" in fields
            )
            if not ok:
                problems.append({"slug": slug if not isinstance(slug, str) or len(slug) <= 20 else f"<{len(slug)} chars>", "http": r.status_code, "body": d if d is not None else short_body(r)})
        after = (admin_items()[1] or {}).get("total")
        if before != after:
            problems.append({"adminTotalChanged": [before, after]})
        return C(not problems, expected="大写/空格/下划线/前导或双连字符/超长/非字符串 slug → 400 VALIDATION_ERROR fields.slug", actual={"cases": len(bad_slugs), "problems": problems})

    rec.check(gid, "G12", "非法 slug（大写/空格/下划线/连字符/超长/非字符串）→ 400", g12)

    # ---- 字段校验 ----
    def admin_total():
        return (admin_items()[1] or {}).get("total")

    def g13a():
        before = admin_total()
        problems = []
        for payload in [{}, {"title": "", "excerpt": "", "body": "", "game": ""}]:
            r = c.post("/api/posts", json_body=payload, headers=ctx.auth())
            d, err = jbody(r)
            fields = (d or {}).get("fields") if isinstance(d, dict) else None
            need = ["title", "excerpt", "body", "game"]
            if not (r.status_code == 400 and err is None and isinstance(d, dict) and d.get("code") == "VALIDATION_ERROR" and isinstance(fields, dict) and all(k in fields for k in need)):
                problems.append({"payload": payload, "http": r.status_code, "body": d if d is not None else short_body(r)})
        after = admin_total()
        if before != after:
            problems.append({"totalChanged": [before, after]})
        return C(not problems, expected="缺少/空 title/excerpt/body/game → 400 fields 含四个键，不新增文章", actual={"problems": problems})

    rec.check(gid, "G13a", "必填字段缺失/空 → 400 且 fields 含 title/excerpt/body/game", g13a)

    def g13b():
        before = admin_total()
        problems = []
        batch1 = {
            "title": "abc",
            "excerpt": "short",
            "body": "too short",
            "game": "minecraft",
            "readTime": 0,
            "tags": "not-an-array",
            "cover": "https://evil.example/x.jpg",
            "coverAlt": "c" * 201,
            "author": "A",
            "authorRole": "B",
            "status": "archived",
            "featured": "yes",
        }
        need1 = ["title", "excerpt", "body", "game", "readTime", "tags", "cover", "coverAlt", "author", "authorRole", "status", "featured"]
        r = c.post("/api/posts", json_body=batch1, headers=ctx.auth())
        d, err = jbody(r)
        fields = (d or {}).get("fields") if isinstance(d, dict) else None
        if not (r.status_code == 400 and err is None and isinstance(d, dict) and d.get("code") == "VALIDATION_ERROR" and isinstance(fields, dict) and all(k in fields for k in need1)):
            problems.append({"batch": "basic-invalid", "http": r.status_code, "body": d if d is not None else short_body(r)})
        batch2 = {
            "title": "T" * 141,
            "excerpt": "e" * 301,
            "body": "b" * 30001,
            "game": "PGR",
            "readTime": 61,
            "tags": ["tag"] * 7,
            "cover": "/static/images/x.jpg",
            "author": "A" * 61,
            "authorRole": "B" * 61,
            "status": "Published",
            "featured": 1,
        }
        need2 = ["title", "excerpt", "body", "game", "readTime", "tags", "cover", "author", "authorRole", "status", "featured"]
        r2 = c.post("/api/posts", json_body=batch2, headers=ctx.auth())
        d2, err2 = jbody(r2)
        fields2 = (d2 or {}).get("fields") if isinstance(d2, dict) else None
        if not (r2.status_code == 400 and err2 is None and isinstance(d2, dict) and d2.get("code") == "VALIDATION_ERROR" and isinstance(fields2, dict) and all(k in fields2 for k in need2)):
            problems.append({"batch": "bounds-and-enums", "http": r2.status_code, "body": d2 if d2 is not None else short_body(r2)})
        after = admin_total()
        if before != after:
            problems.append({"totalChanged": [before, after]})
        return C(not problems, expected="超长/非法枚举批量请求 → 400 fields 覆盖 12 个字段键；不新增文章", actual={"problems": problems, "batch1Fields": sorted((fields or {}).keys()) if isinstance(fields, dict) else None, "batch2Fields": sorted((fields2 or {}).keys()) if isinstance(fields2, dict) else None})

    rec.check(gid, "G13b", "超长与非法枚举（title/excerpt/body/game/readTime/tags/cover/coverAlt/author/authorRole/status/featured）→ 400 fields", g13b)

    def g13c():
        before = admin_total()
        batch = {
            "title": 123,
            "excerpt": None,
            "body": ["x"],
            "game": 123,
            "readTime": "abc",
            "tags": [123],
            "cover": 123,
            "coverAlt": 123,
            "author": 123,
            "authorRole": 123,
            "status": 123,
            "featured": None,
        }
        need = ["title", "excerpt", "body", "game", "readTime", "tags", "cover", "coverAlt", "author", "authorRole", "status", "featured"]
        r = c.post("/api/posts", json_body=batch, headers=ctx.auth())
        d, err = jbody(r)
        fields = (d or {}).get("fields") if isinstance(d, dict) else None
        ok = r.status_code == 400 and err is None and isinstance(d, dict) and d.get("code") == "VALIDATION_ERROR" and isinstance(fields, dict) and all(k in fields for k in need)
        after = admin_total()
        problems = []
        if not ok:
            problems.append({"http": r.status_code, "body": d if d is not None else short_body(r)})
        if before != after:
            problems.append({"totalChanged": [before, after]})
        return C(not problems, expected="全部非字符串类型 → 400 fields 覆盖 12 个键", actual={"problems": problems, "fields": sorted((fields or {}).keys()) if isinstance(fields, dict) else None})

    rec.check(gid, "G13c", "非字符串/错误类型字段批量 → 400 且 fields 全键", g13c)

    def g13d():
        before = admin_total()
        problems = []
        for tags in [[""], ["  "], ["ok", 123], ["a" * 25]]:
            payload = valid_create_payload(ctx.runid, tags=tags)
            r = c.post("/api/posts", json_body=payload, headers=ctx.auth())
            d, err = jbody(r)
            fields = (d or {}).get("fields") if isinstance(d, dict) else None
            if not (r.status_code == 400 and err is None and isinstance(d, dict) and d.get("code") == "VALIDATION_ERROR" and isinstance(fields, dict) and "tags" in fields):
                problems.append({"tags": tags, "http": r.status_code, "body": d if d is not None else short_body(r)})
        after = admin_total()
        if before != after:
            problems.append({"totalChanged": [before, after]})
        return C(not problems, expected="tags 含空/纯空白/非字符串/超 24 字符元素 → 400 fields.tags", actual={"problems": problems})

    rec.check(gid, "G13d", "tags 元素级非法（空/纯空白/非字符串/>24）→ 400 fields.tags", g13d)

    def g13e():
        before = admin_total()
        problems = []
        for value in [1.5, None, "5.5"]:
            payload = valid_create_payload(ctx.runid, readTime=value)
            r = c.post("/api/posts", json_body=payload, headers=ctx.auth())
            d, err = jbody(r)
            fields = (d or {}).get("fields") if isinstance(d, dict) else None
            if not (r.status_code == 400 and err is None and isinstance(d, dict) and d.get("code") == "VALIDATION_ERROR" and isinstance(fields, dict) and "readTime" in fields):
                problems.append({"readTime": value, "http": r.status_code, "body": d if d is not None else short_body(r)})
        if admin_total() != before:
            problems.append({"totalChanged": [before, admin_total()]})
        return C(not problems, expected="readTime 1.5/null/\"5.5\" → 400 fields.readTime", actual={"problems": problems})

    rec.check(gid, "G13e", "readTime 小数/null/非整数数字串 → 400 fields.readTime", g13e)

    def g13f():
        before = admin_total()
        r = c.post("/api/posts", json_body=valid_create_payload(ctx.runid, cover="/images/../secret.jpg"), headers=ctx.auth())
        d, err = jbody(r)
        fields = (d or {}).get("fields") if isinstance(d, dict) else None
        ok = r.status_code == 400 and err is None and isinstance(d, dict) and d.get("code") == "VALIDATION_ERROR" and isinstance(fields, dict) and "cover" in fields and admin_total() == before
        return C(ok, expected={"http": 400, "fields.cover": "present"}, actual={"http": r.status_code, "body": d if d is not None else short_body(r)})

    rec.check(gid, "G13f", "cover 含路径穿越（/images/../secret.jpg）→ 400 fields.cover", g13f)

    def g13g():
        payload = valid_create_payload(
            ctx.runid,
            slug=f"qa-unknown-fields-{ctx.runid}",
            unknownField="ignored",
            isAdmin=True,
            views=99999,
            likes=88888,
        )
        # 直接传 dict 以包含 __proto__ / constructor 键
        payload["__proto__"] = {"polluted": True}
        payload["constructor"] = {"prototype": {"admin": True}}
        r = c.post("/api/posts", json_body=payload, headers=ctx.auth())
        d, err = jbody(r)
        post = d.get("post") if isinstance(d, dict) else None
        if r.status_code != 201 or err or not isinstance(post, dict):
            return C(False, expected="201 {post}", actual=http_summary(r))
        ctx.adopt(post)
        problems = []
        for k in ["unknownField", "isAdmin", "polluted", "__proto__", "constructor"]:
            if k in post:
                problems.append({"unexpected key": k, "value": post.get(k)})
        if post.get("views") != 0 or post.get("likes") != 0:
            problems.append({"views/likes": [post.get("views"), post.get("likes")]})
        if post.get("slug") != f"qa-unknown-fields-{ctx.runid}" or post.get("status") != "draft":
            problems.append({"slug/status": [post.get("slug"), post.get("status")]})
        return C(not problems, expected="未知字段与 __proto__/constructor 被忽略：views/likes=0，响应无额外键", actual={"problems": problems, "keys": sorted(post.keys())})

    rec.check(gid, "G13g", "未知字段与 __proto__/constructor 被忽略、不污染响应", g13g)

    def g13h():
        title = ("QA Boundary " + ctx.runid + " " + "T" * 200)[:140]
        payload = {
            "title": title,
            "excerpt": "E" * 300,
            "body": "B" * 30000,
            "game": "zzz",
            "slug": f"qa-boundary-{ctx.runid}",
            "cover": "/images/gallery/zzz-cover.jpg",
            "coverAlt": "C" * 200,
            "tags": ["t" * 24, "u" * 24, "v" * 24, "w" * 24, "x" * 24, "y" * 24],
            "author": "A" * 60,
            "authorRole": "R" * 60,
            "readTime": 60,
            "status": "published",
            "featured": True,
        }
        r = c.post("/api/posts", json_body=payload, headers=ctx.auth())
        d, err = jbody(r)
        post = d.get("post") if isinstance(d, dict) else None
        if r.status_code != 201 or err or not isinstance(post, dict):
            return C(False, expected="201 {post}", actual=http_summary(r))
        ctx.adopt(post)
        problems = []
        for k in ["title", "excerpt", "body", "game", "slug", "cover", "coverAlt", "tags", "author", "authorRole", "readTime", "status", "featured"]:
            if post.get(k) != payload[k]:
                problems.append({"field": k, "actual": trunc(post.get(k), 80), "expected": trunc(payload[k], 80)})
        pub = c.get(f"/api/posts/{payload['slug']}")
        if pub.status_code != 200:
            problems.append({"publicDetailHttp": pub.status_code})
        return C(not problems, expected="全部字段处于最大合法边界时 201 并原样返回，published 可在公共详情访问", actual={"problems": problems, "id": post.get("id")})

    rec.check(gid, "G13h", "合法最大边界值创建成功（title140/excerpt300/body30000/tags6x24/readTime60 等）", g13h)

    # ---- PUT ----
    def admin_find(pid):
        _, ad, _ = admin_items()
        return next((it for it in (ad or {}).get("items", []) if it.get("id") == pid), None)

    def g14a():
        before = admin_find(ctx.minimal["id"])
        if not before:
            return C(False, expected="minimal post in admin", actual=None)
        time.sleep(0.02)
        new_title = f"QA Minimal Dispatch Renamed {ctx.runid}"
        new_excerpt = "Updated excerpt copy for the partial update check."
        r = c.put(f"/api/posts/{ctx.minimal['id']}", json_body={"title": new_title, "excerpt": new_excerpt}, headers=ctx.auth())
        d, err = jbody(r)
        post = d.get("post") if isinstance(d, dict) else None
        if r.status_code != 200 or err or not isinstance(post, dict):
            return C(False, expected="200 {post}", actual=http_summary(r))
        problems = []
        for k in ["id", "slug", "game", "author", "authorRole", "readTime", "status", "featured", "cover", "coverAlt", "tags", "views", "likes", "createdAt"]:
            if post.get(k) != before.get(k):
                problems.append({"changed unexpectedly": k, "before": before.get(k), "after": post.get(k)})
        if post.get("body") != ctx.minimal.get("body"):
            problems.append({"bodyChanged": True})
        if post.get("title") != new_title or post.get("excerpt") != new_excerpt:
            problems.append({"title/excerpt": [post.get("title"), post.get("excerpt")]})
        if not (isinstance(post.get("updatedAt"), str) and post.get("updatedAt") > before.get("updatedAt")):
            problems.append({"updatedAt": [before.get("updatedAt"), post.get("updatedAt")]})
        return C(not problems, expected="title/excerpt 更新；slug 及其他字段不变；updatedAt 变新", actual={"problems": problems, "updatedAt": post.get("updatedAt")})

    rec.check(gid, "G14a", "PUT 局部更新仅修改 title/excerpt，不动其他字段并刷新 updatedAt", g14a)

    def g14b():
        time.sleep(0.02)
        r = c.put(f"/api/posts/{ctx.minimal['id']}", json_body={"status": "published"}, headers=ctx.auth())
        d, err = jbody(r)
        post = d.get("post") if isinstance(d, dict) else None
        if r.status_code != 200 or err or not isinstance(post, dict):
            return C(False, expected="200 {post}", actual=http_summary(r))
        problems = []
        if post.get("status") != "published":
            problems.append({"status": post.get("status")})
        slug = post.get("slug")
        pub = c.get(f"/api/posts/{slug}")
        if pub.status_code != 200:
            problems.append({"publicDetailHttp": pub.status_code})
        lst = c.get("/api/posts", params={"limit": 50})
        ld, _ = jbody(lst)
        # 此时公共可见文章：12 种子 + fixture(published) + boundary(published) + 刚发布的 minimal = 15
        if not isinstance(ld, dict) or ld.get("total") != 15 or slug not in [it.get("slug") for it in ld.get("items", [])]:
            problems.append({"publicListTotal": (ld or {}).get("total"), "contains": slug in [it.get("slug") for it in (ld or {}).get("items", [])]})
        _, ad, _ = admin_items()
        items = (ad or {}).get("items", [])
        updated = [it.get("updatedAt") for it in items]
        if not items or items[0].get("id") != ctx.minimal["id"]:
            problems.append({"adminFirst": [(it.get("id"), it.get("slug")) for it in items[:3]], "expectedFirstId": ctx.minimal["id"]})
        if updated != sorted(updated, reverse=True):
            problems.append("admin not sorted updatedAt DESC")
        return C(not problems, expected="status=published；公共详情 200、公共列表 total=15 且含该 slug；admin 排序置顶", actual={"problems": problems})

    rec.check(gid, "G14b", "PUT 发布草稿：公共可见、公共列表含该文、admin 顺序置顶", g14b)

    def g14c():
        time.sleep(0.02)
        r = c.put(f"/api/posts/{ctx.minimal['id']}", json_body={"status": "draft"}, headers=ctx.auth())
        d, err = jbody(r)
        post = d.get("post") if isinstance(d, dict) else None
        if r.status_code != 200 or err or not isinstance(post, dict):
            return C(False, expected="200 {post}", actual=http_summary(r))
        slug = post.get("slug")
        problems = []
        if post.get("status") != "draft":
            problems.append({"status": post.get("status")})
        pub = c.get(f"/api/posts/{slug}")
        pd, pderr = jbody(pub)
        if not (pub.status_code == 404 and pderr is None and isinstance(pd, dict) and pd.get("code") == "POST_NOT_FOUND"):
            problems.append({"publicDetail": http_summary(pub)})
        lst = c.get("/api/posts", params={"limit": 50})
        ld, _ = jbody(lst)
        # 取消发布后公共可见：12 种子 + fixture + boundary = 14
        if (ld or {}).get("total") != 14 or slug in [it.get("slug") for it in (ld or {}).get("items", [])]:
            problems.append({"publicListTotal": (ld or {}).get("total")})
        return C(not problems, expected="status=draft；公共详情 404、公共列表 total=14 且不含该文", actual={"problems": problems})

    rec.check(gid, "G14c", "PUT 取消发布：公共详情 404、公共列表隐藏", g14c)

    def g14d():
        r = c.put(
            f"/api/posts/{ctx.minimal['id']}",
            json_body={
                "featured": True,
                "tags": ["QA", "Stability"],
                "readTime": 12,
                "author": "QA Bot",
                "authorRole": "Tester",
                "cover": "/images/gallery/pgr-cover.jpg",
                "coverAlt": "QA cover alt",
                "game": "pgr",
            },
            headers=ctx.auth(),
        )
        d, err = jbody(r)
        post = d.get("post") if isinstance(d, dict) else None
        if r.status_code != 200 or err or not isinstance(post, dict):
            return C(False, expected="200 {post}", actual=http_summary(r))
        want = {"featured": True, "tags": ["QA", "Stability"], "readTime": 12, "author": "QA Bot", "authorRole": "Tester", "cover": "/images/gallery/pgr-cover.jpg", "coverAlt": "QA cover alt", "game": "pgr", "status": "draft"}
        problems = [{"field": k, "actual": post.get(k), "expected": v} for k, v in want.items() if post.get(k) != v]
        return C(not problems, expected=want, actual={"problems": problems})

    rec.check(gid, "G14d", "PUT 更新 featured/tags/readTime/author/authorRole/cover/coverAlt/game 生效", g14d)

    def g14e():
        before = admin_find(ctx.minimal["id"])
        r = c.put(f"/api/posts/{ctx.minimal['id']}", json_body={"slug": "the-long-winter-of-babylonia"}, headers=ctx.auth())
        d, err = jbody(r)
        after = admin_find(ctx.minimal["id"])
        ok = r.status_code == 409 and err is None and isinstance(d, dict) and d.get("code") == "SLUG_TAKEN" and after.get("slug") == before.get("slug")
        return C(ok, expected={"http": 409, "code": "SLUG_TAKEN", "slugUnchanged": before.get("slug")}, actual={"http": r.status_code, "body": d if d is not None else short_body(r), "slugNow": after.get("slug")})

    rec.check(gid, "G14e", "PUT slug 与其他文章冲突 → 409 SLUG_TAKEN 且原 slug 不变", g14e)

    def g14f():
        problems = []
        for pid in ["999999", "not-a-number"]:
            r = c.put(f"/api/posts/{pid}", json_body={"title": "Valid Title"}, headers=ctx.auth())
            d, err = jbody(r)
            if not (r.status_code == 404 and err is None and isinstance(d, dict) and d.get("code") == "POST_NOT_FOUND"):
                problems.append({"id": pid, "http": r.status_code, "body": d if d is not None else short_body(r)})
        return C(not problems, expected="未知/非数字 id → 404 POST_NOT_FOUND JSON", actual={"problems": problems})

    rec.check(gid, "G14f", "PUT 未知 id / 非数字 id → 404 JSON", g14f)

    def g14g():
        before = admin_find(ctx.minimal["id"])
        r = c.put(f"/api/posts/{ctx.minimal['id']}", json_body={}, headers=ctx.auth())
        d, err = jbody(r)
        if r.status_code == 200 and err is None and isinstance(d, dict):
            post = d.get("post")
            diff = [k for k in ["title", "excerpt", "game", "slug", "status", "tags", "cover", "coverAlt", "author", "authorRole", "readTime", "featured", "views", "likes"] if post.get(k) != before.get(k)]
            ok = isinstance(post, dict) and not diff and post.get("updatedAt") >= before.get("updatedAt")
            return C(ok, expected="200 且内容字段不变（或 400 JSON 明确拒绝）；updatedAt 刷新", actual={"http": r.status_code, "changedFields": diff, "updatedAt": [before.get("updatedAt"), post.get("updatedAt") if isinstance(post, dict) else None]})
        ok = r.status_code == 400 and err is None and isinstance(d, dict) and isinstance(d.get("error"), str)
        return C(ok, expected="200 不变 或 400 JSON 拒绝", actual=http_summary(r))

    rec.check(gid, "G14g", "PUT 空 body {} 处理合理（内容不变或明确 400）", g14g)

    def g14h():
        before = admin_find(ctx.minimal["id"])
        r = c.put(f"/api/posts/{ctx.minimal['id']}", json_body={"id": 987654, "views": 123456, "likes": 54321}, headers=ctx.auth())
        d, err = jbody(r)
        after = admin_find(ctx.minimal["id"])
        if r.status_code == 200 and err is None and isinstance(d, dict) and isinstance(d.get("post"), dict):
            post = d["post"]
            ok = (
                post.get("id") == ctx.minimal["id"] and post.get("views") == before.get("views") and post.get("likes") == before.get("likes")
                and after.get("id") == ctx.minimal["id"] and after.get("views") == before.get("views") and after.get("likes") == before.get("likes")
            )
            return C(ok, expected="200 且 id/views/likes 均不可被修改", actual={"http": r.status_code, "id": post.get("id"), "views": post.get("views"), "likes": post.get("likes")})
        ok = r.status_code == 400 and err is None and isinstance(d, dict)
        return C(ok, expected="200 忽略不可变字段 或 400 拒绝", actual=http_summary(r))

    rec.check(gid, "G14h", "PUT 不允许修改 id/views/likes（被忽略或 400）", g14h)

    def g14i():
        before = admin_find(ctx.minimal["id"])
        r = c.put(f"/api/posts/{ctx.minimal['id']}", json_body={"title": "x"}, headers=ctx.auth())
        d, err = jbody(r)
        fields = (d or {}).get("fields") if isinstance(d, dict) else None
        after = admin_find(ctx.minimal["id"])
        ok = (
            r.status_code == 400 and err is None and isinstance(d, dict) and d.get("code") == "VALIDATION_ERROR"
            and isinstance(fields, dict) and "title" in fields and after.get("title") == before.get("title")
        )
        return C(ok, expected={"http": 400, "code": "VALIDATION_ERROR", "fields.title": "present", "titleUnchanged": True}, actual={"http": r.status_code, "body": d if d is not None else short_body(r), "titleNow": after.get("title")})

    rec.check(gid, "G14i", "PUT 非法字段值（title 过短）→ 400 VALIDATION_ERROR 且文章不变", g14i)

    # ---- DELETE ----
    delete_holder = {}

    def g15a():
        slug = f"qa-delete-me-{ctx.runid}"
        payload = valid_create_payload(
            ctx.runid,
            title=f"QA Delete Me {ctx.runid}",
            slug=slug,
            status="published",
        )
        r = c.post("/api/posts", json_body=payload, headers=ctx.auth())
        d, err = jbody(r)
        post = d.get("post") if isinstance(d, dict) else None
        if r.status_code != 201 or err or not isinstance(post, dict):
            return C(False, expected="201 {post}", actual=http_summary(r))
        ctx.adopt(post)
        delete_holder["post"] = post
        pid = post["id"]
        r_like = c.post(f"/api/posts/{slug}/like", json_body={"clientId": f"qa-del-{ctx.runid}"})
        r_cmt = c.post(f"/api/posts/{slug}/comments", json_body={"author": "QA Deleter", "body": "Comment that must be cascade-deleted."})
        ld, _ = jbody(r_like)
        cd, _ = jbody(r_cmt)
        api_ok = r_like.status_code == 200 and r_cmt.status_code == 201 and (ld or {}).get("liked") is True and (cd or {}).get("comment")
        r = ctx.delete_post(pid)
        empty_ok = r.status_code == 204 and len(r.content) == 0
        detail = c.get(f"/api/posts/{slug}")
        comments = c.get(f"/api/posts/{slug}/comments")
        like_after = c.post(f"/api/posts/{slug}/like", json_body={"clientId": f"qa-del2-{ctx.runid}"})
        _, ad, _ = admin_items()
        admin_has = any(it.get("id") == pid for it in (ad or {}).get("items", []))
        return C(
            api_ok and empty_ok and detail.status_code == 404 and comments.status_code == 404 and like_after.status_code == 404 and not admin_has,
            expected={"likeBefore": 200, "commentBefore": 201, "delete": "204 空 body", "after": "detail/comments/like 均 404，admin 不再包含"},
            actual={"likeHttp": r_like.status_code, "commentHttp": r_cmt.status_code, "deleteHttp": r.status_code, "deleteBodyLen": len(r.content), "detailHttp": detail.status_code, "commentsHttp": comments.status_code, "likeAfterHttp": like_after.status_code, "adminHas": admin_has},
        )

    rec.check(gid, "G15a", "DELETE 测试帖 → 204 空 body；随后详情/评论/点赞 404 且 admin 移除", g15a)

    def g15b():
        post = delete_holder.get("post")
        if not post:
            return C(False, expected="previous delete test post", actual=None)
        pid = post["id"]
        slug = post["slug"]
        problems = []
        if ctx.can_db:
            rows = {}
            for table in ["posts", "comments", "post_likes"]:
                col = "id" if table == "posts" else "post_id"
                rows[table] = ctx.db_one(f"SELECT COUNT(*) FROM {table} WHERE {col} = ?", (pid,))[0]
            if rows != {"posts": 0, "comments": 0, "post_likes": 0}:
                problems.append({"dbRows": rows})
        else:
            rec.note(gid, "G15b DB 级级联校验跳过", "--base-url 模式无法直接读临时库，仅验证 API 层 404")
        return C(not problems, expected={"dbRows": {"posts": 0, "comments": 0, "post_likes": 0}}, actual={"problems": problems, "deleteHttp": 204 if post else None, "slug": slug})

    rec.check(gid, "G15b", "DELETE 级联清除：DB 中 posts/comments/post_likes 对应行均为 0", g15b)

    def g15c():
        post = delete_holder.get("post")
        pid = post["id"] if post else 999998
        problems = []
        r = ctx.delete_post(pid)
        d, err = jbody(r)
        if not (r.status_code == 404 and err is None and isinstance(d, dict) and d.get("code") == "POST_NOT_FOUND"):
            problems.append({"repeat": http_summary(r)})
        for bad_id in ["999999", "not-a-number"]:
            r = c.delete(f"/api/posts/{bad_id}", headers=ctx.auth())
            d, err = jbody(r)
            if not (r.status_code == 404 and err is None and isinstance(d, dict) and d.get("code") == "POST_NOT_FOUND"):
                problems.append({"id": bad_id, "http": r.status_code, "body": d if d is not None else short_body(r)})
        return C(not problems, expected="重复删除/未知 id/非数字 id → 404 POST_NOT_FOUND JSON", actual={"problems": problems})

    rec.check(gid, "G15c", "DELETE 重复删除、未知 id、非数字 id → 404 JSON", g15c)

    def g15d():
        post = delete_holder.get("post")
        slug = post["slug"]
        payload = valid_create_payload(ctx.runid, title=f"QA Recreated {ctx.runid}", slug=slug, status="published")
        r = c.post("/api/posts", json_body=payload, headers=ctx.auth())
        d, err = jbody(r)
        new_post = d.get("post") if isinstance(d, dict) else None
        if r.status_code != 201 or err or not isinstance(new_post, dict):
            return C(False, expected="201 重建同 slug 成功", actual=http_summary(r))
        ctx.adopt(new_post)
        r2 = ctx.delete_post(new_post["id"])
        return C(r2.status_code == 204, expected={"recreateHttp": 201, "deleteHttp": 204}, actual={"recreateHttp": r.status_code, "newId": new_post.get("id"), "deleteHttp": r2.status_code})

    rec.check(gid, "G15d", "删除后可用同一显式 slug 重建，再次 DELETE 204", g15d)

    # ---- GET /api/admin/posts/:id（Studio 跨浏览器取回草稿正文）----
    detail_holder = {}

    def g17a():
        token = ctx.token
        payload_part, sig_part = token.split(".")
        tamper_sig = payload_part + "." + sig_part[:-1] + ("A" if sig_part[-1] != "A" else "B")
        now_s = int(time.time())
        expired = make_token({"sub": "editor", "role": "editor", "iat": now_s - 1000, "exp": now_s - 60})
        wrong_secret = make_token({"sub": "editor", "role": "editor", "iat": now_s, "exp": now_s + 3600}, secret="wrong-secret")
        cases = [
            ("missing header", {}),
            ("empty Bearer", {"Authorization": "Bearer "}),
            ("garbage token", {"Authorization": "Bearer garbage"}),
            ("tampered signature", {"Authorization": "Bearer " + tamper_sig}),
            ("wrong secret", {"Authorization": "Bearer " + wrong_secret}),
            ("expired token", {"Authorization": "Bearer " + expired}),
        ]
        target_ids = [ctx.fixture["id"]] + ([ctx.draft["id"]] if ctx.draft else [])
        problems = []
        for pid in target_ids:
            for label, headers in cases:
                r = c.get(f"/api/admin/posts/{pid}", headers=headers)
                d, err = jbody(r)
                ok = (
                    r.status_code == 401 and err is None and isinstance(d, dict)
                    and isinstance(d.get("error"), str) and "post" not in d and "token" not in d
                    and "application/json" in r.headers.get("content-type", "").lower()
                )
                if not ok:
                    problems.append({"id": pid, "case": label, "http": r.status_code, "body": d if d is not None else short_body(r)})
        return C(
            not problems,
            expected="无头/空 Bearer/乱码/篡改签名/错误密钥/过期 token 访问 GET /api/admin/posts/:id → 全部 401 JSON（published fixture 与 draft 均测）",
            actual={"cases": len(target_ids) * len(cases), "problems": problems},
        )

    rec.check(gid, "G17a", "GET /api/admin/posts/:id 未带/坏 token → 401 JSON", g17a)

    def g17b():
        body = (
            "## Admin Detail Retrieval\n\n"
            f"Draft body for the admin detail endpoint regression {ctx.runid}.\n\n"
            "- reopen from another browser\n"
            "- body must round-trip intact\n\n"
            "> Drafts are only visible through authenticated admin endpoints.\n"
        )
        payload = {
            "title": f"QA Admin Detail Draft {ctx.runid}",
            "excerpt": "Disposable draft used to verify GET /api/admin/posts/:id.",
            "body": body,
            "game": "genshin",
            "slug": f"qa-admin-detail-{ctx.runid}",
            "status": "draft",
            "tags": ["QA", "Admin Detail"],
            "author": "QA Harness",
            "authorRole": "Automation",
        }
        r = c.post("/api/posts", json_body=payload, headers=ctx.auth())
        d, err = jbody(r)
        post = d.get("post") if isinstance(d, dict) else None
        if r.status_code != 201 or err or not isinstance(post, dict):
            return C(False, expected="201 {post} 创建 admin-detail 草稿", actual=http_summary(r))
        ctx.adopt(post)
        detail_holder["draft"] = post
        problems = []

        rg = c.get(f"/api/admin/posts/{post['id']}", headers=ctx.auth())
        gd, gerr = jbody(rg)
        got = gd.get("post") if isinstance(gd, dict) else None
        if rg.status_code != 200 or gerr or not isinstance(got, dict) or "application/json" not in rg.headers.get("content-type", "").lower():
            problems.append({"draftDetail": {"http": rg.status_code, "error": gerr, "body": gd if gd is not None else short_body(rg)}})
        else:
            for k in ["id", "slug", "status", "body", "title", "excerpt", "game", "tags", "views", "likes", "createdAt", "updatedAt"]:
                if got.get(k) != post.get(k):
                    problems.append({"draftField": k, "actual": trunc(got.get(k), 160), "expected": trunc(post.get(k), 160)})

        # 草稿不得出现在公共列表/公共详情
        pl = c.get("/api/posts", params={"limit": 50})
        pld, plerr = jbody(pl)
        pub_slugs = [it.get("slug") for it in pld.get("items", [])] if isinstance(pld, dict) else []
        if pl.status_code != 200 or plerr or not isinstance(pld, dict) or post["slug"] in pub_slugs:
            problems.append({"publicList": {"http": pl.status_code, "total": (pld or {}).get("total") if isinstance(pld, dict) else None, "containsDraft": post["slug"] in pub_slugs}})
        pd = c.get(f"/api/posts/{post['slug']}")
        pdd, pderr = jbody(pd)
        if not (pd.status_code == 404 and pderr is None and isinstance(pdd, dict) and pdd.get("code") == "POST_NOT_FOUND" and "post" not in pdd):
            problems.append({"publicDetail": http_summary(pd)})

        # 已发布文章同样可取
        fx = ctx.fixture
        rp = c.get(f"/api/admin/posts/{fx['id']}", headers=ctx.auth())
        pd2, perr = jbody(rp)
        ppost = pd2.get("post") if isinstance(pd2, dict) else None
        if rp.status_code != 200 or perr or not isinstance(ppost, dict):
            problems.append({"publishedDetail": http_summary(rp)})
        else:
            for k in ["id", "slug", "status", "body", "title", "excerpt"]:
                if ppost.get(k) != fx.get(k):
                    problems.append({"publishedField": k, "actual": trunc(ppost.get(k), 160), "expected": trunc(fx.get(k), 160)})
        return C(
            not problems,
            expected={
                "draft": "带 token GET /api/admin/posts/{id} 200 → post id/slug/status=draft/body 等与创建一致",
                "public": "草稿不在 /api/posts 列表、公共详情 404 POST_NOT_FOUND",
                "published": "published fixture 同样 200 且 id/slug/status/body/title/excerpt 一致",
            },
            actual={"problems": problems, "draftId": post.get("id"), "draftSlug": post.get("slug"), "publishedId": fx.get("id")},
        )

    rec.check(gid, "G17b", "创建 draft 后 GET /api/admin/posts/:id 返回完整正文（published 亦可取，公共不可见）", g17b)

    def g17c():
        post = detail_holder.get("draft")
        if not post:
            return C(False, expected="G17b 创建的 draft", actual=None)
        pid = post["id"]
        time.sleep(0.02)
        new_body_raw = (
            "## Admin Detail Updated\n\n"
            f"Updated draft body via PUT for run {ctx.runid}; the admin detail endpoint must return this latest body.\n\n"
            "- updated\n"
            "- persisted\n\n"
            "> Latest body must round-trip through GET /api/admin/posts/:id.\n"
        )
        new_body = new_body_raw.strip()  # 契约：POST/PUT 对 body 做 trim
        r = c.put(f"/api/posts/{pid}", json_body={"body": new_body_raw}, headers=ctx.auth())
        d, err = jbody(r)
        put_post = d.get("post") if isinstance(d, dict) else None
        if r.status_code != 200 or err or not isinstance(put_post, dict):
            return C(False, expected="200 {post} from PUT", actual=http_summary(r))
        g = c.get(f"/api/admin/posts/{pid}", headers=ctx.auth())
        gd, gerr = jbody(g)
        got = gd.get("post") if isinstance(gd, dict) else None
        problems = []
        if g.status_code != 200 or gerr or not isinstance(got, dict):
            problems.append({"detail": http_summary(g)})
        else:
            if got.get("body") != new_body:
                problems.append({"bodyMatchesUpdated": got.get("body") == new_body, "actualBody": trunc(got.get("body"), 160)})
            if put_post.get("body") != new_body:
                problems.append({"putBodyMatches": put_post.get("body") == new_body})
            before_ts = post.get("updatedAt")
            after_ts = got.get("updatedAt")
            if not (
                isinstance(after_ts, str) and parse_iso(after_ts) is not None
                and isinstance(before_ts, str) and after_ts > before_ts
            ):
                problems.append({"updatedAtAdvanced": [before_ts, after_ts]})
            if after_ts != put_post.get("updatedAt"):
                problems.append({"updatedAtMatchesPut": [after_ts, put_post.get("updatedAt")]})
            for k, v in [("id", pid), ("slug", post["slug"]), ("status", "draft"), ("title", post["title"])]:
                if got.get(k) != v:
                    problems.append({"field": k, "actual": got.get(k), "expected": v})
        return C(
            not problems,
            expected="PUT 修改 body 后 GET /api/admin/posts/:id 200 返回最新 body；updatedAt 变新且与 PUT 一致；id/slug/status/title 不变",
            actual={"problems": problems, "updatedAt": [post.get("updatedAt"), got.get("updatedAt") if isinstance(got, dict) else None]},
        )

    rec.check(gid, "G17c", "PUT 修改正文后再次 GET /api/admin/posts/:id 反映最新 body 与 updatedAt", g17c)

    def g17d():
        cases = ["999999", "abc", "1.5"]
        problems = []
        for pid in cases:
            r = c.get(f"/api/admin/posts/{pid}", headers=ctx.auth())
            d, err = jbody(r)
            ok = (
                r.status_code == 404 and err is None and isinstance(d, dict)
                and isinstance(d.get("error"), str) and d.get("code") == "POST_NOT_FOUND"
                and "post" not in d
                and "application/json" in r.headers.get("content-type", "").lower()
            )
            if not ok:
                problems.append({"id": pid, "http": r.status_code, "body": d if d is not None else short_body(r)})
        return C(not problems, expected="不存在 id 999999 与非法 id abc/1.5 → 全部 404 JSON POST_NOT_FOUND（无 post 字段）", actual={"cases": cases, "problems": problems})

    rec.check(gid, "G17d", "GET /api/admin/posts/:id 不存在/非法 id → 404 JSON", g17d)

    def g17e():
        post = detail_holder.get("draft")
        if not post:
            return C(False, expected="G17b 创建的 draft", actual=None)
        pid = post["id"]
        _, ad_before, _ = admin_items()
        before_total = (ad_before or {}).get("total")
        dr = ctx.delete_post(pid)
        problems = []
        if dr.status_code != 204:
            problems.append({"deleteHttp": dr.status_code, "body": short_body(dr)})
        for attempt in (1, 2):
            g = c.get(f"/api/admin/posts/{pid}", headers=ctx.auth())
            d, err = jbody(g)
            ok = (
                g.status_code == 404 and err is None and isinstance(d, dict)
                and isinstance(d.get("error"), str) and d.get("code") == "POST_NOT_FOUND"
                and "post" not in d
                and "application/json" in g.headers.get("content-type", "").lower()
            )
            if not ok:
                problems.append({"afterDeleteAttempt": attempt, "http": g.status_code, "body": d if d is not None else short_body(g)})
        _, ad_after, _ = admin_items()
        after_total = (ad_after or {}).get("total")
        after_items = (ad_after or {}).get("items", []) if isinstance(ad_after, dict) else []
        if is_int(before_total) and after_total != before_total - 1:
            problems.append({"adminTotal": [before_total, after_total]})
        if any(it.get("id") == pid for it in after_items):
            problems.append({"stillInAdminList": pid})
        if ctx.can_db:
            row = ctx.db_one("SELECT COUNT(*) FROM posts WHERE id = ?", (pid,))
            if not row or row[0] != 0:
                problems.append({"dbPosts": row[0] if row else None})
        pub = c.get(f"/api/posts/{post['slug']}")
        if pub.status_code != 404:
            problems.append({"publicDetailAfterDeleteHttp": pub.status_code})
        return C(
            not problems,
            expected={"deleteHttp": 204, "adminDetailAfterDelete": "404 JSON POST_NOT_FOUND", "repeatGet": 404, "adminTotal": "before-1", "publicDetail": 404},
            actual={"problems": problems, "beforeTotal": before_total, "afterTotal": after_total},
        )

    rec.check(gid, "G17e", "DELETE 草稿后 GET /api/admin/posts/:id → 404 JSON 且 admin 列表恢复", g17e)

    def g16():
        ids = []
        for p in [ctx.minimal]:
            if p:
                ids.append(p["id"])
        # 清理 G 组其余新建：suffix×3、unknown-fields、boundary、admin-detail、draft
        _, ad, _ = admin_items()
        items = (ad or {}).get("items", [])
        for it in items:
            slug = it.get("slug", "")
            if slug.startswith("qa-suffix-collision-") or slug.startswith("qa-unknown-fields-") or slug.startswith("qa-boundary-") or slug.startswith("qa-admin-detail-"):
                ids.append(it["id"])
        if ctx.draft:
            ids.append(ctx.draft["id"])
        problems = []
        for pid in sorted(set(ids)):
            r = ctx.delete_post(pid)
            if r.status_code not in (204, 404):
                problems.append({"id": pid, "http": r.status_code})
        _, ad2, _ = admin_items()
        remaining = (ad2 or {}).get("items", [])
        if (ad2 or {}).get("total") != 13 or any(it.get("slug") not in SEED_BY_SLUG and it.get("slug") != ctx.fixture["slug"] for it in remaining):
            problems.append({"adminTotal": (ad2 or {}).get("total"), "nonSeedSlugs": [it.get("slug") for it in remaining if it.get("slug") not in SEED_BY_SLUG]})
        return C(not problems, expected="G 组测试帖清理后 admin total=13（12 种子 + fixture），仅剩 fixture", actual={"problems": problems, "deleted": len(set(ids)), "adminTotal": (ad2 or {}).get("total")})

    rec.check(gid, "G16", "G 组测试帖与 draft 清理完成，仅保留种子 + fixture", g16)


# ---------------------------------------------------------------------------
# H: 错误处理与安全
# ---------------------------------------------------------------------------


def section_h(ctx, rec):
    gid = "H"
    c = ctx.client

    def h01():
        cases = [
            ("GET", "/api/does-not-exist"),
            ("GET", "/api/v1/unknown"),
            ("POST", "/api/unknown-route"),
            ("DELETE", "/api/posts"),
            ("PATCH", "/api/posts/1"),
        ]
        problems = []
        for method, path in cases:
            r = c.request(method, path)
            d, err = jbody(r)
            ok = (
                r.status_code == 404 and err is None and isinstance(d, dict)
                and d.get("code") == "NOT_FOUND" and isinstance(d.get("error"), str)
                and "application/json" in r.headers.get("content-type", "").lower()
            )
            if not ok:
                problems.append({"method": method, "path": path, "http": r.status_code, "body": d if d is not None else short_body(r)})
        return C(not problems, expected="所有未知 /api/* 路由 404 application/json（含 error/code=NOT_FOUND），非 HTML", actual={"cases": len(cases), "problems": problems})

    rec.check(gid, "H01", "未知 /api/* 路由统一返回 JSON 404（非 HTML）", h01)

    def h02():
        before_sub = (jbody(c.get("/api/subscribers/count"))[0] or {}).get("count")
        before_admin = (jbody(c.get("/api/admin/posts", headers=ctx.auth()))[0] or {}).get("total")
        malformed = [
            ("POST", "/api/subscribers", {}, '{"email": "broken"'),
            ("POST", "/api/auth/login", {}, "{bad json}"),
            ("POST", "/api/posts", ctx.auth(), '{"title": '),
        ]
        problems = []
        for method, path, headers, raw in malformed:
            hdrs = {"Content-Type": "application/json", **headers}
            r = c.request(method, path, headers=hdrs, data=raw)
            d, err = jbody(r)
            ok = (
                r.status_code == 400 and err is None and isinstance(d, dict)
                and d.get("code") == "INVALID_JSON"
                and "application/json" in r.headers.get("content-type", "").lower()
            )
            if not ok:
                problems.append({"path": path, "http": r.status_code, "body": d if d is not None else short_body(r)})
        after_sub = (jbody(c.get("/api/subscribers/count"))[0] or {}).get("count")
        after_admin = (jbody(c.get("/api/admin/posts", headers=ctx.auth()))[0] or {}).get("total")
        if before_sub != after_sub or before_admin != after_admin:
            problems.append({"sideEffects": {"sub": [before_sub, after_sub], "admin": [before_admin, after_admin]}})
        return C(not problems, expected="malformed JSON（Content-Type: application/json）→ 400 JSON code=INVALID_JSON，无副作用", actual={"cases": len(malformed), "problems": problems})

    rec.check(gid, "H02", "malformed JSON → JSON 400 INVALID_JSON（subscribers/login/posts）", h02)

    def h03():
        before_sub = (jbody(c.get("/api/subscribers/count"))[0] or {}).get("count")
        before_admin = (jbody(c.get("/api/admin/posts", headers=ctx.auth()))[0] or {}).get("total")
        big = '{"email":"a@b.co","pad":"' + ("x" * 1_200_000) + '"}'
        problems = []
        for path, headers in [("/api/subscribers", {}), ("/api/posts", ctx.auth())]:
            hdrs = {"Content-Type": "application/json", **headers}
            r = c.request("POST", path, headers=hdrs, data=big)
            d, err = jbody(r)
            ok = (
                r.status_code == 413 and err is None and isinstance(d, dict)
                and d.get("code") == "PAYLOAD_TOO_LARGE"
                and "application/json" in r.headers.get("content-type", "").lower()
            )
            if not ok:
                problems.append({"path": path, "http": r.status_code, "body": d if d is not None else short_body(r)})
        after_sub = (jbody(c.get("/api/subscribers/count"))[0] or {}).get("count")
        after_admin = (jbody(c.get("/api/admin/posts", headers=ctx.auth()))[0] or {}).get("total")
        if before_sub != after_sub or before_admin != after_admin:
            problems.append({"sideEffects": {"sub": [before_sub, after_sub], "admin": [before_admin, after_admin]}})
        return C(not problems, expected=">1MB JSON body → 413 JSON code=PAYLOAD_TOO_LARGE，无副作用", actual={"cases": 2, "problems": problems})

    rec.check(gid, "H03", "超大 body（>1mb）→ JSON 413 PAYLOAD_TOO_LARGE", h03)

    def h04():
        logs = []
        for src, client in [("isolated", ctx.client)] + ([("prod", ctx.prod_client)] if ctx.prod_client else []):
            for entry in client.error_log:
                item = dict(entry)
                item["source"] = src
                logs.append(item)
        problems = []
        if not logs:
            problems.append("error_log 为空（此前应已有多次预期 4xx）")
        for e in logs:
            body = e.get("body", "")
            ct = (e.get("contentType") or "").lower()
            if e.get("status", 0) >= 500:
                problems.append({"5xx": e["status"], "url": e["url"], "body": trunc(body, 160)})
            if "application/json" not in ct:
                problems.append({"nonJsonContentType": ct, "url": e["url"], "status": e["status"]})
            try:
                parsed = json.loads(body)
                if not isinstance(parsed, dict) or not isinstance(parsed.get("error"), str):
                    problems.append({"badErrorShape": trunc(body, 160), "url": e["url"]})
            except Exception:  # noqa: BLE001
                problems.append({"unparseableErrorBody": trunc(body, 160), "url": e["url"], "status": e["status"]})
            low = body.lower()
            for marker in MALFORMED_MARKERS:
                if marker in low:
                    problems.append({"leak": marker, "url": e["url"], "body": trunc(body, 180)})
        return C(not problems, expected="所有 4xx/5xx 响应均为 JSON（含 error 字符串）、状态码 <500、正文无 HTML/堆栈//workspace/node_modules/SQLITE_BUSY 泄露", actual={"errorResponsesAudited": len(logs), "problems": problems[:20], "problemCount": len(problems)})

    rec.check(gid, "H04", "全部错误响应为 JSON，无 HTML/堆栈/路径泄露，且无任何 5xx", h04)

    def h05():
        client_id = f"qa-proto-{ctx.runid}"
        payload = {"__proto__": {"polluted": True}, "constructor": {"prototype": {"admin": True}}, "clientId": client_id}
        r = c.post(f"/api/posts/{ctx.fixture['slug']}/like", json_body=payload)
        d, err = jbody(r)
        ok_first = r.status_code == 200 and err is None and isinstance(d, dict) and set(d.keys()) == {"liked", "likes"} and d.get("liked") is True and d.get("likes") == 1
        r2 = c.post(f"/api/posts/{ctx.fixture['slug']}/like", json_body={"clientId": client_id})
        d2, err2 = jbody(r2)
        ok_second = r2.status_code == 200 and err2 is None and isinstance(d2, dict) and d2.get("liked") is False and d2.get("likes") == 0
        h = c.get("/api/health")
        hd, _ = jbody(h)
        health_ok = h.status_code == 200 and isinstance(hd, dict) and hd.get("status") == "ok"
        return C(ok_first and ok_second and health_ok, expected={"first": {"liked": True, "likes": 1}, "second": {"liked": False, "likes": 0}, "responseKeys": ["liked", "likes"], "health": 200}, actual={"first": {"http": r.status_code, "body": d if d is not None else short_body(r)}, "second": {"http": r2.status_code, "body": d2 if d2 is not None else short_body(r2)}, "healthHttp": h.status_code})

    rec.check(gid, "H05", "带 __proto__/constructor 的请求体不异常、不污染响应", h05)

    def h06():
        problems = []
        r = c.get("/api/health", headers={"Origin": "https://example.test"})
        h = {k.lower(): v for k, v in r.headers.items()}
        if h.get("access-control-allow-origin") not in ("*", "https://example.test"):
            problems.append({"healthCors": h.get("access-control-allow-origin")})
        if "x-powered-by" in h:
            problems.append({"x-powered-by": h.get("x-powered-by")})
        if h.get("x-content-type-options", "").lower() != "nosniff":
            problems.append({"nosniff": h.get("x-content-type-options")})
        if "application/json" not in h.get("content-type", "").lower():
            problems.append({"healthContentType": h.get("content-type")})
        pre = c.options(
            "/api/posts",
            headers={
                "Origin": "https://example.test",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,authorization",
            },
        )
        ph = {k.lower(): v for k, v in pre.headers.items()}
        if pre.status_code not in (200, 204):
            problems.append({"preflightStatus": pre.status_code})
        if ph.get("access-control-allow-origin") not in ("*", "https://example.test"):
            problems.append({"preflightCors": ph.get("access-control-allow-origin")})
        methods = ph.get("access-control-allow-methods", "").upper()
        for m in ["POST", "PUT", "DELETE", "GET"]:
            if m not in methods:
                problems.append({"preflightMissingMethod": m, "allowMethods": methods})
        allow_headers = ph.get("access-control-allow-headers", "").lower()
        for hname in ["content-type", "authorization"]:
            if hname not in allow_headers:
                problems.append({"preflightMissingHeader": hname, "allowHeaders": allow_headers})
        g = c.get("/api/gallery", headers={"Origin": "https://example.test"})
        gh = {k.lower(): v for k, v in g.headers.items()}
        if gh.get("access-control-allow-origin") not in ("*", "https://example.test"):
            problems.append({"galleryCors": gh.get("access-control-allow-origin")})
        return C(not problems, expected="ACAO 存在；OPTIONS 预检 2xx 且允许 POST/PUT/DELETE/GET 与 content-type/authorization；nosniff；无 x-powered-by", actual={"problems": problems, "preflightStatus": pre.status_code, "allowMethods": ph.get("access-control-allow-methods"), "allowHeaders": ph.get("access-control-allow-headers")})

    rec.check(gid, "H06", "CORS 头/预检与安全响应头（nosniff、无 x-powered-by）", h06)


# ---------------------------------------------------------------------------
# I: 并发与负载
# ---------------------------------------------------------------------------


def section_i(ctx, rec, mgr):
    gid = "I"
    c = ctx.client
    base = ctx.base
    fixture_slug = ctx.fixture["slug"]
    fixture_id = ctx.fixture["id"]

    # I01 并发 60 混合读
    def i01():
        paths = (
            ["/api/health"] * 15
            + ["/api/posts?limit=5"] * 15
            + ["/api/posts/the-long-winter-of-babylonia"] * 15
            + ["/api/gallery?game=pgr"] * 15
        )
        # 交错排列，避免同类请求扎堆
        mixed = []
        for i in range(15):
            mixed.extend([paths[i], paths[15 + i], paths[30 + i], paths[45 + i]])

        def one(path):
            t0 = time.perf_counter()
            try:
                r = requests.get(base + path, timeout=20)
                ms = (time.perf_counter() - t0) * 1000
                try:
                    d = r.json()
                    jerr = None
                except Exception as exc:  # noqa: BLE001
                    d, jerr = None, f"{type(exc).__name__}"
                shape_ok = True
                if jerr is None:
                    if path == "/api/health":
                        shape_ok = isinstance(d, dict) and d.get("status") == "ok"
                    elif path.startswith("/api/posts?"):
                        shape_ok = isinstance(d, dict) and isinstance(d.get("items"), list) and len(d["items"]) == 5
                    elif path == "/api/posts/the-long-winter-of-babylonia":
                        shape_ok = isinstance(d, dict) and d.get("slug") == "the-long-winter-of-babylonia"
                    elif path.startswith("/api/gallery"):
                        shape_ok = isinstance(d, dict) and isinstance(d.get("items"), list) and all(it.get("game") == "pgr" for it in d["items"])
                return {"path": path, "status": r.status_code, "jsonError": jerr, "shapeOk": shape_ok, "ms": ms}
            except Exception as exc:  # noqa: BLE001
                return {"path": path, "status": None, "error": f"{type(exc).__name__}: {exc}", "ms": (time.perf_counter() - t0) * 1000}

        t0 = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=60) as pool:
            results = list(pool.map(one, mixed))
        wall_ms = (time.perf_counter() - t0) * 1000
        lat = [r["ms"] for r in results]
        bad = [r for r in results if r.get("status") != 200 or r.get("jsonError") or not r.get("shapeOk") or r.get("error")]
        zero_5xx = all(not (r.get("status") and 500 <= r["status"] < 600) for r in results)
        ctx.metrics["concurrent60MixedReads"] = {
            "requests": len(results),
            "wallMs": round(wall_ms, 2),
            "latencyMs": latency_stats(lat),
            "non200": sum(1 for r in results if r.get("status") != 200),
            "nonJson": sum(1 for r in results if r.get("jsonError")),
            "fiveXx": sum(1 for r in results if r.get("status") and 500 <= r["status"] < 600),
            "badShape": sum(1 for r in results if not r.get("shapeOk")),
            "failures": bad[:8],
        }
        return C(len(results) == 60 and not bad and zero_5xx, expected="60 个并发混合读全部 200、JSON 可解析、形状正确、零 5xx", actual=ctx.metrics["concurrent60MixedReads"])

    rec.check(gid, "I01", "并发 60 个混合读请求：全部 200、JSON 可解析、零 5xx", i01)

    # I02 顺序 300 混合读 + 延迟指标
    def i02():
        seed_slugs = SEED_SLUGS
        plan = []
        for i in range(60):
            plan.append("/api/health")
            plan.append("/api/posts")
            plan.append(f"/api/posts/{seed_slugs[i % 12]}")
            plan.append("/api/gallery?featured=true")
            plan.append(f"/api/posts?game={GAME_IDS[i % 5]}&sort=quick&limit=5")
            # 5 × 60 = 300
        assert len(plan) == 300
        session = c.s
        lat = []
        failures = []
        non_json = 0
        five_xx = 0
        t0 = time.perf_counter()
        for idx, path in enumerate(plan):
            r0 = time.perf_counter()
            try:
                r = session.get(base + path, timeout=15)
                ms = (time.perf_counter() - r0) * 1000
                lat.append(ms)
                if r.status_code != 200:
                    failures.append({"index": idx, "path": path, "http": r.status_code})
                    if 500 <= r.status_code < 600:
                        five_xx += 1
                    continue
                try:
                    d = r.json()
                except Exception:  # noqa: BLE001
                    non_json += 1
                    failures.append({"index": idx, "path": path, "error": "invalid json"})
                    continue
                if path == "/api/health" and not (isinstance(d, dict) and d.get("status") == "ok"):
                    failures.append({"index": idx, "path": path, "error": "bad health shape"})
                elif path.startswith("/api/posts?") and not (isinstance(d, dict) and isinstance(d.get("items"), list)):
                    failures.append({"index": idx, "path": path, "error": "bad list shape"})
                elif path.startswith("/api/posts/") and not (isinstance(d, dict) and d.get("slug") == path.rsplit("/", 1)[-1]):
                    failures.append({"index": idx, "path": path, "error": "bad detail shape"})
                elif path.startswith("/api/gallery") and not (isinstance(d, dict) and isinstance(d.get("items"), list)):
                    failures.append({"index": idx, "path": path, "error": "bad gallery shape"})
            except Exception as exc:  # noqa: BLE001
                failures.append({"index": idx, "path": path, "error": f"{type(exc).__name__}: {exc}"})
        wall_ms = (time.perf_counter() - t0) * 1000
        stats = latency_stats(lat)
        stats["wallMs"] = round(wall_ms, 2)
        stats["failures"] = len(failures)
        stats["nonJson"] = non_json
        stats["fiveXx"] = five_xx
        ctx.metrics["sequential300MixedReads"] = {**stats, "sampleFailures": failures[:8], "note": "keep-alive Session，顺序执行，混合 health/posts/detail/gallery/filter&sort"}
        return C(len(plan) == 300 and not failures and non_json == 0 and five_xx == 0, expected="300 个顺序混合读零失败、零 5xx、全部 JSON；记录 min/median/p95/max 延迟", actual=ctx.metrics["sequential300MixedReads"])

    rec.check(gid, "I02", "顺序 300 个混合读：零失败/零 5xx，并记录延迟分位", i02)

    # I03 并发 30 点赞
    def i03():
        _, det, _ = (lambda r: (r.status_code, jbody(r)[0], jbody(r)[1]))(c.get(f"/api/posts/{fixture_slug}"))
        base_likes = det.get("likes") if isinstance(det, dict) else None
        clients = [f"qa-load-{ctx.runid}-{i:02d}" for i in range(30)]

        def like_one(cid):
            t0 = time.perf_counter()
            try:
                r = requests.post(base + f"/api/posts/{fixture_slug}/like", json={"clientId": cid}, timeout=20)
                ms = (time.perf_counter() - t0) * 1000
                try:
                    d = r.json()
                    jerr = None
                except Exception as exc:  # noqa: BLE001
                    d, jerr = None, f"{type(exc).__name__}"
                return {"cid": cid, "status": r.status_code, "body": d, "jsonError": jerr, "ms": ms}
            except Exception as exc:  # noqa: BLE001
                return {"cid": cid, "status": None, "error": f"{type(exc).__name__}: {exc}", "ms": (time.perf_counter() - t0) * 1000}

        t0 = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=30) as pool:
            results = list(pool.map(like_one, clients))
        wall_ms = (time.perf_counter() - t0) * 1000
        problems = []
        if any(r.get("status") != 200 or r.get("jsonError") for r in results):
            problems.append({"non200": [r for r in results if r.get("status") != 200 or r.get("jsonError")][:5]})
        returned_likes = sorted(r["body"].get("likes") for r in results if isinstance(r.get("body"), dict) and is_int(r["body"].get("likes")))
        if any(not (isinstance(r.get("body"), dict) and r["body"].get("liked") is True) for r in results):
            problems.append("some liked != true")
        if returned_likes != list(range((base_likes or 0) + 1, (base_likes or 0) + 31)):
            problems.append({"returnedLikes": returned_likes})
        _, det2, _ = (lambda r: (r.status_code, jbody(r)[0], jbody(r)[1]))(c.get(f"/api/posts/{fixture_slug}"))
        after_likes = det2.get("likes") if isinstance(det2, dict) else None
        if after_likes != (base_likes or 0) + 30:
            problems.append({"detailLikes": after_likes, "expected": (base_likes or 0) + 30})
        if ctx.can_db:
            db_likes = ctx.db_one("SELECT likes FROM posts WHERE id = ?", (fixture_id,))[0]
            db_rows = ctx.db_one("SELECT COUNT(*) FROM post_likes WHERE post_id = ?", (fixture_id,))[0]
            if db_likes != (base_likes or 0) + 30 or db_rows != 30:
                problems.append({"dbLikes": db_likes, "dbLikeRows": db_rows})
        stats = latency_stats([r["ms"] for r in results])
        ctx.metrics["concurrent30Likes"] = {"wallMs": round(wall_ms, 2), "latencyMs": stats, "baseLikes": base_likes, "afterLikes": after_likes, "returnedLikesRange": [returned_likes[0], returned_likes[-1]] if returned_likes else None, "requests": 30}
        return C(not problems, expected={"allHttp": 200, "liked": True, "likesDelta": 30, "detailLikes": (base_likes or 0) + 30, "dbLikeRows": 30}, actual={"problems": problems, "metrics": ctx.metrics["concurrent30Likes"]})

    rec.check(gid, "I03", "并发 30 个不同 clientId 点赞：全部成功且计数精确 +30", i03)

    # I04 并发 30 取消
    def i04():
        _, det, _ = (lambda r: (r.status_code, jbody(r)[0], jbody(r)[1]))(c.get(f"/api/posts/{fixture_slug}"))
        base_likes = det.get("likes") if isinstance(det, dict) else None
        clients = [f"qa-load-{ctx.runid}-{i:02d}" for i in range(30)]

        def unlike_one(cid):
            t0 = time.perf_counter()
            try:
                r = requests.post(base + f"/api/posts/{fixture_slug}/like", json={"clientId": cid}, timeout=20)
                ms = (time.perf_counter() - t0) * 1000
                try:
                    d = r.json()
                    jerr = None
                except Exception as exc:  # noqa: BLE001
                    d, jerr = None, f"{type(exc).__name__}"
                return {"cid": cid, "status": r.status_code, "body": d, "jsonError": jerr, "ms": ms}
            except Exception as exc:  # noqa: BLE001
                return {"cid": cid, "status": None, "error": f"{type(exc).__name__}: {exc}", "ms": (time.perf_counter() - t0) * 1000}

        t0 = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=30) as pool:
            results = list(pool.map(unlike_one, clients))
        wall_ms = (time.perf_counter() - t0) * 1000
        problems = []
        if any(r.get("status") != 200 or r.get("jsonError") for r in results):
            problems.append({"non200": [r for r in results if r.get("status") != 200 or r.get("jsonError")][:5]})
        if any(not (isinstance(r.get("body"), dict) and r["body"].get("liked") is False) for r in results):
            problems.append("some liked != false")
        returned_likes = sorted(r["body"].get("likes") for r in results if isinstance(r.get("body"), dict) and is_int(r["body"].get("likes")))
        if returned_likes != list(range(base_likes or 0, (base_likes or 0) - 30, -1)) and returned_likes != list(range((base_likes or 0) - 30, (base_likes or 0))):
            problems.append({"returnedLikes": returned_likes, "base": base_likes})
        _, det2, _ = (lambda r: (r.status_code, jbody(r)[0], jbody(r)[1]))(c.get(f"/api/posts/{fixture_slug}"))
        after_likes = det2.get("likes") if isinstance(det2, dict) else None
        if after_likes != (base_likes or 0) - 30:
            problems.append({"detailLikes": after_likes})
        if ctx.can_db:
            db_rows = ctx.db_one("SELECT COUNT(*) FROM post_likes WHERE post_id = ?", (fixture_id,))[0]
            db_likes = ctx.db_one("SELECT likes FROM posts WHERE id = ?", (fixture_id,))[0]
            if db_rows != 0 or db_likes != 0:
                problems.append({"dbLikeRows": db_rows, "dbLikes": db_likes})
        stats = latency_stats([r["ms"] for r in results])
        ctx.metrics["concurrent30Unlikes"] = {"wallMs": round(wall_ms, 2), "latencyMs": stats, "baseLikes": base_likes, "afterLikes": after_likes, "requests": 30}
        return C(not problems, expected={"allHttp": 200, "liked": False, "likesRestored": 0, "dbLikeRows": 0}, actual={"problems": problems, "metrics": ctx.metrics["concurrent30Unlikes"]})

    rec.check(gid, "I04", "并发 30 个取消点赞：全部成功且计数还原为 0", i04)

    # I05 并发 20 个读 + 少量写
    def i05():
        before_comments = (c.get(f"/api/posts/{fixture_slug}/comments").json() or {}).get("total")
        slug_a = f"qa-concurrent-a-{ctx.runid}"
        slug_b = f"qa-concurrent-b-{ctx.runid}"
        payload_a = valid_create_payload(ctx.runid, title=f"QA Concurrent A {ctx.runid}", slug=slug_a, status="draft")
        payload_b = valid_create_payload(ctx.runid, title=f"QA Concurrent B {ctx.runid}", slug=slug_b, status="draft")
        tasks = []
        read_paths = [
            "/api/health",
            "/api/posts",
            "/api/posts/the-long-winter-of-babylonia",
            "/api/gallery?game=pgr",
        ]
        for i in range(16):
            tasks.append(("read", read_paths[i % 4]))
        tasks.append(("comment", "First concurrent comment from QA load test."))
        tasks.append(("comment", "Second concurrent comment from QA load test."))
        tasks.append(("create", payload_a))
        tasks.append(("create", payload_b))

        def run_task(task):
            kind = task[0]
            t0 = time.perf_counter()
            try:
                if kind == "read":
                    r = requests.get(base + task[1], timeout=20)
                    want = 200
                elif kind == "comment":
                    r = requests.post(base + f"/api/posts/{fixture_slug}/comments", json={"author": "QA Load", "body": task[1]}, timeout=20)
                    want = 201
                else:
                    r = requests.post(base + "/api/posts", json=task[1], headers=ctx.auth(), timeout=20)
                    want = 201
                ms = (time.perf_counter() - t0) * 1000
                text = r.text
                try:
                    d = r.json()
                    jerr = None
                except Exception as exc:  # noqa: BLE001
                    d, jerr = None, f"{type(exc).__name__}"
                return {"kind": kind, "status": r.status_code, "want": want, "jsonError": jerr, "busy": ("sqlite_busy" in text.lower() or "database is locked" in text.lower()), "body": d, "ms": ms}
            except Exception as exc:  # noqa: BLE001
                return {"kind": kind, "status": None, "want": None, "error": f"{type(exc).__name__}: {exc}", "busy": False, "ms": (time.perf_counter() - t0) * 1000}

        t0 = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
            results = list(pool.map(run_task, tasks))
        wall_ms = (time.perf_counter() - t0) * 1000
        problems = []
        bad = [r for r in results if r.get("status") != r.get("want") or r.get("jsonError") or r.get("busy") or r.get("error")]
        if bad:
            problems.append({"bad": bad[:5]})
        for r in results:
            if r.get("kind") == "create" and r.get("status") == 201 and isinstance(r.get("body"), dict):
                post = r["body"].get("post")
                if isinstance(post, dict):
                    ctx.adopt(post)
        # 验证写入生效
        comments_now = (c.get(f"/api/posts/{fixture_slug}/comments").json() or {}).get("total")
        if comments_now != (before_comments or 0) + 2:
            problems.append({"commentsNow": comments_now, "expected": (before_comments or 0) + 2})
        _, ad, _ = (lambda r: (r.status_code, jbody(r)[0], jbody(r)[1]))(c.get("/api/admin/posts", headers=ctx.auth()))
        items = (ad or {}).get("items", [])
        created_ids = [it["id"] for it in items if it.get("slug") in (slug_a, slug_b)]
        if len(created_ids) != 2:
            problems.append({"createdConcurrentPosts": len(created_ids)})
        pub = c.get("/api/posts", params={"limit": 50}).json() or {}
        if pub.get("total") != 13 or any(it.get("slug") in (slug_a, slug_b) for it in pub.get("items", [])):
            problems.append({"publicTotal": pub.get("total")})
        # 清理并发创建的草稿
        for pid in created_ids:
            dr = ctx.delete_post(pid)
            if dr.status_code != 204:
                problems.append({"cleanupDelete": pid, "http": dr.status_code})
        # 服务器日志检查 SQLITE_BUSY / Unhandled error
        if mgr is not None:
            log = mgr.read_log().lower()
            for marker in ["sqlite_busy", "database is locked", "unhandled error"]:
                if marker in log:
                    problems.append({"serverLogLeak": marker})
        stats = latency_stats([r["ms"] for r in results])
        ctx.metrics["concurrent20MixedReadWrite"] = {"wallMs": round(wall_ms, 2), "latencyMs": stats, "tasks": len(tasks), "reads": 16, "writes": 4}
        return C(not problems, expected="20 并发（16 读 + 2 评论 + 2 草稿创建）全部期望状态码、JSON 可解析、零 5xx/SQLITE_BUSY、写入生效、服务器日志无 SQLITE_BUSY/Unhandled error", actual={"problems": problems, "metrics": ctx.metrics["concurrent20MixedReadWrite"]})

    rec.check(gid, "I05", "并发 20 混合读+少量写：无 5xx/SQLITE_BUSY、写入生效且草稿可清理", i05)

    # I06 清理 fixture 并验证级联/干净状态
    def i06():
        problems = []
        pre_comments = (c.get(f"/api/posts/{fixture_slug}/comments").json() or {}).get("total")
        r = ctx.delete_post(fixture_id)
        if r.status_code != 204:
            problems.append({"deleteHttp": r.status_code})
        detail = c.get(f"/api/posts/{fixture_slug}")
        comments = c.get(f"/api/posts/{fixture_slug}/comments")
        like = c.post(f"/api/posts/{fixture_slug}/like", json_body={"clientId": f"qa-gone-{ctx.runid}"})
        if detail.status_code != 404 or comments.status_code != 404 or like.status_code != 404:
            problems.append({"afterDelete": {"detail": detail.status_code, "comments": comments.status_code, "like": like.status_code}})
        if ctx.can_db:
            rows = {
                "posts": ctx.db_one("SELECT COUNT(*) FROM posts WHERE id = ?", (fixture_id,))[0],
                "comments": ctx.db_one("SELECT COUNT(*) FROM comments WHERE post_id = ?", (fixture_id,))[0],
                "post_likes": ctx.db_one("SELECT COUNT(*) FROM post_likes WHERE post_id = ?", (fixture_id,))[0],
            }
            if rows != {"posts": 0, "comments": 0, "post_likes": 0}:
                problems.append({"dbCascadeRows": rows})
        else:
            rec.note(gid, "I06 DB 级级联校验跳过", "--base-url 模式仅验证 API 层 404")
        health = c.get("/api/health").json() or {}
        counts = health.get("counts")
        expected_counts = {"posts": 12, "published": 12, "drafts": 0, "comments": 5, "gallery": 37, "subscribers": 2}
        if counts != expected_counts:
            problems.append({"healthCounts": counts, "expected": expected_counts})
        admin = c.get("/api/admin/posts", headers=ctx.auth()).json() or {}
        pub = c.get("/api/posts").json() or {}
        if admin.get("total") != 12 or pub.get("total") != 12:
            problems.append({"adminTotal": admin.get("total"), "publicTotal": pub.get("total")})
        ctx.metrics["fixtureCleanup"] = {"fixtureSlug": fixture_slug, "fixtureId": fixture_id, "commentsBeforeDelete": pre_comments}
        return C(not problems, expected={"fixtureDeleted": 204, "cascadeRows": 0, "healthCounts": expected_counts, "adminTotal": 12, "publicTotal": 12}, actual={"problems": problems, "commentsBeforeDelete": pre_comments})

    rec.check(gid, "I06", "删除 fixture：评论/点赞级联清除，种子计数恢复（仅剩 F 组订阅 2 条）", i06)


# ---------------------------------------------------------------------------
# J: 持久化与重启（仅自起实例模式）
# ---------------------------------------------------------------------------


def section_j(ctx, rec, mgr):
    gid = "J"
    if ctx.mode != "self" or mgr is None:
        rec.note(gid, "持久化/重启测试已跳过", "--base-url 模式不控制被测进程与数据库，J 组仅在默认自起实例模式执行")
        return

    holder = {}

    def j01():
        slug = f"qa-persist-{ctx.runid}"
        payload = valid_create_payload(
            ctx.runid,
            title=f"QA Persistence Dispatch {ctx.runid}",
            slug=slug,
            status="published",
            body="## Persistence\n\nThis article must survive a graceful SIGTERM restart of the API server.\n\n- durable\n- restart-safe\n\n> Keep me.\n",
        )
        r = ctx.client.post("/api/posts", json_body=payload, headers=ctx.auth())
        d, err = jbody(r)
        post = d.get("post") if isinstance(d, dict) else None
        if r.status_code != 201 or err or not isinstance(post, dict):
            return C(False, expected="201 {post}", actual=http_summary(r))
        ctx.adopt(post)
        holder["slug"] = slug
        holder["id"] = post["id"]
        holder["title"] = post["title"]
        r2 = ctx.client.post(f"/api/posts/{slug}/comments", json_body={"author": "Persistence Tester", "body": "This comment must survive restart as well."})
        d2, err2 = jbody(r2)
        comment = d2.get("comment") if isinstance(d2, dict) else None
        if r2.status_code != 201 or err2 or not isinstance(comment, dict):
            return C(False, expected="201 {comment}", actual=http_summary(r2))
        holder["commentId"] = comment.get("id")
        return C(True, expected={"postHttp": 201, "commentHttp": 201}, actual={"postHttp": r.status_code, "postId": post["id"], "slug": slug, "commentHttp": r2.status_code, "commentId": comment.get("id")})

    rec.check(gid, "J01", "创建 published 持久化测试文章 + 一条评论", j01)

    def j02():
        stop_info = mgr.stop(signal.SIGTERM, timeout=8.0)
        log = mgr.read_log()
        port_free = not port_open(ctx.port)
        ok = (
            stop_info.get("returncode") == 0
            and stop_info.get("killed") is False
            and "SIGTERM received" in log
            and "shutting down" in log.lower()
            and port_free
        )
        holder["stop1"] = stop_info
        return C(ok, expected={"exitCode": 0, "killed": False, "log": "含 SIGTERM received 与 shutting down", "port8899Free": True}, actual={"stop": stop_info, "portFree": port_free, "logTail": log[-400:]})

    rec.check(gid, "J02", "SIGTERM 优雅停止：退出码 0、日志确认、端口 8899 释放", j02)

    def j03():
        mgr.start()
        ctx.client.reset()
        slug = holder.get("slug")
        problems = []
        h = ctx.client.get("/api/health")
        hd, herr = jbody(h)
        expected_counts = {"posts": 13, "published": 13, "drafts": 0, "comments": 6, "gallery": 37, "subscribers": 2}
        if h.status_code != 200 or herr or (hd or {}).get("counts") != expected_counts:
            problems.append({"health": (hd or {}).get("counts") if isinstance(hd, dict) else short_body(h), "expected": expected_counts})
        det = ctx.client.get(f"/api/posts/{slug}")
        dd, derr = jbody(det)
        if det.status_code != 200 or derr or not isinstance(dd, dict) or dd.get("title") != holder.get("title") or dd.get("status") != "published" or not isinstance(dd.get("body"), str) or "survive" not in dd.get("body", ""):
            problems.append({"detail": {"http": det.status_code, "title": dd.get("title") if isinstance(dd, dict) else None, "status": dd.get("status") if isinstance(dd, dict) else None}})
        cm = ctx.client.get(f"/api/posts/{slug}/comments")
        cd, cerr = jbody(cm)
        items = (cd or {}).get("items", []) if isinstance(cd, dict) else []
        if cm.status_code != 200 or cerr or (cd or {}).get("total") != 1 or not items or items[0].get("body") != "This comment must survive restart as well.":
            problems.append({"comments": {"http": cm.status_code, "body": cd if cd is not None else short_body(cm)}})
        lst = ctx.client.get("/api/posts", params={"limit": 50})
        ld, _ = jbody(lst)
        if not isinstance(ld, dict) or ld.get("total") != 13 or slug not in [it.get("slug") for it in ld.get("items", [])]:
            problems.append({"publicListTotal": (ld or {}).get("total") if isinstance(ld, dict) else None})
        return C(not problems, expected={"healthCounts": expected_counts, "detail": "200 字段保留", "comments": "total=1 评论保留", "publicList": "total=13 含该 slug"}, actual={"problems": problems})

    rec.check(gid, "J03", "同 DB_PATH 重启后：文章/评论仍在，计数与 gallery 同步正确", j03)

    def j04():
        slug = holder.get("slug")
        pid = holder.get("id")
        r = ctx.delete_post(pid)
        problems = []
        if r.status_code != 204:
            problems.append({"deleteHttp": r.status_code})
        detail = ctx.client.get(f"/api/posts/{slug}")
        comments = ctx.client.get(f"/api/posts/{slug}/comments")
        if detail.status_code != 404 or comments.status_code != 404:
            problems.append({"afterDelete": {"detail": detail.status_code, "comments": comments.status_code}})
        rows = {
            "posts": ctx.db_one("SELECT COUNT(*) FROM posts WHERE id = ?", (pid,))[0],
            "comments": ctx.db_one("SELECT COUNT(*) FROM comments WHERE post_id = ?", (pid,))[0],
            "post_likes": ctx.db_one("SELECT COUNT(*) FROM post_likes WHERE post_id = ?", (pid,))[0],
        }
        if rows != {"posts": 0, "comments": 0, "post_likes": 0}:
            problems.append({"dbRows": rows})
        h = ctx.client.get("/api/health")
        hd, _ = jbody(h)
        expected_counts = {"posts": 12, "published": 12, "drafts": 0, "comments": 5, "gallery": 37, "subscribers": 2}
        if (hd or {}).get("counts") != expected_counts:
            problems.append({"healthCounts": (hd or {}).get("counts") if isinstance(hd, dict) else None})
        return C(not problems, expected={"delete": 204, "after": "detail/comments 404，DB 三表级联为 0，计数回到 12/12/0/5/37/2"}, actual={"problems": problems, "dbRows": rows})

    rec.check(gid, "J04", "DELETE 持久化测试文章并级联清除评论/点赞", j04)

    def j05():
        stop2 = mgr.stop(signal.SIGTERM, timeout=8.0)
        holder["stop2"] = stop2
        problems = []
        if stop2.get("returncode") != 0:
            problems.append({"stop2": stop2})
        # 连续运行两次 seed（幂等重置）
        counts_runs = []
        for i in range(2):
            proc = mgr.seed()
            if proc.returncode != 0:
                problems.append({"seedRun": i + 1, "returncode": proc.returncode, "stderr": proc.stderr[-300:]})
                continue
            counts = {
                "posts": ctx.db_one("SELECT COUNT(*) FROM posts")[0],
                "published": ctx.db_one("SELECT COUNT(*) FROM posts WHERE status = 'published'")[0],
                "drafts": ctx.db_one("SELECT COUNT(*) FROM posts WHERE status != 'published'")[0],
                "comments": ctx.db_one("SELECT COUNT(*) FROM comments")[0],
                "gallery": ctx.db_one("SELECT COUNT(*) FROM gallery")[0],
                "subscribers": ctx.db_one("SELECT COUNT(*) FROM subscribers")[0],
                "post_likes": ctx.db_one("SELECT COUNT(*) FROM post_likes")[0],
            }
            counts_runs.append({"run": i + 1, "returncode": proc.returncode, "counts": counts, "stdout": proc.stdout.strip()[-300:]})
        gallery_manifest_count = len(load_manifest())
        expected = {"posts": 12, "published": 12, "drafts": 0, "comments": 5, "gallery": gallery_manifest_count, "subscribers": 0, "post_likes": 0}
        for run in counts_runs:
            if run["counts"] != expected:
                problems.append({"run": run["run"], "counts": run["counts"], "expected": expected})
        seed_slugs_db = [row[0] for row in _db_all(ctx.db_path, "SELECT slug FROM posts ORDER BY id")]
        if set(seed_slugs_db) != set(SEED_SLUGS) or any(s.startswith("qa-") for s in seed_slugs_db):
            problems.append({"slugsAfterSeed": seed_slugs_db})
        ctx.metrics["reseed"] = {"expected": expected, "runs": counts_runs}
        return C(not problems, expected={"seedRuns": 2, "expectedCounts": expected, "noTestResidue": True}, actual={"problems": problems, "runs": counts_runs})

    rec.check(gid, "J05", "再次运行 seed（连续两次）幂等重置：12 posts / 5 comments / 0 drafts / 37 gallery / 0 subscribers / 0 likes", j05)

    def j06():
        problems = []
        if mgr.proc is not None:
            problems.append("mgr.proc 未清空")
        if port_open(ctx.port):
            problems.append("端口 8899 仍被占用")
        # 清理临时目录（脚本 finally 也会兜底）
        shutil.rmtree(TMP_DIR, ignore_errors=True)
        if TMP_DIR.exists():
            problems.append({"tmpDirStillExists": str(TMP_DIR)})
        if ctx.created_ids:
            problems.append({"uncleanedIds": sorted(ctx.created_ids)})
        return C(not problems, expected={"noResidualProcess": True, "port8899Free": True, "tmpDirRemoved": str(TMP_DIR), "noTrackedTestPosts": True}, actual={"problems": problems})

    rec.check(gid, "J06", "测试后 8899 端口无残留进程、/tmp/nectar-qa-api 临时库已清理", j06)


def _db_all(db_path, sql, params=()):
    con = sqlite3.connect(str(db_path), timeout=5)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def parse_args(argv):
    p = argparse.ArgumentParser(description="NECTAR API 稳定性测试蜂（只测不改产品代码）")
    p.add_argument("--base-url", default=None, help="已启动的干净种子实例地址；指定后不自起服务，跳过 S/J（仅执行 B–I）")
    p.add_argument("--prod-url", default=DEFAULT_PROD_URL, help=f"生产只读检查目标（默认 {DEFAULT_PROD_URL}）")
    p.add_argument("--no-prod", action="store_true", help="跳过生产只读检查（A 组）")
    p.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"自起实例端口（默认 {DEFAULT_PORT}）")
    p.add_argument("--timeout", type=float, default=15.0, help="HTTP 超时秒数（默认 15）")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv if argv is not None else sys.argv[1:])
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    rec = Recorder()
    ctx = None
    mgr = None
    fatal = None
    started_at = now_iso()
    t0 = time.perf_counter()
    default_db_stat_before = _stat_default_db()

    try:
        if args.base_url:
            mode = "base-url"
            base_url = args.base_url.rstrip("/")
            if port_open(args.port) and urlparse(base_url).port == args.port:
                rec.note("S", "自起实例跳过", f"--base-url={base_url} 生效，使用外部实例")
            ctx = Ctx(mode=mode, base_url=base_url, prod_url=None if args.no_prod else args.prod_url, port=args.port, db_path=TMP_DB_PATH, timeout=args.timeout)
            ok, err_info = wait_health(base_url, timeout=5.0)
            if not ok:
                raise RuntimeError(f"--base-url 实例不可用: {base_url} ({err_info})")
        else:
            mode = "self"
            # 清理临时目录 + 独立端口
            shutil.rmtree(TMP_DIR, ignore_errors=True)
            TMP_DIR.mkdir(parents=True, exist_ok=True)
            mgr = ServerManager(args.port, TMP_DB_PATH, SERVER_LOG_PATH)
            mgr.reset_log()
            if port_open(args.port):
                raise RuntimeError(f"端口 {args.port} 已被占用；请先释放或使用 --port 指定其他端口")
            seed_proc = mgr.seed()
            if seed_proc.returncode != 0:
                raise RuntimeError(f"seed 失败 rc={seed_proc.returncode}: {seed_proc.stdout} {seed_proc.stderr}")

            def s01():
                problems = []
                if not TMP_DB_PATH.exists():
                    problems.append(f"{TMP_DB_PATH} 不存在")
                else:
                    counts = {
                        "posts": db_query_one(TMP_DB_PATH, "SELECT COUNT(*) FROM posts")[0],
                        "published": db_query_one(TMP_DB_PATH, "SELECT COUNT(*) FROM posts WHERE status = 'published'")[0],
                        "comments": db_query_one(TMP_DB_PATH, "SELECT COUNT(*) FROM comments")[0],
                        "gallery": db_query_one(TMP_DB_PATH, "SELECT COUNT(*) FROM gallery")[0],
                        "subscribers": db_query_one(TMP_DB_PATH, "SELECT COUNT(*) FROM subscribers")[0],
                    }
                    if counts != {"posts": 12, "published": 12, "comments": 5, "gallery": 37, "subscribers": 0}:
                        problems.append({"counts": counts})
                if str(TMP_DB_PATH) not in seed_proc.stdout:
                    problems.append({"stdout": seed_proc.stdout.strip()})
                return C(not problems, expected={"dbPath": str(TMP_DB_PATH), "counts": {"posts": 12, "published": 12, "comments": 5, "gallery": 37, "subscribers": 0}, "seedOutputMentionsDb": True}, actual={"problems": problems, "seedStdout": seed_proc.stdout.strip()})

            rec.check("S", "S01", "seed 脚本尊重 DB_PATH，临时库重置为干净种子（12 posts/5 comments/37 gallery/0 subscribers）", s01)
            mgr.start()
            base_url = mgr.base_url()
            ctx = Ctx(mode=mode, base_url=base_url, prod_url=None if args.no_prod else args.prod_url, port=args.port, db_path=TMP_DB_PATH, timeout=args.timeout)

        print(f"\n=== NECTAR API Stability | mode={mode} | base={ctx.base} | prod={ctx.prod} ===\n")

        section_a(ctx, rec)
        section_b(ctx, rec)
        section_c(ctx, rec)
        ensure_fixtures(ctx, rec)
        section_d(ctx, rec)
        section_e(ctx, rec)
        section_f(ctx, rec)
        section_g(ctx, rec)
        section_h(ctx, rec)
        section_i(ctx, rec, mgr)
        section_j(ctx, rec, mgr)

    except Exception as exc:  # noqa: BLE001
        fatal = f"{type(exc).__name__}: {exc}"
        print(f"\n[FATAL] {fatal}")
    finally:
        # 兜底清理：残留测试帖（仅当我们仍有可用服务与 token）
        if ctx is not None and ctx.token and ctx.created_ids:
            alive = False
            try:
                alive = requests.get(ctx.base + "/api/health", timeout=1.5).status_code == 200
            except Exception:  # noqa: BLE001
                alive = False
            if alive:
                for pid in sorted(ctx.created_ids):
                    try:
                        ctx.delete_post(pid)
                    except Exception:  # noqa: BLE001
                        pass
        if mgr is not None:
            try:
                if mgr.proc is not None:
                    mgr.stop(signal.SIGTERM, timeout=5.0)
            except Exception:  # noqa: BLE001
                pass
            if mode == "self":
                shutil.rmtree(TMP_DIR, ignore_errors=True)

    if fatal:
        rec.check("Z", "Z01", "测试执行完成（无致命中断）", lambda: C(False, expected="全部测试组执行完成", actual=fatal))

    duration = round(time.perf_counter() - t0, 2)
    summary = rec.summary()
    default_db_stat_after = _stat_default_db()
    results = {
        "generatedAt": now_iso(),
        "startedAt": started_at,
        "project": "NECTAR",
        "script": "qa/api_stability.py",
        "mode": mode if ctx is not None else ("base-url" if args.base_url else "self"),
        "environment": {
            "python": sys.version.split()[0],
            "requests": requests.__version__,
            "node": _node_version(),
            "baseUrl": ctx.base if ctx else None,
            "prodUrl": ctx.prod if ctx else None,
            "port": args.port,
            "dbPath": str(TMP_DB_PATH) if (ctx and ctx.mode == "self") else None,
            "subject": "API 稳定性测试（只测不改产品代码）",
            "durationSeconds": duration,
            "prodChecks": "skipped (--no-prod)" if args.no_prod else (ctx.prod if ctx else None),
        },
        "summary": summary,
        "checks": rec.checks,
        "notes": rec.notes,
        "metrics": ctx.metrics if ctx else {},
        "server": {
            "logFile": str(SERVER_LOG_PATH.relative_to(ROOT)) if mgr else None,
            "seedRuns": mgr.seed_runs if mgr else [],
            "starts": mgr.starts if mgr else [],
            "stops": mgr.stops if mgr else [],
            "logTail": trunc(mgr.read_log()[-1500:], 1600) if mgr else None,
        },
        "sideEffects": {
            "defaultDbStatBefore": default_db_stat_before,
            "defaultDbStatAfter": default_db_stat_after,
            "defaultDbTouchedByHarness": default_db_stat_before != default_db_stat_after,
            "note": "脚本所有写入均指向临时库 /tmp/nectar-qa-api/qa.db；默认库仅记录 stat 供核对（可能因其他蜂群代理而变动）。",
        },
    }
    RESULTS_PATH.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n================ SUMMARY ================")
    for gid, st in summary["groups"].items():
        print(f"  {gid} {st['title']}: {st['passed']}/{st['total']} PASS" + (f" ({st['failed']} FAIL)" if st["failed"] else ""))
    print(f"  TOTAL: {summary['passed']}/{summary['total']} PASS, {summary['failed']} FAIL | {duration}s")
    print(f"  results: {RESULTS_PATH}")
    if ctx and ctx.metrics:
        seq = ctx.metrics.get("sequential300MixedReads")
        if seq:
            print(f"  sequential-300 latency ms: min={seq.get('minMs')} median={seq.get('medianMs')} p95={seq.get('p95Ms')} max={seq.get('maxMs')} failures={seq.get('failures')}")
        conc = ctx.metrics.get("concurrent60MixedReads")
        if conc:
            print(f"  concurrent-60: non200={conc.get('non200')} nonJson={conc.get('nonJson')} 5xx={conc.get('fiveXx')} wallMs={conc.get('wallMs')}")

    return 0 if summary["failed"] == 0 and fatal is None else 1


def _stat_default_db():
    try:
        st = DB_PATH_DEFAULT.stat()
        return {"path": str(DB_PATH_DEFAULT), "size": st.st_size, "mtime": int(st.st_mtime)}
    except Exception:  # noqa: BLE001
        return None


def _node_version():
    try:
        out = subprocess.run([NODE_BIN, "--version"], capture_output=True, text=True, timeout=5)
        return out.stdout.strip()
    except Exception:  # noqa: BLE001
        return None


if __name__ == "__main__":
    sys.exit(main())
