#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""NECTAR — 浏览器端到端稳定性 / 响应式 / 韧性 / 可访问性 / 视觉巡检测试。

设计要点：
- 写操作只针对脚本自行灌库并启动的隔离实例（PORT=8898, DB_PATH=/tmp/nectar-qa-e2e/e2e.db）。
- 生产实例 http://localhost:8787 只做只读冒烟（首页 / 文章 / 图库 / 期刊 / 健康检查各一次）。
- 脚本自起自停、可重复运行；若 8898 已被占用立即报错退出，不杀未知进程。
- 默认运行全部模块；开发调试可用 --groups H,J 只跑部分模块（默认仍跑全部）。
"""

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright  # noqa: E402
from PIL import Image  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "qa" / "evidence"
E2E_DIR = EVIDENCE / "e2e"
SHOTS_DIR = E2E_DIR / "screenshots"
LOGS_DIR = E2E_DIR / "logs"
RESULT_JSON = EVIDENCE / "e2e-results.json"

TMP_DIR = Path("/tmp/nectar-qa-e2e")
DB_PATH = TMP_DIR / "e2e.db"

PORT = 8898
BASE = f"http://127.0.0.1:{PORT}"
PROD = "http://localhost:8787"
NODE = "node"

EXPECTED_GAMES = ["pgr", "wuwa", "genshin", "hsr", "zzz"]
GAME_SHORT = {
    "pgr": "PGR",
    "wuwa": "WuWa",
    "genshin": "Genshin",
    "hsr": "HSR",
    "zzz": "ZZZ",
}
SEED_SLUGS = [
    "the-long-winter-of-babylonia",
    "beyond-the-tides-wuthering-waves",
    "penacony-after-dark",
    "the-quiet-radicalism-of-teyvat",
    "new-eridu-style-guide",
    "gray-raven-crew-field-guide",
    "combat-as-choreography",
    "seven-tracks-for-the-astral-express",
    "teyvats-table",
    "ridu-after-hours",
    "crimson-weave-and-other-reasons",
    "the-shorekeepers-garden",
]

# 各响应式视口与核心页面
VIEWPORTS = [
    (360, 800),
    (390, 844),
    (768, 1024),
    (1024, 768),
    (1280, 800),
    (1440, 900),
    (1920, 1080),
]
RESPONSIVE_PAGES = [
    ("/", ".hero-card"),
    ("/journal", ".journal-grid .post-card"),
    ("/journal/the-long-winter-of-babylonia", ".article-title"),
    ("/gallery", ".wall-card"),
    ("/studio", ".studio-page--gate"),
    ("/this-does-not-exist", ".notfound"),
]


# --------------------------------------------------------------------------
# 基础工具
# --------------------------------------------------------------------------

def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def http_raw(url, method="GET", body=None, headers=None, timeout=12):
    """返回 (status, headers_dict, text)。HTTP 错误也返回响应体。"""
    data = None
    hdrs = {"Accept": "*/*"}
    if headers:
        hdrs.update(headers)
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, dict(resp.headers), raw.decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        return exc.code, dict(exc.headers), raw.decode("utf-8", errors="replace")


def http_json(url, method="GET", body=None, headers=None, timeout=12):
    status, _hdrs, text = http_raw(url, method=method, body=body, headers=headers, timeout=timeout)
    try:
        parsed = json.loads(text) if text else None
    except Exception:
        parsed = text
    return status, parsed


def itv(base, path, method="GET", body=None, token=None):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return http_json(base + path, method=method, body=body, headers=headers)


def port_in_use(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        if sock.connect_ex(("127.0.0.1", port)) == 0:
            return True
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            # 与 Node 一致允许复用 TIME_WAIT 地址，避免上一轮刚退出时误报占用
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))
    except OSError:
        return True
    return False


def norm_ws(text):
    return " ".join((text or "").split())


def R(cond, actual="", details=None):
    """构造 check 返回值。"""
    return (bool(cond), actual, details)


def wait_until(pred, timeout=8.0, interval=0.1, desc="condition"):
    deadline = time.time() + timeout
    last_exc = None
    while time.time() < deadline:
        try:
            val = pred()
            if val:
                return val
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
        time.sleep(interval)
    raise TimeoutError(f"等待超时（{timeout}s）：{desc}" + (f"；最后异常：{last_exc}" if last_exc else ""))


def wait_js(page, expr, arg=None, timeout=10000, desc=None):
    try:
        page.wait_for_function(expr, arg=arg, timeout=timeout)
    except Exception as exc:
        raise TimeoutError(f"wait_js 超时：{desc or expr[:140]}") from exc


def font_ratio(hex_fg, hex_bg):
    def lum(h):
        h = h.lstrip("#")
        r, g, b = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]

        def f(c):
            return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)

    l1, l2 = sorted([lum(hex_fg), lum(hex_bg)], reverse=True)
    return round((l1 + 0.05) / (l2 + 0.05), 2)


# --------------------------------------------------------------------------
# 诊断采集（console / pageerror / 失败请求 / >=400 响应 / 外链）
# --------------------------------------------------------------------------

class Diagnostics:
    def __init__(self, base, tag=""):
        self.base = base
        self.tag = tag
        self.origin = urllib.parse.urlparse(base).netloc
        self.console_errors = []
        self.console_warnings = []
        self.key_warnings = []
        self.expected_console = []
        self.page_errors = []
        self.failed = []
        self.expected_failed = []
        self.aborted = []
        self.bad = []
        self.expected_bad = []
        self.external = []
        self.all_requests = []
        self.all_responses = []
        self._allow_urls = []  # (prefix, set(statuses) or None)
        self.attached_pages = []

    def allow_url(self, prefix, statuses=None):
        self._allow_urls.append((prefix, set(statuses) if statuses else None))

    def _allowed(self, text, status=None):
        if not text:
            return False
        for prefix, statuses in self._allow_urls:
            if prefix in text:
                if statuses is None:
                    return True
                if status is not None and status in statuses:
                    return True
        return False

    def _allowed_any(self, url):
        """用于 console 网络错误：浏览器 console 记录不含结构化状态码，按 URL 前缀豁免。"""
        if not url:
            return False
        for prefix, _statuses in self._allow_urls:
            if prefix in url:
                return True
        return False

    def attach(self, page, label=""):
        self.attached_pages.append((page, label))
        page.on("console", self._on_console)
        page.on("pageerror", self._on_pageerror)
        page.on("request", self._on_request)
        page.on("response", self._on_response)
        page.on("requestfailed", self._on_requestfailed)

    def _on_console(self, msg):
        if msg.type == "error":
            try:
                loc = msg.location or {}
            except Exception:  # noqa: BLE001
                loc = {}
            url = loc.get("url", "")
            text = msg.text or ""
            rec = {"text": text[:400], "url": url}
            if self._allowed_any(url) or self._allowed(text):
                self.expected_console.append(rec)
                return
            self.console_errors.append(rec)
        elif msg.type == "warning":
            text = (msg.text or "").strip()
            low = text.lower()
            if "key" in low and ("unique" in low or "react" in low or "each child" in low or "list" in low):
                self.key_warnings.append({"text": text[:400]})
            else:
                self.console_warnings.append({"text": text[:300]})

    def _on_pageerror(self, err):
        self.page_errors.append({"error": str(err)[:600]})

    def _on_request(self, request):
        url = request.url
        self.all_requests.append(url)
        if url.startswith("http://") or url.startswith("https://"):
            netloc = urllib.parse.urlparse(url).netloc
            if netloc != self.origin:
                self.external.append({"url": url, "type": request.resource_type})

    def _on_response(self, response):
        try:
            status = response.status
            url = response.url
        except Exception:  # noqa: BLE001
            return
        self.all_responses.append((status, url))
        if status < 400:
            return
        if url.startswith("http://") or url.startswith("https://"):
            netloc = urllib.parse.urlparse(url).netloc
            if netloc != self.origin:
                return
        rec = {"status": status, "url": url.replace(self.base, "")}
        if self._allowed(url, status):
            self.expected_bad.append(rec)
        else:
            self.bad.append(rec)

    def _on_requestfailed(self, request):
        failure = ""
        try:
            failure = request.failure or ""
        except Exception:  # noqa: BLE001
            pass
        url = request.url
        rec = {"url": url.replace(self.base, ""), "failure": failure, "type": request.resource_type}
        if "ERR_ABORTED" in failure:
            self.aborted.append(rec)
        elif self._allowed(url):
            self.expected_failed.append(rec)
        else:
            self.failed.append(rec)

    def unexpected(self):
        return {
            "consoleErrors": self.console_errors,
            "keyWarnings": self.key_warnings,
            "pageErrors": self.page_errors,
            "failedRequests": self.failed,
            "badResponses": self.bad,
            "externalRequests": self.external,
        }

    def counts(self):
        u = self.unexpected()
        return {k: len(v) for k, v in u.items()}

    def raw_ledger(self):
        return {
            "consoleErrors": self.console_errors[:10],
            "keyWarnings": self.key_warnings[:10],
            "pageErrors": self.page_errors[:10],
            "failedRequests": self.failed[:10],
            "badResponses": self.bad[:10],
            "externalRequests": self.external[:10],
            "expected": {
                "consoleErrors": len(self.expected_console),
                "failedRequests": len(self.expected_failed),
                "badResponses": len(self.expected_bad),
                "aborted": len(self.aborted),
            },
        }


# --------------------------------------------------------------------------
# 浏览器会话封装 & 通用页面 JS
# --------------------------------------------------------------------------

class Session:
    def __init__(self, runner, ctx, page, diag, label, base):
        self.runner = runner
        self.ctx = ctx
        self.page = page
        self.diag = diag
        self.label = label
        self.base = base

    def url(self, path):
        return self.base + path

    def goto(self, path="/", wait_until="domcontentloaded", timeout=25000):
        resp = self.page.goto(self.url(path), wait_until=wait_until, timeout=timeout)
        return resp

    def path(self):
        u = urllib.parse.urlparse(self.page.url)
        out = u.path
        if u.query:
            out += "?" + u.query
        if u.fragment:
            out += "#" + u.fragment
        return out

    def query(self):
        u = urllib.parse.urlparse(self.page.url)
        return {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}

    def new_page(self):
        page = self.ctx.new_page()
        page.set_default_timeout(10000)
        self.diag.attach(page, self.label + "-extra")
        return page


JS_IMAGE_STATE = """
() => {
  const imgs = Array.from(document.images);
  const vis = (el) => {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.display !== 'none' && cs.visibility !== 'hidden';
  };
  const visible = imgs.filter(vis);
  return {
    total: imgs.length,
    loaded: imgs.filter(i => i.complete && i.naturalWidth > 0).length,
    broken: imgs.filter(i => i.complete && i.naturalWidth === 0).map(i => i.getAttribute('src')),
    incomplete: imgs.filter(i => !i.complete).map(i => i.getAttribute('src')),
    visible: visible.length,
    visibleBroken: visible.filter(i => i.complete && i.naturalWidth === 0).map(i => i.getAttribute('src')),
    fallbacks: Array.from(document.querySelectorAll('.smart-img--fallback')).map(e => (e.className || '').toString()),
    fallbackCount: document.querySelectorAll('.smart-img--fallback').length,
    eager: imgs.filter(i => i.loading === 'eager').map(i => i.getAttribute('src')),
    lazyCount: imgs.filter(i => i.loading === 'lazy').length,
  };
}
"""

JS_OVERFLOW = """
() => {
  const doc = document.documentElement;
  const vw = doc.clientWidth;
  const issues = [];
  const describe = (el) => {
    let cls = '';
    if (typeof el.className === 'string') cls = el.className.trim().split(/\\s+/).slice(0, 4).join('.');
    const id = el.id ? '#' + el.id : '';
    return el.tagName.toLowerCase() + id + (cls ? '.' + cls : '');
  };
  const clipAncestor = (el) => {
    let p = el.parentElement;
    while (p && p !== document.body && p !== document.documentElement) {
      const cs = getComputedStyle(p);
      const ox = cs.overflowX;
      if (ox === 'hidden' || ox === 'clip' || ox === 'auto' || ox === 'scroll') return p;
      p = p.parentElement;
    }
    return null;
  };
  const seen = new Set();
  const all = document.querySelectorAll('body *');
  for (const el of all) {
    if (el.closest('.skip-link')) continue;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    if (parseFloat(cs.opacity) === 0) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) continue;
    if (r.right > vw + 1 || r.left < -1) {
      const clip = clipAncestor(el);
      if (clip) continue;
      const desc = describe(el);
      const key = desc + '|' + Math.round(r.left) + '|' + Math.round(r.right);
      if (seen.has(key)) continue;
      seen.add(key);
      issues.push({
        el: desc,
        left: Math.round(r.left),
        right: Math.round(r.right),
        width: Math.round(r.width),
        text: (el.textContent || '').trim().slice(0, 40),
      });
      if (issues.length >= 20) break;
    }
  }
  const body = document.body;
  return {
    vw,
    innerWidth: window.innerWidth,
    docScrollWidth: doc.scrollWidth,
    docClientWidth: doc.clientWidth,
    bodyScrollWidth: body.scrollWidth,
    bodyClientWidth: body.clientWidth,
    docOverflow: doc.scrollWidth > doc.clientWidth + 1 || body.scrollWidth > vw + 1,
    issues,
  };
}
"""

JS_A11Y = """
() => {
  const vis = (el) => {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    return cs.display !== 'none' && cs.visibility !== 'hidden' && r.width > 0 && r.height > 0;
  };
  const nameOf = (el) => {
    const al = (el.getAttribute('aria-label') || '').trim();
    if (al) return al;
    const lb = el.getAttribute('aria-labelledby');
    if (lb) {
      const t = lb.split(/\\s+/).map(id => (document.getElementById(id)?.textContent || '').trim()).join(' ').trim();
      if (t) return t;
    }
    const ti = (el.getAttribute('title') || '').trim();
    if (ti) return ti;
    const txt = (el.innerText || el.textContent || '').trim();
    if (txt) return txt;
    const img = el.querySelector('img[alt]');
    if (img && (img.getAttribute('alt') || '').trim()) return img.getAttribute('alt').trim();
    return '';
  };
  const h1s = Array.from(document.querySelectorAll('h1')).filter(vis);
  const mains = Array.from(document.querySelectorAll('main')).filter(vis);
  const unnamed = [];
  document.querySelectorAll('button, a[href], [role="button"], [role="tab"], [role="option"], [role="switch"]').forEach(el => {
    if (!vis(el)) return;
    if (el.closest('[aria-hidden="true"]')) return;
    if (!nameOf(el)) {
      unnamed.push({ tag: el.tagName.toLowerCase(), cls: (el.className || '').toString().slice(0, 70), html: el.outerHTML.slice(0, 110) });
    }
  });
  const imgNoAlt = [];
  document.querySelectorAll('img').forEach(img => {
    if (!vis(img)) return;
    const alt = (img.getAttribute('alt') || '').trim();
    if (alt) return;
    if (img.closest('[aria-hidden="true"]')) return;
    const ctl = img.closest('button, a[href], [role="button"], [role="option"]');
    if (ctl && nameOf(ctl)) return;
    imgNoAlt.push({ src: img.getAttribute('src'), cls: (img.className || '').toString().slice(0, 60) });
  });
  const dialogs = Array.from(document.querySelectorAll('[role="dialog"], [role="alertdialog"], dialog')).filter(vis).map(d => ({
    role: d.getAttribute('role') || 'dialog',
    ariaModal: d.getAttribute('aria-modal'),
    label: d.getAttribute('aria-label') || d.getAttribute('aria-labelledby'),
  }));
  return {
    h1Count: h1s.length,
    h1Texts: h1s.map(h => (h.textContent || '').trim().slice(0, 90)),
    mainCount: mains.length,
    lang: docLang(),
    title: document.title,
    unnamed,
    imgNoAlt,
    dialogs,
    visibleImgCount: Array.from(document.images).filter(vis).length,
  };
  function docLang() { return document.documentElement.lang || ''; }
}
"""

JS_LCP_INIT = """
(() => {
  window.__lcp = null;
  try {
    new PerformanceObserver((list) => {
      const entries = list.getEntries();
      const last = entries[entries.length - 1];
      if (last) {
        window.__lcp = {
          startTime: Math.round(last.startTime * 10) / 10,
          size: last.size || 0,
          element: last.element ? (last.element.tagName.toLowerCase() + (last.element.className && typeof last.element.className === 'string' ? '.' + last.element.className.split(/\\s+/)[0] : '')) : null,
          url: last.url || null,
        };
      }
    }).observe({ type: 'largest-contentful-paint', buffered: true });
  } catch (e) { window.__lcp = { error: String(e) }; }
})();
"""


def image_state(page):
    return page.evaluate(JS_IMAGE_STATE)


def measure_overflow(page):
    return page.evaluate(JS_OVERFLOW)


def a11y_snapshot(page):
    return page.evaluate(JS_A11Y)


def scroll_through(page, pause_ms=110, max_steps=90):
    page.evaluate("() => window.scrollTo(0, 0)")
    page.wait_for_timeout(70)
    y = 0
    for _ in range(max_steps):
        info = page.evaluate(
            "() => ({h: document.documentElement.scrollHeight, vh: window.innerHeight})"
        )
        step = max(220, int(info["vh"] * 0.8))
        y = min(y + step, info["h"])
        page.evaluate("(y) => window.scrollTo(0, y)", y)
        page.wait_for_timeout(pause_ms)
        if y >= info["h"]:
            break
    page.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")
    page.wait_for_timeout(220)


def wait_images_complete(page, timeout_ms=12000):
    page.evaluate(
        """async (timeoutMs) => {
            const imgs = Array.from(document.images);
            const deadline = Date.now() + timeoutMs;
            const waitOne = (img) => new Promise((resolve) => {
                if (img.complete) return resolve();
                let done = false;
                const finish = () => {
                    if (done) return;
                    done = true;
                    img.removeEventListener('load', finish);
                    img.removeEventListener('error', finish);
                    resolve();
                };
                img.addEventListener('load', finish);
                img.addEventListener('error', finish);
                setTimeout(finish, Math.max(80, deadline - Date.now()));
            });
            await Promise.all(imgs.map(waitOne));
        }""",
        timeout_ms,
    )
    try:
        page.wait_for_timeout(120)
        page.evaluate(
            """async () => {
                const imgs = Array.from(document.images).filter(i => i.complete && i.naturalWidth > 0);
                await Promise.all(imgs.map(i => (i.decode ? i.decode().catch(() => {}) : Promise.resolve())));
            }"""
        )
    except Exception:  # noqa: BLE001
        pass


def ensure_all_images(page):
    scroll_through(page)
    wait_images_complete(page)
    st = image_state(page)
    if st["incomplete"] or st["broken"]:
        # 再慢速滚一遍，确保懒加载图片进入视口
        scroll_through(page, pause_ms=180)
        wait_images_complete(page)
        st = image_state(page)
    return st


def scroll_to_top(page):
    page.evaluate("() => window.scrollTo(0, 0)")
    page.wait_for_timeout(180)


def wait_ready(page, page_key):
    """按页面类型等待核心内容加载完成。"""
    if page_key == "home":
        page.wait_for_selector(".hero-card", state="visible", timeout=15000)
        wait_js(
            page,
            "() => document.querySelectorAll('.buzz__list > li').length === 4 && document.querySelectorAll('.world-tile').length === 5 && document.querySelectorAll('.bento .post-card').length >= 7 && document.querySelectorAll('.wall-strip__item').length === 6",
            timeout=12000,
            desc="首页各区块就绪",
        )
    elif page_key == "journal":
        page.wait_for_selector(".journal-page", state="visible", timeout=15000)
        wait_js(
            page,
            "() => { const el = document.querySelector('.journal-toolbar__count'); if (!el) return false; const t = el.innerText; return !t.includes('Gathering') && (t.includes('Showing') || t.includes('load dispatches')); }",
            timeout=12000,
            desc="Journal 列表就绪",
        )
    elif page_key == "article":
        page.wait_for_selector(".article-title", state="visible", timeout=15000)
    elif page_key == "gallery":
        page.wait_for_selector(".wall-page", state="visible", timeout=15000)
        wait_js(
            page,
            "() => { const el = document.querySelector('.wall-toolbar__count'); return !!el && /\\d+\\s+works?/i.test((el.textContent || '').replace(/\\s+/g, ' ')); }",
            timeout=12000,
            desc="Gallery 计数就绪",
        )
    elif page_key == "studio_gate":
        page.wait_for_selector(".studio-page--gate .gate", state="visible", timeout=15000)
    elif page_key == "notfound":
        page.wait_for_selector(".notfound", state="visible", timeout=15000)


# --------------------------------------------------------------------------
# Runner
# --------------------------------------------------------------------------

class Runner:
    def __init__(self, only_groups=None):
        self.only_groups = set(only_groups) if only_groups else None
        self.started = time.time()
        self.browser = None
        self.browser_version = ""
        self.pw_version = ""
        self.proc = None
        self.server_log = None
        self.groups = []
        self.group_titles = {}
        self.group_stats = {}
        self.current_group = None
        self.counters = {}
        self.checks = []
        self.diag_ledger = []
        self.console_totals = {
            "sessions": 0,
            "consoleErrors": 0,
            "keyWarnings": 0,
            "pageErrors": 0,
            "failedRequests": 0,
            "badResponses": 0,
            "externalRequests": 0,
            "expectedConsoleErrors": 0,
            "expectedFailedRequests": 0,
            "expectedBadResponses": 0,
            "abortedRequests": 0,
        }
        self.overflow = {"tested": [], "violations": []}
        self.screenshots = []
        self.observations = []
        self.notes = [
            "生产 8787 仅只读冒烟；所有写流程（订阅、点赞、评论、Studio CRUD）只作用于脚本自建的隔离实例 127.0.0.1:8898 与 /tmp/nectar-qa-e2e 临时 DB，结束即清理。",
            "种子文章内联图与斜体图注之间有空行：DOM 为 <figure class=\"md-figure\"> + 紧随的 <p><em>图注</em></p>（CSS 赋予斜体/蜂蜜色左边线图注样式）；验收按 figure + 可见斜体图注，非 <figcaption> 语义元素（已记录为观察）。",
            "全文检索 q=Penacony 实际命中 2 篇（penacony-after-dark 与 seven-tracks-for-the-astral-express 正文提及），与 /api/posts?q=Penacony 一致；唯一命中另用 q=After Dark 验证。",
            "预期间接诊断已被显式豁免并单独计数：Studio 错误口令/损坏 token 的 401、空表单保存的 400、未发布 QA 文章的公共 404、韧性用例中故意 abort/404 的 API 与 pgr-cover.jpg、未知 slug 的 API 404。",
        ]
        self.performance = {"pages": {}, "thresholds": {"homeLoadMs": 3000, "singleResourceBytes": 1500000}}
        self.accessibility = {"pages": {}, "paletteContrast": {}, "tabStops": []}
        self.seed_health = None
        self.captured_final_health = None
        self.suffix = str(int(time.time()))[-7:]
        self.newsletter_email = f"qa.e2e.{self.suffix}@example.com"
        self.studio_title = f"QA Test Dispatch {self.suffix}"
        self.studio_slug = f"qa-test-dispatch-{self.suffix}"
        self.studio_body = (
            "## A field note from the test hive\n\n"
            "This dispatch exists to prove the editor saves, previews and publishes Markdown cleanly.\n\n"
            "### A smaller heading\n\n"
            "- First bullet with **bold** emphasis\n"
            "- Second bullet with a [link to the journal](/journal)\n\n"
            "> A quiet quote from the QA desk.\n\n"
            "Closing paragraph with **strong ink** and a [link to the gallery](/gallery).\n"
        )

    # ----------------------------- 分组与记录 -----------------------------

    def start_group(self, gid, title):
        self.current_group = gid
        self.group_titles[gid] = title
        if gid not in self.group_stats:
            self.groups.append(gid)
            self.group_stats[gid] = {"title": title, "total": 0, "passed": 0, "failed": 0}
            self.counters[gid] = 0
        print(f"\n=== [{gid}] {title} ===", flush=True)

    def end_group(self):
        gid = self.current_group
        if not gid:
            return
        st = self.group_stats[gid]
        print(
            f"--- [{gid}] 小计：{st['passed']}/{st['total']} 通过，{st['failed']} 失败 ---",
            flush=True,
        )

    def record(self, group, name, passed, expected="", actual=None, details=None):
        self.counters[group] = self.counters.get(group, 0) + 1
        cid = f"{group}{self.counters[group]:02d}"
        st = self.group_stats.setdefault(group, {"title": "", "total": 0, "passed": 0, "failed": 0})
        st["total"] += 1
        if passed:
            st["passed"] += 1
        else:
            st["failed"] += 1
        rec = {
            "id": cid,
            "group": group,
            "name": name,
            "status": "PASS" if passed else "FAIL",
            "expected": expected,
            "actual": actual,
        }
        if details is not None:
            rec["details"] = details
        self.checks.append(rec)
        flag = "PASS" if passed else "FAIL"
        if passed:
            print(f"[{flag}] {cid} {name}" + (f" | {actual}" if actual not in (None, "", True) else ""), flush=True)
        else:
            print(f"[{flag}] {cid} {name}\n        expected: {expected}\n        actual:   {actual}", flush=True)
        return rec

    def check(self, group, name, fn, expected=""):
        try:
            result = fn()
            if isinstance(result, tuple):
                passed = bool(result[0])
                actual = result[1] if len(result) > 1 else None
                details = result[2] if len(result) > 2 else None
            else:
                passed = bool(result)
                actual = result
                details = None
            return self.record(group, name, passed, expected, actual, details)
        except Exception as exc:  # noqa: BLE001
            tb = traceback.format_exc(limit=3)
            return self.record(
                group,
                name,
                False,
                expected,
                f"EXCEPTION {type(exc).__name__}: {exc}",
                {"traceback": tb[-900:]},
            )

    def diag_check(self, group, label, diag, extra_expected=""):
        u = diag.unexpected()
        counts = {k: len(v) for k, v in u.items()}
        total = sum(counts.values())
        raw = diag.raw_ledger()
        self.diag_ledger.append(
            {
                "session": label,
                "base": diag.base,
                "unexpectedCounts": counts,
                "raw": raw,
            }
        )
        self.console_totals["sessions"] += 1
        for k in ("consoleErrors", "keyWarnings", "pageErrors", "failedRequests", "badResponses", "externalRequests"):
            self.console_totals[k] += counts.get(k, 0)
        self.console_totals["expectedConsoleErrors"] += raw["expected"]["consoleErrors"]
        self.console_totals["expectedFailedRequests"] += raw["expected"]["failedRequests"]
        self.console_totals["expectedBadResponses"] += raw["expected"]["badResponses"]
        self.console_totals["abortedRequests"] += raw["expected"]["aborted"]
        actual = (
            {"counts": counts, "expected": raw["expected"]}
            if total
            else {"counts": counts, "expected": raw["expected"]}
        )
        return self.record(
            group,
            f"{label}：无 console error / React key 警告 / pageerror / 失败请求 / 同源 ≥400 / 外链请求",
            total == 0,
            "0 个意外诊断事件" + (f"（已豁免：{extra_expected}）" if extra_expected else ""),
            actual,
            details=(
                {
                    k: v[:5]
                    for k, v in u.items()
                    if v
                }
                if total
                else None
            ),
        )

    # ------------------------------ 浏览器会话 ------------------------------

    @contextmanager
    def session(self, label, viewport=(1440, 900), base=None, diag=None, extra_attach=None, **ctx_kwargs):
        base_url = base or BASE
        ctx_args = {"viewport": {"width": viewport[0], "height": viewport[1]}}
        ctx_args.update(ctx_kwargs)
        ctx = self.browser.new_context(**ctx_args)
        page = ctx.new_page()
        page.set_default_timeout(10000)
        d = diag or Diagnostics(base_url, tag=label)
        d.attach(page, label)
        if extra_attach:
            extra_attach(page)
        sess = Session(self, ctx, page, d, label, base_url)
        try:
            yield sess
        finally:
            try:
                ctx.close()
            except Exception:  # noqa: BLE001
                pass

    def shot(self, page, name, full_page=False, settle_ms=350):
        SHOTS_DIR.mkdir(parents=True, exist_ok=True)
        try:
            page.evaluate("() => (document.fonts && document.fonts.ready ? document.fonts.ready.then(() => true) : true)")
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(settle_ms)
        path = SHOTS_DIR / name
        try:
            page.screenshot(path=str(path), full_page=full_page, animations="disabled", timeout=20000)
        except Exception as exc:  # noqa: BLE001
            print(f"  [WARN] 截图失败 {name}: {exc}", flush=True)
            return None
        size = path.stat().st_size if path.exists() else 0
        if size > 8 * 1024 * 1024:
            jpg = path.with_suffix(".jpg")
            try:
                with Image.open(path) as im:
                    rgb = im.convert("RGB")
                    rgb.save(jpg, "JPEG", quality=80, optimize=True)
                path.unlink()
                path = jpg
                size = path.stat().st_size
            except Exception as exc:  # noqa: BLE001
                print(f"  [WARN] 截图压缩失败 {name}: {exc}", flush=True)
        rec = {"file": path.name, "bytes": size, "fullPage": full_page}
        self.screenshots.append(rec)
        print(f"  [SHOT] {path.name} ({size // 1024} KB)", flush=True)
        return path

    def record_overflow(self, player_label, viewport, url, res, record_check=None, group="V"):
        entry = {
            "viewport": f"{viewport[0]}x{viewport[1]}",
            "url": url,
            "session": player_label,
            "docOverflow": res.get("docOverflow"),
            "scrollWidth": res.get("docScrollWidth"),
            "clientWidth": res.get("docClientWidth"),
            "issues": res.get("issues", []),
        }
        self.overflow["tested"].append(entry)
        bad = bool(res.get("docOverflow")) or bool(res.get("issues"))
        if bad:
            self.overflow["violations"].append(entry)
        if record_check:
            self.record(
                group,
                f"{player_label} {url} @ {viewport[0]}x{viewport[1]} 无横向溢出",
                not bad,
                "scrollWidth <= clientWidth 且无越界元素",
                {
                    "scrollWidth": res.get("docScrollWidth"),
                    "clientWidth": res.get("docClientWidth"),
                    "issues": res.get("issues", [])[:6],
                },
            )
        return bad

    # ------------------------------ 隔离实例生命周期 ------------------------------

    def setup_isolated(self):
        SHOTS_DIR.mkdir(parents=True, exist_ok=True)
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        if port_in_use(PORT):
            print(f"ERROR: 端口 {PORT} 已被占用，无法启动隔离实例；脚本不会终止未知进程。", flush=True)
            sys.exit(2)
        # 清理旧临时目录
        for p in SHOTS_DIR.glob("*"):
            if p.is_file():
                try:
                    p.unlink()
                except OSError:
                    pass
        shutil.rmtree(TMP_DIR, ignore_errors=True)
        TMP_DIR.mkdir(parents=True, exist_ok=True)

        env = os.environ.copy()
        env["DB_PATH"] = str(DB_PATH)
        env["PORT"] = str(PORT)
        env["STUDIO_PASSWORD"] = "honeycomb"

        seed = subprocess.run(
            [NODE, "--disable-warning=ExperimentalWarning", "backend/src/seed.js"],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=90,
        )
        (LOGS_DIR / "seed.log").write_text(
            f"$ DB_PATH={DB_PATH} node --disable-warning=ExperimentalWarning backend/src/seed.js\n"
            f"exit={seed.returncode}\n--- stdout ---\n{seed.stdout}\n--- stderr ---\n{seed.stderr}\n",
            encoding="utf-8",
        )
        if seed.returncode != 0:
            raise RuntimeError(f"seed 失败（exit={seed.returncode}）：{seed.stderr[:500]}")

        log_path = LOGS_DIR / "isolated-server.log"
        self.server_log = open(log_path, "w", encoding="utf-8")
        self.server_log.write(f"$ PORT={PORT} DB_PATH={DB_PATH} node --disable-warning=ExperimentalWarning backend/src/server.js\n")
        self.server_log.flush()
        self.proc = subprocess.Popen(
            [NODE, "--disable-warning=ExperimentalWarning", "backend/src/server.js"],
            cwd=str(ROOT),
            env=env,
            stdout=self.server_log,
            stderr=subprocess.STDOUT,
            text=True,
        )
        deadline = time.time() + 25
        last_err = None
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"隔离服务提前退出（code={self.proc.returncode}），见 qa/evidence/e2e/logs/isolated-server.log")
            try:
                st, data = http_json(BASE + "/api/health", timeout=2)
                if st == 200 and isinstance(data, dict) and data.get("status") == "ok":
                    self.seed_health = data
                    return
            except Exception as exc:  # noqa: BLE001
                last_err = exc
            time.sleep(0.25)
        raise RuntimeError(f"隔离服务 /api/health 未在 25s 内就绪：{last_err}")

    def stop_isolated(self):
        if self.proc is not None:
            try:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=3)
            except Exception:  # noqa: BLE001
                pass
            self.proc = None
        if self.server_log is not None:
            try:
                self.server_log.close()
            except Exception:  # noqa: BLE001
                pass
            self.server_log = None
        shutil.rmtree(TMP_DIR, ignore_errors=True)

    def final_health(self):
        try:
            st, data = http_json(BASE + "/api/health", timeout=3)
            return {"status": st, "body": data}
        except Exception as exc:  # noqa: BLE001
            return {"status": None, "error": str(exc)}

    def run_groups(self, group_funcs):
        for gid, fn in group_funcs:
            if self.only_groups is not None and gid not in self.only_groups:
                continue
            try:
                fn(self)
            except Exception as exc:  # noqa: BLE001
                tb = traceback.format_exc(limit=5)
                g = self.current_group or gid
                self.start_group(g, self.group_titles.get(g, gid))
                self.record(g, f"[{gid}] 模块执行未捕获异常", False, "模块完整执行", f"{type(exc).__name__}: {exc}", {"traceback": tb[-1200:]})
            finally:
                self.end_group()

    # ------------------------------ 结果输出 ------------------------------

    def build_results(self):
        failed_checks = [c for c in self.checks if c["status"] == "FAIL"]
        passed = sum(1 for c in self.checks if c["status"] == "PASS")
        groups_out = {}
        for gid in self.groups:
            st = self.group_stats.get(gid)
            if st and st["total"] > 0:
                groups_out[gid] = dict(st)
        duration = round(time.time() - self.started, 2)
        return {
            "generatedAt": now_iso(),
            "startedAt": datetime.fromtimestamp(self.started, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "project": "NECTAR",
            "script": "qa/e2e_stability.py",
            "mode": "隔离实例 127.0.0.1:8898 全量交互 + 生产 localhost:8787 只读冒烟",
            "durationSeconds": duration,
            "environment": {
                "python": sys.version.split()[0],
                "node": subprocess.run([NODE, "--version"], capture_output=True, text=True).stdout.strip(),
                "playwright": self.pw_version,
                "chromium": self.browser_version,
                "platform": os.uname().sysname + " " + os.uname().release,
                "baseUrl": BASE,
                "prodUrl": PROD,
                "isolatedPort": PORT,
                "isolatedDbPath": str(DB_PATH),
                "isolatedServerLog": "qa/evidence/e2e/logs/isolated-server.log",
                "screenshotsDir": "qa/evidence/e2e/screenshots",
                "cmd": "python3 qa/e2e_stability.py",
            },
            "summary": {
                "total": len(self.checks),
                "passed": passed,
                "failed": len(failed_checks),
                "groups": groups_out,
            },
            "checks": self.checks,
            "failures": [
                {"id": c["id"], "group": c["group"], "name": c["name"], "expected": c["expected"], "actual": c["actual"]}
                for c in failed_checks
            ],
            "consoleSummary": self.console_totals,
            "diagnostics": self.diag_ledger,
            "overflow": self.overflow,
            "performance": self.performance,
            "accessibility": self.accessibility,
            "screenshots": self.screenshots,
            "observations": self.observations,
            "notes": self.notes,
            "isolatedFinalHealth": (
                self.captured_final_health if self.captured_final_health is not None else self.final_health()
            ),
        }

    def write_results(self):
        res = self.build_results()
        RESULT_JSON.parent.mkdir(parents=True, exist_ok=True)
        RESULT_JSON.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return res


# --------------------------------------------------------------------------
# GROUP S — 环境与隔离实例
# --------------------------------------------------------------------------

def group_S(r):
    g = "S"
    r.start_group(g, "环境准备与隔离实例（seed / 启动 / SPA 回退 / 生产健康）")

    def health_prod():
        st, d = http_json(PROD + "/api/health")
        c = (d or {}).get("counts", {}) if isinstance(d, dict) else {}
        want = {"posts": 12, "published": 12, "drafts": 0, "comments": 5, "gallery": 37, "subscribers": 0}
        ok = (
            st == 200
            and isinstance(d, dict)
            and d.get("status") == "ok"
            and d.get("service") == "nectar-api"
            and d.get("version") == "1.0.0"
            and d.get("database") == "connected"
            and isinstance(d.get("uptime"), (int, float))
            and c == want
        )
        return R(ok, {"status": st, "service": d.get("service") if isinstance(d, dict) else None, "counts": c}, {"raw": d})

    r.check(g, "生产 8787 /api/health：200 ok、uptime 数值、计数 12/12/0/5/37/0", health_prod, "counts = 12 posts / 12 published / 0 drafts / 5 comments / 37 gallery / 0 subscribers")

    def health_iso():
        d = r.seed_health or {}
        c = d.get("counts", {}) if isinstance(d, dict) else {}
        want = {"posts": 12, "published": 12, "drafts": 0, "comments": 5, "gallery": 37, "subscribers": 0}
        ok = d.get("status") == "ok" and isinstance(d.get("uptime"), (int, float)) and c == want
        return R(ok, {"counts": c, "uptime": d.get("uptime")}, {"raw": d})

    r.check(g, "隔离 8898 自灌库启动后 /api/health 计数 = 12/12/0/5/37/0", health_iso, "隔离库初始状态干净")

    def spa_fallback():
        out = {}
        for path in ["/", "/journal", "/gallery", "/studio", "/this-does-not-exist"]:
            st, hdrs, text = http_raw(BASE + path)
            ctype = hdrs.get("Content-Type", hdrs.get("content-type", ""))
            out[path] = {"status": st, "type": ctype, "hasRoot": '<div id="root">' in text, "bytes": len(text)}
        ok = all(v["status"] == 200 and "text/html" in v["type"] and v["hasRoot"] for v in out.values())
        return R(ok, out)

    r.check(g, "SPA 回退：/、/journal、/gallery、/studio、未知路由均 200 text/html + #root", spa_fallback, "全部返回 index.html")

    def favicon():
        st, hdrs, text = http_raw(BASE + "/favicon.svg")
        ctype = hdrs.get("Content-Type", hdrs.get("content-type", ""))
        return R(st == 200 and "svg" in ctype and "<svg" in text, {"status": st, "type": ctype, "bytes": len(text)})

    r.check(g, "favicon /favicon.svg：200 且为 SVG", favicon, "200 image/svg+xml")


# --------------------------------------------------------------------------
# GROUP P — 生产只读冒烟
# --------------------------------------------------------------------------

def group_P(r):
    g = "P"
    r.start_group(g, "生产 8787 只读冒烟（首页 / 文章 / 图库 / 期刊 / 健康检查；不写）")
    parity = {}

    with r.session("P-prod-home", base=PROD) as s:
        pg, d = s.page, s.diag
        s.goto("/")
        wait_ready(pg, "home")
        hero = pg.evaluate(
            """() => {
                const img = document.querySelector('.hero-card__media img');
                return {
                    title: (document.querySelector('.hero-card__title')?.innerText || '').trim(),
                    href: document.querySelector('.hero-card__title a')?.getAttribute('href'),
                    src: img?.getAttribute('src'),
                    nw: img?.naturalWidth || 0,
                    loading: img?.loading,
                    h1: document.querySelectorAll('h1').length,
                    wall: document.querySelectorAll('.wall-strip__item').length,
                    worlds: document.querySelectorAll('.world-tile').length,
                    buzz: document.querySelectorAll('.buzz__list > li').length,
                };
            }"""
        )
        parity["homeHeroTitle"] = hero["title"]
        r.check(
            g,
            "生产首页只读：hero 用真实 pgr-cover.jpg 加载、标题/CTA/4 buzz/5 worlds/6 wall 渲染",
            lambda: R(
                hero["src"] == "/images/gallery/pgr-cover.jpg"
                and hero["nw"] > 0
                and hero["loading"] == "eager"
                and "The Long Winter of Babylonia" in hero["title"]
                and hero["href"] == "/journal/the-long-winter-of-babylonia"
                and hero["h1"] == 1
                and hero["worlds"] == 5
                and hero["buzz"] == 4
                and hero["wall"] == 6,
                hero,
            ),
            "hero src=/images/gallery/pgr-cover.jpg 且 naturalWidth>0，1 个 h1",
        )
        r.diag_check(g, "生产首页只读会话", d)

    with r.session("P-prod-article", base=PROD) as s:
        pg, d = s.page, s.diag
        s.goto("/journal/the-long-winter-of-babylonia")
        wait_ready(pg, "article")
        info = pg.evaluate(
            """() => {
                const img = document.querySelector('.article-cover__media img');
                return {
                    title: (document.querySelector('.article-title')?.innerText || '').trim(),
                    cover: img?.getAttribute('src'),
                    nw: img?.naturalWidth || 0,
                    h2: document.querySelectorAll('#article-body h2').length,
                    toc: document.querySelectorAll('.toc__link').length,
                    h1: document.querySelectorAll('h1').length,
                };
            }"""
        )
        parity["articleTitle"] = info["title"]
        r.check(
            g,
            "生产文章页只读：标题/h1/封面 pgr-cover.jpg 加载、3 个 h2 与 3 个 TOC 项",
            lambda: R(
                "The Long Winter of Babylonia" in info["title"]
                and info["cover"] == "/images/gallery/pgr-cover.jpg"
                and info["nw"] > 0
                and info["h2"] == 3
                and info["toc"] == 3
                and info["h1"] == 1,
                info,
            ),
            "文章标题正确、封面 naturalWidth>0、TOC=3",
        )
        r.diag_check(g, "生产文章页只读会话", d)

    with r.session("P-prod-gallery", base=PROD) as s:
        pg, d = s.page, s.diag
        s.goto("/gallery")
        wait_ready(pg, "gallery")
        try:
            wait_js(pg, "() => { const i = document.querySelector('.wall-card__media img'); return !!i && i.complete && i.naturalWidth > 0; }", timeout=6000)
        except Exception:  # noqa: BLE001
            pass
        info = pg.evaluate(
            """() => {
                const cards = document.querySelectorAll('.wall-card');
                const first = document.querySelector('.wall-card__media img');
                return {
                    count: cards.length,
                    countText: (document.querySelector('.wall-toolbar__count')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    firstSrc: first?.getAttribute('src'),
                    firstNw: first?.naturalWidth || 0,
                    h1: document.querySelectorAll('h1').length,
                };
            }"""
        )
        parity["galleryCount"] = info["count"]
        r.check(
            g,
            "生产图库只读：37 works、首图真实加载、1 个 h1",
            lambda: R(
                info["count"] == 37
                and "37 works" in info["countText"]
                and info["firstSrc"] == "/images/gallery/pgr-cover.jpg"
                and info["firstNw"] > 0
                and info["h1"] == 1,
                info,
            ),
            "37 works，首图加载成功",
        )
        r.diag_check(g, "生产图库只读会话", d)

    with r.session("P-prod-journal", base=PROD) as s:
        pg, d = s.page, s.diag
        s.goto("/journal")
        wait_ready(pg, "journal")
        info = pg.evaluate(
            """() => ({
                headCount: (document.querySelector('.journal-head__count strong')?.innerText || '').trim(),
                cards: document.querySelectorAll('.journal-grid .post-card').length,
                toolbar: (document.querySelector('.journal-toolbar__count')?.innerText || '').replace(/\\s+/g, ' ').trim(),
                firstHref: document.querySelector('.journal-grid .post-card__link')?.getAttribute('href'),
                h1: document.querySelectorAll('h1').length,
            })"""
        )
        parity["journalTotal"] = info["headCount"]
        r.check(
            g,
            "生产 Journal 只读：计数 12、首屏 9 卡、工具栏 Showing 9 of 12",
            lambda: R(
                info["headCount"] == "12"
                and info["cards"] == 9
                and "Showing 9 of 12" in info["toolbar"]
                and info["firstHref"] == "/journal/the-long-winter-of-babylonia"
                and info["h1"] == 1,
                info,
            ),
            "count=12, cards=9, Showing 9 of 12",
        )
        r.diag_check(g, "生产 Journal 只读会话", d)

    # 只读后计数不变
    def prod_unchanged():
        st, d = http_json(PROD + "/api/health")
        c = (d or {}).get("counts", {}) if isinstance(d, dict) else {}
        want = {"posts": 12, "published": 12, "drafts": 0, "comments": 5, "gallery": 37, "subscribers": 0}
        return R(st == 200 and c == want, {"status": st, "counts": c})

    r.check(g, "生产只读冒烟后数据未变（posts 12 / comments 5 / gallery 37 / subscribers 0）", prod_unchanged, "只读，无写入副作用")

    def parity_check():
        ok = (
            parity.get("homeHeroTitle") == r.parity_home_title_expected
            and parity.get("galleryCount") == 37
            and parity.get("journalTotal") == "12"
            and "The Long Winter of Babylonia" in (parity.get("articleTitle") or "")
        )
        return R(ok, parity, {"expectedHeroTitle": r.parity_home_title_expected})

    r.parity_home_title_expected = (
        itv(BASE, "/api/posts/the-long-winter-of-babylonia")[1] or {}
    ).get("title", "")
    r.check(g, "生产与隔离/API 行为一致（hero 标题、文章标题、12 篇、37 works）", parity_check, "关键 DOM 与 API 预期一致")


# --------------------------------------------------------------------------
# GROUP A — 基线 / 资源
# --------------------------------------------------------------------------

def group_A(r):
    g = "A"
    r.start_group(g, "基线与资源（同源、lang/title、favicon、图片属性、console）")
    with r.session("A-home-baseline", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        s.goto("/")
        wait_ready(pg, "home")
        info = pg.evaluate(
            """() => {
                const imgs = Array.from(document.images);
                const hero = document.querySelector('.hero-card__media img');
                const nonHero = imgs.filter(i => i !== hero);
                return {
                    lang: document.documentElement.lang,
                    title: document.title,
                    desc: document.querySelector('meta[name="description"]')?.getAttribute('content') || '',
                    iconHref: document.querySelector('link[rel="icon"]')?.getAttribute('href'),
                    hero: hero ? { src: hero.getAttribute('src'), loading: hero.loading, fp: hero.getAttribute('fetchpriority'), nw: hero.naturalWidth } : null,
                    totalImgs: imgs.length,
                    nonHeroAllLazy: nonHero.every(i => i.loading === 'lazy'),
                    nonLazy: nonHero.filter(i => i.loading !== 'lazy').map(i => i.getAttribute('src')),
                    eagerCount: imgs.filter(i => i.loading === 'eager').length,
                };
            }"""
        )
        r.check(
            g,
            "页面 lang=en、title 含 NECTAR、meta description 非空、favicon link 存在",
            lambda: R(
                info["lang"] == "en"
                and "NECTAR" in info["title"]
                and len(info["desc"]) > 40
                and info["iconHref"] == "/favicon.svg",
                {k: info[k] for k in ("lang", "title", "desc", "iconHref")},
            ),
            "lang=en, title 含 NECTAR, icon=/favicon.svg",
        )
        r.check(
            g,
            "首屏 hero eager + fetchpriority=high；其余图片全部 lazy",
            lambda: R(
                info["hero"] is not None
                and info["hero"]["src"] == "/images/gallery/pgr-cover.jpg"
                and info["hero"]["loading"] == "eager"
                and info["hero"]["fp"] == "high"
                and info["eagerCount"] == 1
                and info["nonHeroAllLazy"]
                and info["totalImgs"] >= 20,
                {k: info[k] for k in ("hero", "totalImgs", "eagerCount", "nonLazy")},
            ),
            "仅 hero 为 eager/high，共约 25 张图其余 lazy",
        )

        def same_origin():
            ext = d.external
            reqs = list(d.all_requests)
            fonts = [u.split("/")[-1] for u in reqs if ".woff2" in u]
            all_http = [u for u in reqs if u.startswith("http")]
            same = all(urllib.parse.urlparse(u).netloc == urllib.parse.urlparse(BASE).netloc for u in all_http)
            return R(len(ext) == 0 and same and any("/assets/" in u for u in reqs), {
                "external": ext,
                "httpRequests": len(all_http),
                "fontsLoaded": len(fonts),
                "fontSamples": fonts[:4],
            })

        r.check(g, "所有资源请求均为同源（无外链字体/图片/CDN）", same_origin, "externalRequests = 0 且字体从 /assets 本地加载")

        def favicon_browser():
            res = pg.evaluate("() => fetch('/favicon.svg').then(r => ({status: r.status, type: r.headers.get('content-type')}))")
            return R(res["status"] == 200 and "svg" in (res["type"] or ""), res)

        r.check(g, "浏览器内 fetch /favicon.svg 200 + SVG content-type", favicon_browser, "status=200, image/svg+xml")

        def home_images_loaded():
            res = ensure_all_images(pg)
            return R(
                res["total"] >= 20 and res["fallbackCount"] == 0 and not res["broken"] and res["loaded"] == res["total"],
                {k: res[k] for k in ("total", "loaded", "broken", "incomplete", "fallbackCount")},
            )

        r.check(g, "首页图片资源全部真实：无 .smart-img--fallback、无 naturalWidth=0", home_images_loaded, "全部图片加载成功、fallback=0")
        r.diag_check(g, "A-home-baseline 会话", d)


# --------------------------------------------------------------------------
# 占位：后续模块在脚本后半部分实现（GROUPS 列表在文件末尾）
# --------------------------------------------------------------------------

# --------------------------------------------------------------------------
# 通用业务等待
# --------------------------------------------------------------------------

def dismiss_toasts(page, max_clicks=4):
    for _ in range(max_clicks):
        btns = page.locator(".toast__close")
        if btns.count() == 0:
            break
        try:
            btns.first.click(timeout=1200)
        except Exception:  # noqa: BLE001
            break
    page.wait_for_timeout(120)


def wait_toast(page, text, timeout=6000):
    wait_js(
        page,
        "(t) => Array.from(document.querySelectorAll('.toast__msg')).some(x => (x.textContent || '').includes(t))",
        arg=text,
        timeout=timeout,
        desc=f"toast 包含 {text}",
    )


def api_posts(base, **params):
    qs = urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
    st, data = itv(base, "/api/posts" + (("?" + qs) if qs else ""))
    if st != 200 or not isinstance(data, dict):
        raise RuntimeError(f"GET /api/posts?{qs} 失败：{st} {data}")
    return data


def api_gallery(base, **params):
    qs = urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
    st, data = itv(base, "/api/gallery" + (("?" + qs) if qs else ""))
    if st != 200 or not isinstance(data, dict):
        raise RuntimeError(f"GET /api/gallery?{qs} 失败：{st} {data}")
    return data


def card_hrefs(page, scope=".journal-grid"):
    return page.evaluate(
        "(sel) => Array.from(document.querySelectorAll(sel + ' .post-card__link')).map(a => a.getAttribute('href'))",
        scope,
    )


def wait_cards(page, scope, expected_slugs, timeout=9000):
    expected = [f"/journal/{s}" for s in expected_slugs]
    # wait_for_function 只接受单个 arg：把两个值打包传入
    wait_js(
        page,
        "([sel, expected]) => { const cards = Array.from(document.querySelectorAll(sel + ' .post-card__link')).map(a => a.getAttribute('href')); return JSON.stringify(cards) === JSON.stringify(expected); }",
        arg=[scope, expected],
        timeout=timeout,
        desc=f"{scope} 卡片与预期不一致：{expected_slugs[:3]}…",
    )


# --------------------------------------------------------------------------
# GROUP G — 全局壳
# --------------------------------------------------------------------------

def group_G(r):
    g = "G"
    r.start_group(g, "全局壳（ticker、sticky header、导航、Join、footer、404、移动菜单）")

    with r.session("G-desktop-shell", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        s.goto("/")
        wait_ready(pg, "home")

        def ticker_check():
            info = pg.evaluate(
                """() => {
                    const t = document.querySelector('.ticker');
                    const tr = t?.getBoundingClientRect();
                    const h = document.querySelector('.site-header')?.getBoundingClientRect();
                    const cs = t ? getComputedStyle(t) : null;
                    return {
                        exists: !!t,
                        text: (t?.textContent || '').replace(/\\s+/g, ' ').toLowerCase(),
                        top: tr?.top, bottom: tr?.bottom,
                        headerTop: h?.top,
                        visible: !!t && tr.width > 300 && tr.height > 10 && cs.display !== 'none' && cs.visibility !== 'hidden',
                    };
                }"""
            )
            ok = (
                info["exists"]
                and info["visible"]
                and "issue 07" in info["text"]
                and "the winter dispatch" in info["text"]
                and "punishing: gray raven" in info["text"]
                and abs(info["top"]) < 1
                and info["headerTop"] >= info["bottom"] - 8
            )
            return R(ok, info)

        r.check(g, "顶部 ticker 可见且含 ISSUE 07 — THE WINTER DISPATCH 与游戏名，位于 header 之上", ticker_check, "ticker 顶部贴顶、header 紧随其后")

        def sticky_check():
            before = pg.evaluate(
                """() => { const h = document.querySelector('.site-header'); const cs = getComputedStyle(h); return { cls: h.className, position: cs.position, top: h.getBoundingClientRect().top }; }"""
            )
            pg.evaluate("() => window.scrollTo(0, 700)")
            pg.wait_for_timeout(260)
            after = pg.evaluate(
                """() => { const h = document.querySelector('.site-header'); const cs = getComputedStyle(h); return { cls: h.className, position: cs.position, top: Math.round(h.getBoundingClientRect().top), bg: cs.backgroundColor, border: cs.borderBottomColor, scrollY: window.scrollY }; }"""
            )
            pg.evaluate("() => window.scrollTo(0, 0)")
            pg.wait_for_timeout(220)
            ok = (
                "is-solid" not in before["cls"]
                and before["position"] == "sticky"
                and "is-solid" in after["cls"]
                and after["top"] == 0
                and after["scrollY"] > 400
                and after["bg"] not in ("rgba(0, 0, 0, 0)", "transparent")
            )
            return R(ok, {"before": before, "after": after})

        r.check(g, "sticky header：初始透明；滚动 700px 后变实底、保持 top=0", sticky_check, "position=sticky，滚动后 .is-solid 且 top=0")

        def logo_home():
            s.goto("/gallery")
            wait_ready(pg, "gallery")
            pg.locator(".site-header a.logo").click()
            pg.wait_for_selector(".hero-card", timeout=12000)
            return R(urllib.parse.urlparse(pg.url).path == "/", {"url": pg.url})

        r.check(g, "点击 header logo 从 /gallery 返回首页 /", logo_home, "pathname=/")

        def nav_links():
            out = {}
            pg.locator('.site-nav a.nav-link[href="/#worlds"]').click()
            wait_js(pg, "() => location.hash === '#worlds' && !!document.getElementById('worlds')", timeout=5000)
            wait_js(
                pg,
                "() => { const r = document.getElementById('worlds').getBoundingClientRect(); return r.top > -100 && r.top < 160 && window.scrollY > 200; }",
                timeout=5000,
                desc="Worlds 锚点滚动到 #worlds",
            )
            pg.wait_for_timeout(250)
            out["worlds"] = pg.evaluate(
                "() => { const r = document.getElementById('worlds').getBoundingClientRect(); return { hash: location.hash, top: Math.round(r.top), scrollY: Math.round(window.scrollY) }; }"
            )
            pg.locator('.site-nav a.nav-link[href="/journal"]').click()
            pg.wait_for_selector(".journal-page")
            out["journal"] = urllib.parse.urlparse(pg.url).path
            pg.locator('.site-nav a.nav-link[href="/gallery"]').click()
            pg.wait_for_selector(".wall-page")
            out["gallery"] = urllib.parse.urlparse(pg.url).path
            pg.locator('.site-nav a.nav-link[href="/studio"]').click()
            pg.wait_for_selector(".studio-page--gate .gate")
            out["studio"] = urllib.parse.urlparse(pg.url).path
            ok = (
                out["journal"] == "/journal"
                and out["gallery"] == "/gallery"
                and out["studio"] == "/studio"
                and -100 < out["worlds"]["top"] < 160
                and out["worlds"]["scrollY"] > 200
            )
            return R(ok, out)

        r.check(g, "导航链接：Worlds→首页 #worlds 并滚动到位；Journal / Gallery / Studio 路由正确", nav_links, "4 个导航链接均可点击并正确导航")

        def join_from_home():
            s.goto("/")
            wait_ready(pg, "home")
            pg.locator(".site-header .header-join").click()
            wait_js(
                pg,
                "() => { const el = document.getElementById('newsletter'); if (!el) return false; const r = el.getBoundingClientRect(); return location.hash === '#newsletter' && r.top > -120 && r.top < 220 && window.scrollY > 600; }",
                timeout=6000,
                desc="首页 Join the hive 滚动到 #newsletter",
            )
            pg.wait_for_timeout(280)
            info = pg.evaluate(
                "() => { const r = document.getElementById('newsletter').getBoundingClientRect(); return { hash: location.hash, top: Math.round(r.top), scrollY: Math.round(window.scrollY) }; }"
            )
            return R(-120 < info["top"] < 220 and info["scrollY"] > 600, info)

        r.check(g, "首页点击 Join the hive 平滑滚动到 #newsletter 面板", join_from_home, "#newsletter 进入视口")

        def join_from_gallery():
            s.goto("/gallery")
            wait_ready(pg, "gallery")
            pg.locator(".site-header .header-join").click()
            pg.wait_for_selector(".hero-card", timeout=12000)
            try:
                wait_js(
                    pg,
                    "() => { const el = document.getElementById('newsletter'); if (!el) return false; const r = el.getBoundingClientRect(); return location.hash === '#newsletter' && r.top > -120 && r.top < 320 && window.scrollY > 600; }",
                    timeout=6000,
                    desc="跨页 Join the hive 滚动到 #newsletter",
                )
            except Exception:  # noqa: BLE001
                pass
            pg.wait_for_timeout(450)
            info = pg.evaluate(
                "() => { const el = document.getElementById('newsletter'); if (!el) return {hash: location.hash, missing: true}; const r = el.getBoundingClientRect(); return { hash: location.hash, top: Math.round(r.top), scrollY: Math.round(window.scrollY) }; }"
            )
            return R(not info.get("missing") and info.get("hash") == "#newsletter" and -120 < info.get("top", 9999) < 320 and info.get("scrollY", 0) > 600, info)

        r.check(g, "从 /gallery 点击 Join the hive：跨页导航到 /#newsletter 并滚动到位", join_from_gallery, "跨页 #newsletter 进入视口")

        def footer_links():
            s.goto("/")
            wait_ready(pg, "home")
            pg.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")
            pg.wait_for_timeout(350)
            info = pg.evaluate(
                """() => {
                    const footer = document.querySelector('.site-footer');
                    const links = Array.from(footer.querySelectorAll('a.footer-link')).map(a => ({ text: (a.textContent || '').trim(), href: a.getAttribute('href') }));
                    const credits = (footer.querySelector('.site-footer__credits')?.textContent || '').replace(/\\s+/g, ' ').trim();
                    const rect = footer.getBoundingClientRect();
                    return {
                        visible: rect.top < window.innerHeight && rect.bottom > 0,
                        count: links.length,
                        links,
                        credits,
                        hasForm: !!footer.querySelector('.newsletter-form input[type="email"]'),
                        hasTopBtn: !!footer.querySelector('.footer-top-btn'),
                    };
                }"""
            )
            hrefs = [l["href"] for l in info["links"]]
            ok = (
                info["visible"]
                and info["count"] == 10
                and "/journal?game=genshin" in hrefs
                and "/gallery" in hrefs
                and "/studio" in hrefs
                and "/#worlds" in hrefs
                and "/#newsletter" in hrefs
                and "Kuro Games" in info["credits"]
                and "HoYoverse" in info["credits"]
                and info["hasForm"]
                and info["hasTopBtn"]
            )
            return R(ok, {k: info[k] for k in ("visible", "count", "hasForm", "hasTopBtn")} | {"hrefs": hrefs})

        r.check(g, "footer：10 个链接（5 世界 + 5 栏目）、credits 含 Kuro Games / HoYoverse、迷你订阅表单、返回顶部按钮", footer_links, "footer 结构完整")

        def footer_nav_and_top():
            pg.locator('.site-footer a.footer-link[href="/gallery"]').click()
            pg.wait_for_selector(".wall-page")
            out = {"footerLinkPath": urllib.parse.urlparse(pg.url).path}
            s.goto("/")
            wait_ready(pg, "home")
            pg.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")
            pg.wait_for_timeout(300)
            pg.locator(".footer-top-btn").click()
            wait_js(pg, "() => window.scrollY < 5", timeout=4000, desc="返回顶部")
            out["scrollYAfterTop"] = pg.evaluate("() => Math.round(window.scrollY)")
            return R(out["footerLinkPath"] == "/gallery" and out["scrollYAfterTop"] < 5, out)

        r.check(g, "footer 链接导航（The Wall → /gallery）与 Back to top 回到顶部", footer_nav_and_top, "/gallery 可达，scrollY≈0")

        def not_found():
            s.goto("/this-does-not-exist")
            pg.wait_for_selector(".notfound", timeout=12000)
            pg.wait_for_timeout(450)
            r.shot(pg, "desktop-1440-404.png", settle_ms=150)
            info = pg.evaluate(
                """() => ({
                    h1: (document.querySelector('.notfound__title')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    code: (document.querySelector('.notfound__code')?.textContent || '').trim(),
                    eyebrow: (document.querySelector('.notfound .eyebrow')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    title: document.title,
                    homeHref: document.querySelector('.notfound__actions a.btn--ink')?.getAttribute('href'),
                    journalHref: document.querySelector('.notfound__actions a.btn--ghost')?.getAttribute('href'),
                    h1Count: document.querySelectorAll('h1').length,
                })"""
            )
            pg.locator('.notfound__actions a.btn--ink').click()
            pg.wait_for_selector(".hero-card", timeout=12000)
            info["afterClickPath"] = urllib.parse.urlparse(pg.url).path
            ok = (
                info["code"] == "404"
                and "Even bees get lost sometimes" in info["h1"]
                and "Error 404" in info["eyebrow"]
                and "Page not found" in info["title"]
                and info["homeHref"] == "/"
                and info["journalHref"] == "/journal"
                and info["h1Count"] == 1
                and info["afterClickPath"] == "/"
            )
            return R(ok, info)

        r.check(g, "未知路由 /this-does-not-exist：设计好的 404 页（1 个 h1、404 码、回首页/Journal 入口）且可回首页", not_found, "404 页面完整，Back to the hive → /")
        r.diag_check(g, "G-desktop-shell 会话", d)

    with r.session("G-mobile-menu", viewport=(390, 844), has_touch=True, is_mobile=True) as s:
        pg, d = s.page, s.diag
        s.goto("/")
        wait_ready(pg, "home")

        def mobile_open():
            vis = pg.evaluate(
                """() => {
                    const b = document.querySelector('.burger');
                    const n = document.querySelector('.site-nav');
                    return { burgerVisible: !!b && getComputedStyle(b).display !== 'none' && b.getBoundingClientRect().width > 0, navVisible: !!n && getComputedStyle(n).display !== 'none', expanded: b?.getAttribute('aria-expanded') };
                }"""
            )
            pg.locator(".burger").click()
            pg.wait_for_selector(".mobile-menu", timeout=5000)
            pg.wait_for_timeout(260)
            info = pg.evaluate(
                """() => {
                    const m = document.querySelector('.mobile-menu');
                    const cs = m ? getComputedStyle(m) : null;
                    const r = m?.getBoundingClientRect();
                    const links = Array.from(document.querySelectorAll('.mobile-menu__link'));
                    return {
                        role: m?.getAttribute('role'),
                        modal: m?.getAttribute('aria-modal'),
                        label: m?.getAttribute('aria-label'),
                        expanded: document.querySelector('.burger')?.getAttribute('aria-expanded'),
                        bodyOverflow: document.body.style.overflow,
                        focusInside: !!m && m.contains(document.activeElement),
                        activeLabel: document.activeElement?.getAttribute('aria-label') || document.activeElement?.className,
                        linkLabels: links.map(a => (a.querySelector('.mobile-menu__label')?.textContent || '').trim()),
                        worldLinks: document.querySelectorAll('.mobile-world-link').length,
                        rect: r ? { top: Math.round(r.top), left: Math.round(r.left), width: Math.round(r.width), height: Math.round(r.height) } : null,
                        fixed: cs?.position,
                    };
                }"""
            )
            info["burgerBefore"] = vis
            r.shot(pg, "mobile-390-menu.png", settle_ms=150)
            ok = (
                vis["burgerVisible"]
                and not vis["navVisible"]
                and info["role"] == "dialog"
                and info["modal"] == "true"
                and info["label"] == "Site menu"
                and info["expanded"] == "true"
                and info["bodyOverflow"] == "hidden"
                and info["focusInside"]
                and info["linkLabels"] == ["Journal", "Worlds", "Gallery", "Studio"]
                and info["worldLinks"] == 5
                and info["fixed"] == "fixed"
                and info["rect"] and info["rect"]["width"] == 390 and info["rect"]["top"] == 0
            )
            return R(ok, info)

        r.check(g, "移动端（390）burger 可见/桌面导航隐藏；打开全屏菜单 dialog、焦点入内、滚动锁定、4 导航+5 世界链接", mobile_open, "role=dialog aria-modal=true，body overflow=hidden")

        def mobile_esc():
            pg.keyboard.press("Escape")
            wait_js(pg, "() => !document.querySelector('.mobile-menu')", timeout=3000, desc="移动菜单 Esc 关闭")
            pg.wait_for_timeout(150)
            info = pg.evaluate(
                """() => ({
                    menu: !!document.querySelector('.mobile-menu'),
                    overflow: document.body.style.overflow,
                    expanded: document.querySelector('.burger')?.getAttribute('aria-expanded'),
                    focusRestored: (document.activeElement?.className || '').toString().includes('burger'),
                })"""
            )
            return R(not info["menu"] and info["overflow"] != "hidden" and info["expanded"] == "false" and info["focusRestored"], info)

        r.check(g, "移动菜单 Esc 关闭、body 滚动恢复、焦点回到 burger", mobile_esc, "菜单关闭且 overflow 恢复")

        def mobile_focus_trap():
            pg.locator(".burger").click()
            pg.wait_for_selector(".mobile-menu")
            pg.wait_for_timeout(200)
            stops = []
            for _ in range(9):
                pg.keyboard.press("Tab")
                stops.append(
                    pg.evaluate(
                        "() => ({ inside: !!document.activeElement?.closest('.mobile-menu'), tag: document.activeElement?.tagName, text: (document.activeElement?.textContent || '').trim().slice(0, 24), cls: (document.activeElement?.className || '').toString().slice(0, 40) })"
                    )
                )
            pg.keyboard.press("Escape")
            wait_js(pg, "() => !document.querySelector('.mobile-menu')", timeout=3000)
            ok = all(x["inside"] for x in stops) and len(stops) == 9
            return R(ok, {"stops": stops[:4], "allInside": ok})

        r.check(g, "移动菜单 Tab 焦点陷阱：连续 9 次 Tab 焦点始终留在 dialog 内", mobile_focus_trap, "9/9 焦点在 .mobile-menu 内")

        def mobile_nav_link():
            pg.locator(".burger").click()
            pg.wait_for_selector(".mobile-menu")
            pg.locator(".mobile-menu__link", has_text="Journal").click()
            pg.wait_for_selector(".journal-page", timeout=8000)
            pg.wait_for_timeout(150)
            info = pg.evaluate(
                "() => ({ path: location.pathname, menu: !!document.querySelector('.mobile-menu'), overflow: document.body.style.overflow })"
            )
            ok = info["path"] == "/journal" and not info["menu"] and info["overflow"] != "hidden"
            return R(ok, info)

        r.check(g, "移动菜单点击 Journal：导航到 /journal 且菜单关闭、滚动恢复", mobile_nav_link, "/journal")

        def mobile_menu_search():
            s.goto("/")
            wait_ready(pg, "home")
            pg.locator(".burger").click()
            pg.wait_for_selector(".mobile-menu")
            pg.locator(".mobile-menu__cta button").click()
            pg.wait_for_selector(".search-panel__input", timeout=5000)
            pg.wait_for_timeout(120)
            info1 = pg.evaluate(
                "() => ({ menu: !!document.querySelector('.mobile-menu'), search: !!document.querySelector('.search-panel'), overflow: document.body.style.overflow, focus: document.activeElement?.className })"
            )
            pg.keyboard.press("Escape")
            wait_js(pg, "() => !document.querySelector('.search-panel')", timeout=3000)
            pg.wait_for_timeout(120)
            info2 = pg.evaluate("() => ({ overflow: document.body.style.overflow })")
            ok = (
                not info1["menu"]
                and info1["search"]
                and info1["overflow"] == "hidden"
                and "search-panel__input" in (info1["focus"] or "")
                and info2["overflow"] != "hidden"
            )
            return R(ok, {"open": info1, "afterEsc": info2})

        r.check(g, "移动菜单内 Search 按钮：关闭菜单并打开搜索面板，Esc 后滚动恢复", mobile_menu_search, "搜索面板打开、焦点在输入框")

        def mobile_menu_join():
            pg.locator(".burger").click()
            pg.wait_for_selector(".mobile-menu")
            pg.wait_for_timeout(180)
            pg.locator('.mobile-menu a.btn--ink[href="/#newsletter"]').click()
            pg.wait_for_selector(".hero-card", timeout=8000)
            try:
                wait_js(
                    pg,
                    "() => { const el = document.getElementById('newsletter'); if (!el) return false; const r = el.getBoundingClientRect(); return location.hash === '#newsletter' && r.top > -120 && r.top < 340 && window.scrollY > 500; }",
                    timeout=6000,
                    desc="移动菜单 Join the hive 滚动到 newsletter",
                )
            except Exception:  # noqa: BLE001
                pass
            pg.wait_for_timeout(350)
            info = pg.evaluate(
                "() => { const el = document.getElementById('newsletter'); const r = el?.getBoundingClientRect(); return { hash: location.hash, menu: !!document.querySelector('.mobile-menu'), top: r ? Math.round(r.top) : null, scrollY: Math.round(window.scrollY), overflow: document.body.style.overflow }; }"
            )
            ok = info["hash"] == "#newsletter" and not info["menu"] and -120 < (info["top"] if info["top"] is not None else 9999) < 340 and info["scrollY"] > 500
            return R(ok, info)

        r.check(g, "移动菜单 Join the hive：关闭菜单、回到首页并滚动到 #newsletter", mobile_menu_join, "#newsletter 进入视口")

        def mobile_close_btn():
            pg.locator(".burger").click()
            pg.wait_for_selector(".mobile-menu")
            pg.wait_for_timeout(160)
            pg.locator('.mobile-menu button[aria-label="Close menu"]').click()
            wait_js(pg, "() => !document.querySelector('.mobile-menu')", timeout=3000)
            pg.wait_for_timeout(120)
            info = pg.evaluate("() => ({ menu: !!document.querySelector('.mobile-menu'), overflow: document.body.style.overflow })")
            return R(not info["menu"] and info["overflow"] != "hidden", info)

        r.check(g, "移动菜单关闭按钮可用并恢复 body 滚动", mobile_close_btn, "菜单关闭、overflow 恢复")
        r.diag_check(g, "G-mobile-menu 会话", d)


# --------------------------------------------------------------------------
# GROUP D — 搜索面板
# --------------------------------------------------------------------------

def group_D(r):
    g = "D"
    r.start_group(g, "搜索面板（打开方式、防抖结果、键盘/点击导航、空态、焦点陷阱、移动端）")
    expected_pen = api_posts(BASE, q="Penacony", limit=5, sort="latest")["items"]
    expected_pen_slugs = [p["slug"] for p in expected_pen]
    expected_gray = api_posts(BASE, q="Gray Raven", limit=5, sort="latest")["items"]
    expected_gray_slugs = [p["slug"] for p in expected_gray]

    with r.session("D-search-desktop", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        search_reqs = []

        def on_req(req):
            if "/api/posts?" in req.url and "q=" in req.url:
                try:
                    q = urllib.parse.parse_qs(urllib.parse.urlparse(req.url).query).get("q", [""])[0]
                except Exception:  # noqa: BLE001
                    q = ""
                search_reqs.append(q)

        pg.on("request", on_req)
        s.goto("/")
        wait_ready(pg, "home")

        def open_button():
            pg.locator(".search-trigger").click()
            pg.wait_for_selector(".search-panel__input", timeout=4000)
            pg.wait_for_timeout(120)
            info = pg.evaluate(
                """() => {
                    const panel = document.querySelector('.search-panel');
                    return {
                        role: panel?.getAttribute('role'),
                        modal: panel?.getAttribute('aria-modal'),
                        label: panel?.getAttribute('aria-label'),
                        focused: document.activeElement?.className || '',
                        overflow: document.body.style.overflow,
                        overlay: !!document.querySelector('.search-overlay'),
                        placeholder: document.querySelector('.search-panel__input')?.getAttribute('placeholder'),
                    };
                }"""
            )
            ok = (
                info["role"] == "dialog"
                and info["modal"] == "true"
                and info["label"] == "Search dispatches"
                and "search-panel__input" in info["focused"]
                and info["overflow"] == "hidden"
                and info["overlay"]
            )
            return R(ok, info)

        r.check(g, "点击 header 搜索按钮打开面板：role=dialog aria-modal=true、输入框自动聚焦、body 滚动锁定", open_button, "dialog + 焦点在输入框 + overflow=hidden")

        def esc_close():
            pg.keyboard.press("Escape")
            wait_js(pg, "() => !document.querySelector('.search-panel')", timeout=3000, desc="Esc 关闭搜索")
            pg.wait_for_timeout(160)
            info = pg.evaluate(
                "() => ({ panel: !!document.querySelector('.search-panel'), overflow: document.body.style.overflow, focus: (document.activeElement?.className || '').toString() })"
            )
            return R(not info["panel"] and info["overflow"] != "hidden" and "search-trigger" in info["focus"], info)

        r.check(g, "Esc 关闭搜索面板、滚动恢复、焦点回到搜索按钮", esc_close, "面板关闭、焦点恢复")

        def ctrl_k_and_slash():
            pg.keyboard.press("Control+k")
            pg.wait_for_selector(".search-panel__input", timeout=3000)
            a = pg.evaluate("() => document.activeElement?.className || ''")
            pg.keyboard.press("Escape")
            wait_js(pg, "() => !document.querySelector('.search-panel')", timeout=3000)
            pg.wait_for_timeout(150)
            pg.keyboard.press("/")
            pg.wait_for_selector(".search-panel__input", timeout=3000)
            b = pg.evaluate("() => document.activeElement?.className || ''")
            pg.keyboard.press("Escape")
            wait_js(pg, "() => !document.querySelector('.search-panel')", timeout=3000)
            pg.wait_for_timeout(120)
            # Cmd+K（macOS 等价路径 metaKey）
            pg.evaluate("() => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', metaKey: true, bubbles: true, cancelable: true }))")
            pg.wait_for_selector(".search-panel__input", timeout=3000)
            c = pg.evaluate("() => document.activeElement?.className || ''")
            pg.keyboard.press("Escape")
            wait_js(pg, "() => !document.querySelector('.search-panel')", timeout=3000)
            pg.wait_for_timeout(120)
            # 输入框内输入 "/" 不触发全局快捷键，也不应重复打开
            return R(
                "search-panel__input" in a and "search-panel__input" in b and "search-panel__input" in c,
                {"ctrlKFocus": a, "slashFocus": b, "metaKFocus": c},
            )

        r.check(g, "Ctrl+K、Cmd+K 与 / 快捷键均可打开搜索面板并聚焦输入框", ctrl_k_and_slash, "三种快捷键均聚焦 .search-panel__input")

        def typing_in_input_keeps_slash():
            # 确保搜索面板处于打开状态，再在输入框里打 "/"（只应作为普通字符输入）
            if pg.locator(".search-panel").count() == 0:
                pg.locator(".search-trigger").click()
                pg.wait_for_selector(".search-panel__input", timeout=4000)
            pg.keyboard.type("/")
            val = pg.input_value(".search-panel__input")
            pg.locator(".search-panel__clear").click()
            pg.keyboard.press("Escape")
            wait_js(pg, "() => !document.querySelector('.search-panel')", timeout=3000)
            pg.wait_for_timeout(140)
            # 在 newsletter 输入框里输入 "/" 不打开面板
            pg.locator('#newsletter .newsletter-form__input').click()
            pg.keyboard.type("/")
            overlay_open = pg.locator(".search-panel").count()
            email_val = pg.input_value('#newsletter .newsletter-form__input')
            pg.locator('#newsletter .newsletter-form__input').fill("")
            return R(val == "/" and overlay_open == 0 and email_val == "/", {"inSearch": val, "overlayInEmail": overlay_open, "emailVal": email_val})

        r.check(g, "在输入框内输入 / 不会误触搜索快捷键", typing_in_input_keeps_slash, "输入值为 /，无额外搜索面板")

        def live_results():
            pg.evaluate("() => window.scrollTo(0, 0)")
            pg.wait_for_timeout(160)
            pg.locator(".search-trigger").click()
            pg.wait_for_selector(".search-panel__input")
            search_reqs.clear()
            pg.keyboard.type("Penacony", delay=25)
            wait_js(
                pg,
                "(n) => document.querySelectorAll('button.search-result').length === n && document.querySelectorAll('.search-result__title').length === n",
                arg=len(expected_pen_slugs),
                timeout=6000,
                desc="搜索 Penacony 返回结果",
            )
            pg.wait_for_timeout(400)
            info = pg.evaluate(
                """() => {
                    const items = Array.from(document.querySelectorAll('button.search-result'));
                    return {
                        count: items.length,
                        titles: items.map(b => (b.querySelector('.search-result__title')?.textContent || '').trim()),
                        hrefs: items.map(b => b.querySelector('.game-pill')?.textContent?.trim()),
                        thumbs: items.map(b => { const i = b.querySelector('img'); return i ? { src: i.getAttribute('src'), nw: i.naturalWidth } : null; }),
                        roles: items.map(b => b.getAttribute('role')),
                        all: (document.querySelector('.search-all')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    };
                }"""
            )
            title_ok = all(expected_pen[i]["title"] in info["titles"][i] for i in range(min(len(expected_pen), len(info["titles"]))))
            thumbs_ok = all(t and t["nw"] > 0 and t["src"] == expected_pen[i]["cover"] for i, t in enumerate(info["thumbs"]) if i < len(expected_pen))
            pen_reqs = [q for q in search_reqs if q == "Penacony"]
            ok = (
                info["count"] == len(expected_pen_slugs)
                and title_ok
                and thumbs_ok
                and info["roles"] == ["option"] * len(expected_pen_slugs)
                and len(pen_reqs) == 1
                and "Penacony" in info["all"]
            )
            r.shot(pg, "desktop-1440-search.png", settle_ms=150)
            return R(ok, {"count": info["count"], "titles": info["titles"], "thumbs": info["thumbs"], "debouncedRequests": len(pen_reqs), "games": info["hrefs"]})

        r.check(g, "输入 Penacony：防抖后只发 1 次请求，实时结果与 API 一致（含缩略图/标题/游戏标签/role=option）", live_results, f"{len(expected_pen_slugs)} 条结果，缩略图 naturalWidth>0")

        def arrow_enter():
            pg.keyboard.press("ArrowDown")
            pg.wait_for_timeout(80)
            active = pg.evaluate(
                """() => {
                    const input = document.querySelector('.search-panel__input');
                    const sel = document.querySelectorAll('button.search-result[aria-selected="true"]');
                    return { desc: input?.getAttribute('aria-activedescendant'), selected: sel.length, id: sel[0]?.id, cls: sel[0]?.className };
                }"""
            )
            pg.keyboard.press("Enter")
            pg.wait_for_selector(".article-title", timeout=10000)
            pg.wait_for_timeout(100)
            info = {"active": active, "path": urllib.parse.urlparse(pg.url).path, "panel": pg.locator(".search-panel").count()}
            ok = (
                active["desc"] == "search-opt-0"
                and active["selected"] == 1
                and info["path"] == f"/journal/{expected_pen_slugs[0]}"
                and info["panel"] == 0
            )
            return R(ok, info)

        r.check(g, "键盘 ArrowDown 激活第一条结果 + Enter 跳转至对应文章并关闭面板", arrow_enter, f"/journal/{expected_pen_slugs[0]}")

        def click_result():
            pg.keyboard.press("Control+k")
            pg.wait_for_selector(".search-panel__input")
            pg.keyboard.type("Gray Raven", delay=18)
            wait_js(pg, "(n) => document.querySelectorAll('button.search-result').length === n", arg=len(expected_gray_slugs), timeout=6000, desc="Gray Raven 结果数")
            pg.wait_for_timeout(150)
            titles = pg.locator("button.search-result .search-result__title").all_text_contents()
            pg.locator("button.search-result").first.click()
            pg.wait_for_selector(".article-title", timeout=10000)
            wait_js(pg, "() => !!document.querySelector('.article-title') && !document.querySelector('.article-skeleton')", timeout=8000)
            pg.wait_for_timeout(120)
            path = urllib.parse.urlparse(pg.url).path
            h1 = norm_ws(pg.locator(".article-title").text_content() or "")
            ok = path == f"/journal/{expected_gray_slugs[0]}" and expected_gray[0]["title"][:30] in h1 and pg.locator(".search-panel").count() == 0
            return R(ok, {"path": path, "h1": h1[:60], "resultTitles": [t.strip()[:40] for t in titles], "expectedFirst": expected_gray_slugs[0]})

        r.check(g, "点击搜索结果跳转到对应文章（Gray Raven 首条）", click_result, "导航到 /journal/" + expected_gray_slugs[0])

        def empty_state():
            pg.locator(".search-trigger").click()
            pg.wait_for_selector(".search-panel__input")
            pg.keyboard.type("zzzzzz")
            pg.wait_for_selector(".search-empty", timeout=6000)
            pg.wait_for_timeout(100)
            info = pg.evaluate(
                """() => ({
                    title: (document.querySelector('.search-empty__title')?.textContent || '').trim(),
                    text: (document.querySelector('.search-empty__text')?.textContent || '').trim(),
                    results: document.querySelectorAll('button.search-result').length,
                    all: (document.querySelector('.search-all')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                })"""
            )
            # 点击遮罩关闭
            pg.mouse.click(6, 6)
            wait_js(pg, "() => !document.querySelector('.search-panel')", timeout=3000, desc="点击遮罩关闭搜索")
            pg.wait_for_timeout(150)
            after = pg.evaluate("() => ({ panel: !!document.querySelector('.search-panel'), overflow: document.body.style.overflow })")
            ok = (
                "No dispatches match" in info["title"]
                and "zzzzzz" in info["title"]
                and info["results"] == 0
                and "Search the journal for" in info["all"]
                and not after["panel"]
                and after["overflow"] != "hidden"
            )
            return R(ok, {"empty": info, "afterBackdrop": after})

        r.check(g, "无结果空状态（No dispatches match + 仍可搜索完整期刊）且点击遮罩关闭", empty_state, "空态文案完整，遮罩点击关闭")

        def close_btn_and_tab():
            pg.locator(".search-trigger").click()
            pg.wait_for_selector(".search-panel__input")
            pg.keyboard.type("Penacony")
            wait_js(pg, "(n) => document.querySelectorAll('button.search-result').length === n", arg=len(expected_pen_slugs), timeout=6000)
            inside = []
            for _ in range(8):
                pg.keyboard.press("Tab")
                inside.append(pg.evaluate("() => !!document.activeElement?.closest('.search-panel')"))
            # 桌面端关闭按钮有意隐藏（仅小屏显示）；用 Esc 关闭
            close_visible = pg.locator(".search-panel__close").is_visible()
            pg.keyboard.press("Escape")
            wait_js(pg, "() => !document.querySelector('.search-panel')", timeout=3000)
            pg.wait_for_timeout(120)
            overflow = pg.evaluate("() => document.body.style.overflow")
            # 关闭后可正常滚动
            pg.evaluate("() => window.scrollTo(0, 420)")
            pg.wait_for_timeout(120)
            scrollable = pg.evaluate("() => window.scrollY > 200")
            pg.evaluate("() => window.scrollTo(0, 0)")
            ok = all(inside) and overflow != "hidden" and scrollable and not close_visible
            return R(ok, {"tabStops": inside, "overflow": overflow, "scrollableAfterClose": scrollable, "desktopCloseBtnVisible": close_visible})

        r.check(g, "搜索面板 Tab 焦点陷阱（8 次都在 panel 内）、Esc 关闭后页面可滚动（桌面关闭按钮隐藏）", close_btn_and_tab, "焦点不逃逸，关闭后滚动恢复")
        r.diag_check(g, "D-search-desktop 会话", d)

    with r.session("D-search-mobile", viewport=(390, 844), has_touch=True, is_mobile=True) as s:
        pg, d = s.page, s.diag
        s.goto("/")
        wait_ready(pg, "home")

        def mobile_search():
            pg.locator(".search-trigger").click()
            pg.wait_for_selector(".search-panel__input", timeout=4000)
            pg.wait_for_timeout(150)
            rect = pg.evaluate(
                """() => { const p = document.querySelector('.search-panel').getBoundingClientRect(); const i = document.querySelector('.search-panel__input').getBoundingClientRect(); return { panel: {top: Math.round(p.top), left: Math.round(p.left), right: Math.round(p.right), bottom: Math.round(p.bottom), width: Math.round(p.width)}, input: {height: Math.round(i.height), fontSize: getComputedStyle(document.querySelector('.search-panel__input')).fontSize} }; }"""
            )
            pg.keyboard.type("Penacony")
            wait_js(pg, "(n) => document.querySelectorAll('button.search-result').length === n", arg=len(expected_pen_slugs), timeout=6000, desc="移动端搜索结果")
            pg.wait_for_timeout(180)
            info = pg.evaluate(
                """() => {
                    const items = Array.from(document.querySelectorAll('button.search-result'));
                    const r = items[0]?.getBoundingClientRect();
                    const img = items[0]?.querySelector('img');
                    return { count: items.length, firstTitle: (items[0]?.querySelector('.search-result__title')?.textContent || '').trim(), firstRect: r ? {left: Math.round(r.left), right: Math.round(r.right), height: Math.round(r.height)} : null, thumbNw: img?.naturalWidth || 0 };
                }"""
            )
            r.shot(pg, "mobile-390-search.png", settle_ms=120)
            pg.locator("button.search-result").first.tap()
            pg.wait_for_selector(".article-title", timeout=10000)
            wait_js(pg, "() => !document.querySelector('.article-skeleton')", timeout=8000)
            pg.wait_for_timeout(120)
            path = urllib.parse.urlparse(pg.url).path
            panel = pg.locator(".search-panel").count()
            ok = (
                rect["panel"]["top"] >= 0
                and rect["panel"]["left"] >= 0
                and rect["panel"]["right"] <= 390
                and rect["panel"]["bottom"] <= 844
                and rect["input"]["height"] >= 40
                and float(rect["input"]["fontSize"].replace("px", "")) >= 16
                and info["count"] == len(expected_pen_slugs)
                and expected_pen[0]["title"][:25] in info["firstTitle"]
                and info["firstRect"] and info["firstRect"]["right"] <= 390 and info["firstRect"]["height"] >= 44
                and info["thumbNw"] > 0
                and path == f"/journal/{expected_pen_slugs[0]}"
                and panel == 0
            )
            return R(ok, {"panelRect": rect, "result": info, "path": path})

        r.check(g, "移动端（390）搜索：面板不超出视口、结果缩略图加载、点按结果进入文章", mobile_search, "/journal/" + expected_pen_slugs[0])

        def mobile_close():
            pg.locator(".search-trigger").click()
            pg.wait_for_selector(".search-panel__input")
            pg.keyboard.type("zzzzzz")
            pg.wait_for_selector(".search-empty", timeout=6000)
            pg.locator(".search-panel__close").tap()
            wait_js(pg, "() => !document.querySelector('.search-panel')", timeout=3000)
            pg.wait_for_timeout(150)
            info = pg.evaluate("() => ({ panel: !!document.querySelector('.search-panel'), overflow: document.body.style.overflow })")
            return R(not info["panel"] and info["overflow"] != "hidden", info)

        r.check(g, "移动端搜索空态 + 关闭按钮：面板关闭且滚动恢复", mobile_close, "面板关闭、overflow 恢复")
        r.diag_check(g, "D-search-mobile 会话", d)


# --------------------------------------------------------------------------
# GROUP H — 首页
# --------------------------------------------------------------------------

def group_H(r):
    g = "H"
    r.start_group(g, "首页（hero、Hive Buzz、Worlds、Dispatches 过滤、interlude、Wall、newsletter、图片懒加载、移动端）")
    latest_home = api_posts(BASE, sort="latest", limit=9)["items"]
    hero_post = next((p for p in latest_home if p["featured"]), latest_home[0])
    popular4 = api_posts(BASE, sort="popular", limit=4)["items"]
    games_api = {x["id"]: x for x in itv(BASE, "/api/games")[1]}
    expected_bento = [p["slug"] for p in latest_home if p["slug"] != hero_post["slug"]][:7]
    pgr_posts = [p for p in api_posts(BASE, game="pgr", sort="latest", limit=8)["items"] if p["slug"] != hero_post["slug"]]
    featured = api_gallery(BASE, featured="true")["items"][:6]

    with r.session("H-home-desktop", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        s.goto("/")
        wait_ready(pg, "home")

        def hero_check():
            info = pg.evaluate(
                """() => {
                    const img = document.querySelector('.hero-card__media img');
                    const card = document.querySelector('.hero-card');
                    const content = document.querySelector('.hero-card__content');
                    const cr = card.getBoundingClientRect();
                    const nr = content.getBoundingClientRect();
                    return {
                        h1: (document.querySelector('.hero-card__title')?.textContent || '').trim(),
                        h1Count: document.querySelectorAll('h1').length,
                        kicker: (document.querySelector('.hero-card__kicker')?.textContent || '').trim(),
                        excerpt: (document.querySelector('.hero-card__excerpt')?.textContent || '').trim(),
                        author: (document.querySelector('.hero-card__author')?.textContent || '').trim(),
                        meta: (document.querySelector('.hero-card__meta')?.textContent || '').trim(),
                        cta: (document.querySelector('.hero-card__cta')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                        href: document.querySelector('.hero-card__title a')?.getAttribute('href'),
                        src: img?.getAttribute('src'),
                        nw: img?.naturalWidth || 0,
                        loading: img?.loading,
                        fp: img?.getAttribute('fetchpriority'),
                        pill: (document.querySelector('.hero-card .game-pill')?.textContent || '').trim(),
                        contentInside: nr.bottom <= cr.bottom + 2 && nr.left >= cr.left - 1 && nr.right <= cr.right + 1 && nr.top >= cr.top - 1,
                        cardH: Math.round(cr.height),
                    };
                }"""
            )
            ok = (
                info["h1"] == hero_post["title"]
                and info["h1Count"] == 1
                and info["kicker"] == "Cover Story"
                and len(info["excerpt"]) > 40
                and info["author"] == hero_post["author"]
                and "8 min read" in info["meta"]
                and "Read the story" in info["cta"]
                and info["href"] == f"/journal/{hero_post['slug']}"
                and info["src"] == "/images/gallery/pgr-cover.jpg"
                and info["nw"] > 0
                and info["loading"] == "eager"
                and info["fp"] == "high"
                and info["pill"] == "PGR"
                and info["contentInside"]
            )
            return R(ok, info)

        r.check(g, "Hero 封面故事：pgr-cover.jpg 真实加载、标题/Cover Story/作者/CTA/游戏 pill 正确且内容未裁切", hero_check, "hero = " + hero_post["slug"])

        r.shot(pg, "desktop-1440-home-top.png", settle_ms=300)

        def hero_nav():
            pg.locator(".hero-card__title a").click()
            pg.wait_for_selector(".article-title", timeout=10000)
            path = urllib.parse.urlparse(pg.url).path
            h1 = norm_ws(pg.locator(".article-title").text_content() or "")
            pg.go_back()
            wait_ready(pg, "home")
            # 真实点击 CTA 区域（由 .hero-card__link::after 铺满整卡承接）
            cta = pg.locator(".hero-card__cta")
            cta.scroll_into_view_if_needed()
            pg.wait_for_timeout(150)
            box = cta.bounding_box()
            pg.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            pg.wait_for_selector(".article-title", timeout=10000)
            path2 = urllib.parse.urlparse(pg.url).path
            pg.go_back()
            wait_ready(pg, "home")
            return R(path == f"/journal/{hero_post['slug']}" and h1 == hero_post["title"] and path2 == f"/journal/{hero_post['slug']}", {"titleClickPath": path, "ctaClickPath": path2, "h1": h1[:60]})

        r.check(g, "点击 Hero 标题与 Read the story CTA 区域均进入对应封面文章并可返回首页", hero_nav, f"/journal/{hero_post['slug']}")

        def buzz_check():
            info = pg.evaluate(
                """() => {
                    const items = Array.from(document.querySelectorAll('.buzz__list > li'));
                    return {
                        heading: (document.querySelector('.buzz__title')?.textContent || '').trim(),
                        count: items.length,
                        nums: items.map(li => (li.querySelector('.post-card__num')?.textContent || '').trim()),
                        hrefs: items.map(li => li.querySelector('a.post-card__link')?.getAttribute('href')),
                        titles: items.map(li => (li.querySelector('.post-card__title')?.textContent || '').trim()),
                        thumbs: items.map(li => { const i = li.querySelector('img'); return i ? { src: i.getAttribute('src'), nw: i.naturalWidth } : null; }),
                    };
                }"""
            )
            exp_hrefs = [f"/journal/{p['slug']}" for p in popular4]
            ok = (
                info["heading"] == "The Hive Buzz"
                and info["count"] == 4
                and info["nums"] == ["01", "02", "03", "04"]
                and info["hrefs"] == exp_hrefs
                and all(t and t["nw"] > 0 for t in info["thumbs"])
            )
            return R(ok, {"count": info["count"], "nums": info["nums"], "hrefs": info["hrefs"], "thumbsLoaded": [t["nw"] if t else 0 for t in info["thumbs"]]})

        r.check(g, "The Hive Buzz：4 条编号 01–04，顺序与 popular API 一致（按 likes 降序），缩略图加载", buzz_check, "4 条，顺序 = API popular")

        def worlds_check():
            info = pg.evaluate(
                """() => Array.from(document.querySelectorAll('.worlds .world-tile')).map(a => ({
                    href: a.getAttribute('href'),
                    short: (a.querySelector('.world-tile__name')?.textContent || '').trim(),
                    count: (a.querySelector('.world-tile__count')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    full: (a.querySelector('.world-tile__full')?.textContent || '').trim(),
                    img: a.querySelector('img')?.getAttribute('src'),
                    nw: a.querySelector('img')?.naturalWidth || 0,
                }))"""
            )
            exp_counts = {gid: f"{games_api[gid]['postCount']} dispatches" for gid in EXPECTED_GAMES}
            ok = (
                len(info) == 5
                and [x["href"] for x in info] == [f"/journal?game={gid}" for gid in EXPECTED_GAMES]
                and [x["short"] for x in info] == [GAME_SHORT[gid] for gid in EXPECTED_GAMES]
                and all(exp_counts[gid] in info[i]["count"] for i, gid in enumerate(EXPECTED_GAMES))
                and all(x["nw"] > 0 for x in info)
            )
            return R(ok, info)

        r.check(g, "Worlds 5 个瓷砖：游戏顺序/简称/真实封面/动态 postCount（3/3/2/2/2）与 /journal?game= 链接正确", worlds_check, "5 tiles 含 postCount")

        def worlds_click():
            pg.locator('.worlds .world-tile[href="/journal?game=pgr"]').click()
            pg.wait_for_selector(".journal-page", timeout=8000)
            wait_js(pg, "() => document.querySelectorAll('.journal-grid .post-card').length === 3", timeout=8000, desc="PGR 过滤 3 篇")
            pg.wait_for_timeout(120)
            info = pg.evaluate(
                """() => ({
                    url: location.pathname + location.search,
                    pressed: (document.querySelector('.journal-toolbar .chip[aria-pressed="true"]')?.textContent || '').trim(),
                    pills: Array.from(document.querySelectorAll('.journal-grid .post-card .game-pill')).map(x => x.textContent.trim()),
                    hrefs: Array.from(document.querySelectorAll('.journal-grid .post-card__link')).map(a => a.getAttribute('href')),
                })"""
            )
            ok = info["url"] == "/journal?game=pgr" and info["pressed"] == "PGR" and info["pills"] == ["PGR"] * 3
            s.goto("/")
            wait_ready(pg, "home")
            return R(ok, info)

        r.check(g, "点击 PGR 瓷砖 → /journal?game=pgr，预选 PGR chip 且 3 篇全为 PGR", worlds_click, "/journal?game=pgr + 3 PGR")

        def dispatches_check():
            info = pg.evaluate(
                """() => {
                    const cards = Array.from(document.querySelectorAll('.dispatches .bento .post-card'));
                    return {
                        count: cards.length,
                        hrefs: cards.map(c => c.querySelector('.post-card__link')?.getAttribute('href')),
                        hasWide: !!cards[0]?.classList.contains('post-card--wide'),
                        hasExcerpt: cards.every(c => (c.querySelector('.post-card__excerpt')?.textContent || '').trim().length > 20),
                        promo: document.querySelector('.bento__promo')?.getAttribute('href'),
                        promoText: (document.querySelector('.bento__promo')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    };
                }"""
            )
            exp = [f"/journal/{slug}" for slug in expected_bento]
            ok = (
                info["count"] >= 6
                and info["count"] == 7
                and info["hrefs"] == exp
                and info["hasWide"]
                and info["hasExcerpt"]
                and info["promo"] == "/journal"
                and "Open the full journal" in info["promoText"]
            )
            return R(ok, {"count": info["count"], "hrefs": info["hrefs"][:3], "promo": info["promo"]})

        r.check(g, "Latest Dispatches：7 张卡片（≥6）首卡 wide 横跨、链接与 API 最新列表一致、含完整 Journal 入口", dispatches_check, "7 卡片 + bento promo")

        def dispatch_chip_filter():
            pg.locator(".dispatches__chips .chip", has_text="PGR").click()
            wait_js(
                pg,
                "(slugs) => { const cards = Array.from(document.querySelectorAll('.dispatches .bento .post-card')); const hrefs = cards.map(c => c.querySelector('.post-card__link')?.getAttribute('href')); return JSON.stringify(hrefs) === JSON.stringify(slugs.map(s => '/journal/' + s)); }",
                arg=[p["slug"] for p in pgr_posts],
                timeout=8000,
                desc="首页 Dispatches PGR 过滤",
            )
            pg.wait_for_timeout(120)
            info = pg.evaluate(
                """() => ({
                    count: document.querySelectorAll('.dispatches .bento .post-card').length,
                    hrefs: Array.from(document.querySelectorAll('.dispatches .bento .post-card__link')).map(a => a.getAttribute('href')),
                    pills: Array.from(document.querySelectorAll('.dispatches .bento .post-card .game-pill')).map(x => x.textContent.trim()),
                    pressed: Array.from(document.querySelectorAll('.dispatches__chips .chip[aria-pressed="true"]')).map(x => x.textContent.trim()),
                })"""
            )
            ok = info["count"] == len(pgr_posts) and all(h.startswith("/journal/") for h in info["hrefs"]) and info["pills"] == ["PGR"] * len(pgr_posts) and info["pressed"] == ["PGR"]
            # 切回 All
            pg.locator(".dispatches__chips .chip", has_text="All").click()
            wait_js(pg, "() => document.querySelectorAll('.dispatches .bento .post-card').length === 7", timeout=8000, desc="切回 All")
            after = pg.evaluate("() => ({ count: document.querySelectorAll('.dispatches .bento .post-card').length, pressed: Array.from(document.querySelectorAll('.dispatches__chips .chip[aria-pressed=\"true\"]')).map(x => x.textContent.trim()) })")
            return R(ok and after["count"] == 7 and after["pressed"] == ["All"], {"filtered": info, "afterAll": after})

        r.check(g, "首页 Dispatches chip 过滤 PGR：只剩 PGR 文章（2 篇，hero 已占 1 篇）；All 恢复 7 张", dispatch_chip_filter, "全部卡片为 PGR，切回 All 恢复")

        def dispatch_card_nav():
            pg.locator(".dispatches .bento .post-card__link").first.click()
            pg.wait_for_selector(".article-title", timeout=10000)
            path = urllib.parse.urlparse(pg.url).path
            pg.go_back()
            wait_ready(pg, "home")
            return R(path == f"/journal/{expected_bento[0]}", {"path": path})

        r.check(g, "点击 Dispatches 卡片进入对应文章并返回", dispatch_card_nav, f"/journal/{expected_bento[0]}")

        def promo_nav():
            pg.locator(".bento__promo").click()
            pg.wait_for_selector(".journal-page", timeout=8000)
            wait_ready(pg, "journal")
            path = urllib.parse.urlparse(pg.url).path
            s.goto("/")
            wait_ready(pg, "home")
            return R(path == "/journal", {"path": path})

        r.check(g, "Open the full journal 入口跳转 /journal", promo_nav, "/journal")

        def interlude_check():
            pg.locator(".interlude").scroll_into_view_if_needed()
            pg.wait_for_timeout(400)
            info = pg.evaluate(
                """() => {
                    const sec = document.querySelector('.interlude');
                    const quote = document.querySelector('.interlude__quote');
                    const byline = document.querySelector('.interlude__byline');
                    const srect = sec.getBoundingClientRect();
                    const qrect = quote.getBoundingClientRect();
                    const cs = getComputedStyle(quote);
                    const parse = (c) => (c.match(/[\\d.]+/g) || [0,0,0]).slice(0,3).map(Number);
                    const bg = parse(getComputedStyle(sec).backgroundColor);
                    const fg = parse(cs.color);
                    const lum = (rgb) => { const [r,g,b] = rgb.map(v => { v = v/255; return v <= 0.03928 ? v/12.92 : Math.pow((v+0.055)/1.055, 2.4); }); return 0.2126*r + 0.7152*g + 0.0722*b; };
                    const bgImg = document.querySelector('.interlude__bg img');
                    return {
                        quote: (quote.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 90),
                        byline: (byline.textContent || '').replace(/\\s+/g, ' ').trim(),
                        visible: srect.top < window.innerHeight && srect.bottom > 0 && qrect.height > 10 && qrect.top < window.innerHeight && qrect.bottom > 0,
                        fg: cs.color, opacity: cs.opacity, fontSize: cs.fontSize,
                        bgLum: Math.round(lum(bg) * 1000) / 1000,
                        fgLum: Math.round(lum(fg) * 1000) / 1000,
                        bgImg: bgImg ? { src: bgImg.getAttribute('src'), nw: bgImg.naturalWidth } : null,
                        scrollY: Math.round(window.scrollY),
                    };
                }"""
            )
            ok = (
                info["visible"]
                and len(info["quote"]) > 40
                and "Issue 07" in info["byline"]
                and info["opacity"] == "1"
                and info["fgLum"] > 0.5
                and info["bgLum"] < 0.15
                and float(info["fontSize"].replace("px", "")) >= 18
            )
            return R(ok, info)

        r.check(g, "深色 interlude：背景深色 + 文字浅色且不透明、引言/署名/Issue 07 可见（对比可读）", interlude_check, "可见、浅字深底、opacity=1")

        def wall_strip_check():
            info = pg.evaluate(
                """() => Array.from(document.querySelectorAll('.wall-strip__item')).map(a => ({
                    href: a.getAttribute('href'),
                    label: a.getAttribute('aria-label'),
                    img: a.querySelector('img')?.getAttribute('src'),
                    nw: a.querySelector('img')?.naturalWidth || 0,
                    fallback: !!a.querySelector('.smart-img--fallback'),
                }))"""
            )
            exp_hrefs = [f"/gallery?image={it['id']}" for it in featured]
            ok = len(info) == 6 and [x["href"] for x in info] == exp_hrefs and all(x["nw"] > 0 and not x["fallback"] for x in info)
            return R(ok, [{"href": x["href"], "src": x["img"], "nw": x["nw"], "fallback": x["fallback"]} for x in info])

        r.check(g, "The Wall strip：6 张 featured 真实图片加载成功（无 fallback/破图），链接 /gallery?image=<id> 正确", wall_strip_check, "6 张真实图片，对应 6 个 featured id")

        def newsletter_flow():
            pg.locator("#newsletter").scroll_into_view_if_needed()
            pg.wait_for_timeout(400)
            form = pg.locator("#newsletter form.newsletter-form")
            out = {}
            # 空邮箱
            form.locator('button[type="submit"]').click()
            pg.wait_for_selector("#newsletter .form-msg--error", timeout=3000)
            out["emptyMsg"] = norm_ws(pg.locator("#newsletter .form-msg--error").first.text_content() or "")
            # 非法邮箱
            form.locator('input[type="email"]').fill("not-an-email")
            form.locator('button[type="submit"]').click()
            wait_js(pg, "() => (document.querySelector('#newsletter .form-msg--error')?.textContent || '').includes('does not look right')", timeout=3000)
            out["invalidAria"] = form.locator('input[type="email"]').get_attribute("aria-invalid")
            out["invalidMsg"] = norm_ws(pg.locator("#newsletter .form-msg--error").first.text_content() or "")
            st0, cnt0 = itv(BASE, "/api/subscribers/count")
            out["countAfterInvalid"] = cnt0
            # 合法邮箱
            form.locator('input[type="email"]').fill(r.newsletter_email)
            form.locator('button[type="submit"]').click()
            wait_js(pg, "() => (document.querySelector('#newsletter .form-msg--ok')?.textContent || '').includes('You are in the hive')", timeout=5000)
            out["okMsg"] = norm_ws(pg.locator("#newsletter .form-msg--ok").first.text_content() or "")
            st1, cnt1 = itv(BASE, "/api/subscribers/count")
            out["countAfterValid"] = cnt1
            out["inputCleared"] = form.locator('input[type="email"]').input_value() == ""
            # 重复邮箱
            form.locator('input[type="email"]').fill(r.newsletter_email.upper())
            form.locator('button[type="submit"]').click()
            wait_js(pg, "() => (document.querySelector('#newsletter .form-msg--ok')?.textContent || '').includes('already part of the hive')", timeout=5000)
            out["dupMsg"] = norm_ws(pg.locator("#newsletter .form-msg--ok").first.text_content() or "")
            st2, cnt2 = itv(BASE, "/api/subscribers/count")
            out["countAfterDuplicate"] = cnt2
            ok = (
                "Please enter your email" in out["emptyMsg"]
                and out["invalidAria"] == "true"
                and "does not look right" in out["invalidMsg"]
                and cnt0.get("count") == 0
                and "You are in the hive" in out["okMsg"]
                and cnt1.get("count") == 1
                and out["inputCleared"]
                and "already part of the hive" in out["dupMsg"]
                and cnt2.get("count") == 1
            )
            return R(ok, out)

        r.check(g, "Newsletter：空/非法邮箱错误提示且无副作用；合法邮箱成功入列（count=1）；重复邮箱（大写）优雅成功且不重复计数", newsletter_flow, "错误/成功/重复三态正确")

        def content_sanity():
            text = pg.evaluate("() => document.body.innerText")
            low = text.lower()
            return R("lorem ipsum" not in low and "undefined" not in low and "null" not in low.split(), {"hasLorem": "lorem ipsum" in low, "hasUndefined": "undefined" in low, "length": len(text)})

        r.check(g, "首页无占位/异常文案（无 lorem ipsum、undefined）", content_sanity, "无占位文案")

        def lazy_images():
            st = ensure_all_images(pg)
            scroll_to_top(pg)
            pg.wait_for_timeout(220)
            r.shot(pg, "desktop-1440-home-full.png", full_page=True, settle_ms=250)
            ok = (
                st["total"] >= 20
                and st["loaded"] == st["total"]
                and not st["broken"]
                and not st["incomplete"]
                and st["fallbackCount"] == 0
                and not st["visibleBroken"]
            )
            return R(ok, {k: st[k] for k in ("total", "loaded", "broken", "incomplete", "fallbackCount", "visibleBroken")})

        r.check(g, "首页分步滚动后所有懒加载图片完成解码：loaded=total、无破图、无残留 .smart-img--fallback", lazy_images, "全部图片加载成功")
        r.diag_check(g, "H-home-desktop 会话", d)

    with r.session("H-home-mobile", viewport=(390, 844), has_touch=True, is_mobile=True) as s:
        pg, d = s.page, s.diag
        s.goto("/")
        wait_ready(pg, "home")

        def mobile_hero():
            info = pg.evaluate(
                """() => {
                    const card = document.querySelector('.hero-card');
                    const content = document.querySelector('.hero-card__content');
                    const title = document.querySelector('.hero-card__title');
                    const meta = document.querySelector('.hero-card__meta');
                    const img = document.querySelector('.hero-card__media img');
                    const cr = card.getBoundingClientRect();
                    const nr = content.getBoundingClientRect();
                    const tr = title.getBoundingClientRect();
                    const mr = meta.getBoundingClientRect();
                    const buzz = document.querySelector('.buzz').getBoundingClientRect();
                    const overflow = (el) => el.scrollWidth > el.clientWidth + 1;
                    return {
                        vw: document.documentElement.clientWidth,
                        sw: document.documentElement.scrollWidth,
                        card: { top: Math.round(cr.top), bottom: Math.round(cr.bottom), height: Math.round(cr.height), width: Math.round(cr.width), left: Math.round(cr.left), right: Math.round(cr.right) },
                        content: { top: Math.round(nr.top), bottom: Math.round(nr.bottom), left: Math.round(nr.left), right: Math.round(nr.right), height: Math.round(nr.height), scrollH: content.scrollHeight, clientH: content.clientHeight },
                        title: { left: Math.round(tr.left), right: Math.round(tr.right), height: Math.round(tr.height), overflow: overflow(title), fontSize: getComputedStyle(title).fontSize },
                        meta: { left: Math.round(mr.left), right: Math.round(mr.right), overflow: overflow(meta), fontSize: getComputedStyle(meta).fontSize, text: (meta.textContent || '').trim() },
                        excerptFont: getComputedStyle(document.querySelector('.hero-card__excerpt')).fontSize,
                        contentInside: nr.bottom <= cr.bottom + 2 && nr.top >= cr.top - 1 && nr.left >= cr.left - 1 && nr.right <= cr.right + 1,
                        metaInside: mr.bottom <= cr.bottom + 2 && mr.left >= cr.left - 1 && mr.right <= cr.right + 1,
                        img: img ? { src: img.getAttribute('src'), nw: img.naturalWidth, aspect: img.getBoundingClientRect().width / img.getBoundingClientRect().height } : null,
                        buzzTop: Math.round(buzz.top),
                        heroCardBottom: Math.round(cr.bottom),
                        titleText: (title.textContent || '').trim(),
                    };
                }"""
            )
            ok = (
                info["sw"] <= info["vw"]
                and info["card"]["left"] >= 0
                and info["card"]["right"] <= 390
                and info["contentInside"]
                and info["metaInside"]
                and not info["title"]["overflow"]
                and not info["meta"]["overflow"]
                and info["img"] and info["img"]["src"] == "/images/gallery/pgr-cover.jpg" and info["img"]["nw"] > 0
                and info["buzzTop"] > info["card"]["top"]
                and float(info["meta"]["fontSize"].replace("px", "")) >= 9
                and float(info["excerptFont"].replace("px", "")) >= 14
            )
            if float(info["meta"]["fontSize"].replace("px", "")) < 10:
                r.observations.append(
                    {
                        "type": "readability",
                        "area": "Home hero meta",
                        "detail": f".hero-card__meta 计算字号 {info['meta']['fontSize']}（约 9.5px，mono uppercase，on-dark-soft 对比度充足）——未裁切，但移动端可读性偏小",
                    }
                )
            return R(ok, info)

        r.check(g, "移动端（390）首页 hero：pgr-cover.jpg 真实加载、标题/元信息/摘要不裁切不溢出、Hive Buzz 位于 hero 之后", mobile_hero, "内容在卡片内、无横向溢出")
        r.shot(pg, "mobile-390-home-top.png", settle_ms=250)

        def mobile_worlds_and_dispatch():
            pg.locator(".worlds").scroll_into_view_if_needed()
            pg.wait_for_timeout(300)
            info = pg.evaluate(
                """() => {
                    const grid = document.querySelector('.worlds__grid');
                    const r = grid.getBoundingClientRect();
                    const cs = getComputedStyle(grid);
                    return { sw: grid.scrollWidth, cw: grid.clientWidth, scrollable: grid.scrollWidth > grid.clientWidth + 20, snap: cs.scrollSnapType, tiles: grid.querySelectorAll('.world-tile').length, gridLeft: Math.round(r.left), gridRight: Math.round(r.right) };
                }"""
            )
            pg.evaluate("() => { const g = document.querySelector('.worlds__grid'); g.scrollLeft = g.scrollWidth; }")
            pg.wait_for_timeout(200)
            last = pg.evaluate(
                """() => { const tiles = document.querySelectorAll('.worlds .world-tile'); const t = tiles[tiles.length - 1].getBoundingClientRect(); return { left: Math.round(t.left), right: Math.round(t.right), vw: document.documentElement.clientWidth, scrollLeft: Math.round(document.querySelector('.worlds__grid').scrollLeft) }; }"""
            )
            # Dispatches ZZZ 过滤（移动端）
            pg.locator(".dispatches").scroll_into_view_if_needed()
            pg.wait_for_timeout(250)
            pg.locator(".dispatches__chips .chip", has_text="ZZZ").click()
            zzz_expected = [p for p in api_posts(BASE, game="zzz", sort="latest", limit=8)["items"] if p["slug"] != hero_post["slug"]]
            wait_js(
                pg,
                "(slugs) => { const hrefs = Array.from(document.querySelectorAll('.dispatches .post-card__link')).map(a => a.getAttribute('href')); return JSON.stringify(hrefs) === JSON.stringify(slugs.map(s => '/journal/' + s)); }",
                arg=[p["slug"] for p in zzz_expected],
                timeout=8000,
                desc="移动端 Dispatches ZZZ 过滤",
            )
            pills = pg.locator(".dispatches .bento .post-card .game-pill").all_text_contents()
            chip_heights = pg.evaluate("() => Array.from(document.querySelectorAll('.dispatches__chips .chip')).map(c => Math.round(c.getBoundingClientRect().height))")
            # 恢复 All，避免影响后续图片计数
            pg.locator(".dispatches__chips .chip", has_text="All").click()
            wait_js(pg, "() => document.querySelectorAll('.dispatches .bento .post-card').length === 7", timeout=8000, desc="移动端切回 All")
            ok = (
                info["scrollable"]
                and "x" in info["snap"]
                and info["tiles"] == 5
                and last["right"] <= last["vw"] + 2
                and last["scrollLeft"] > 50
                and all(p.strip() == "ZZZ" for p in pills)
                and len(pills) == len(zzz_expected)
                and min(chip_heights) >= 30
            )
            return R(ok, {"worlds": info, "lastTileAfterScroll": last, "zzzPills": pills, "chipHeights": chip_heights})

        r.check(g, "移动端 Worlds 横向滚动吸附可用（可滚到最后一个瓷砖）；Dispatches ZZZ 过滤正确、chip 触控高度≥30px", mobile_worlds_and_dispatch, "横向滚动正常、过滤后全 ZZZ")

        def mobile_newsletter_layout():
            pg.locator("#newsletter").scroll_into_view_if_needed()
            pg.wait_for_timeout(350)
            info = pg.evaluate(
                """() => {
                    const panel = document.querySelector('.newsletter-panel').getBoundingClientRect();
                    const input = document.querySelector('#newsletter .newsletter-form__input').getBoundingClientRect();
                    const btn = document.querySelector('#newsletter .newsletter-form__btn').getBoundingClientRect();
                    return { panel: {left: Math.round(panel.left), right: Math.round(panel.right), width: Math.round(panel.width)}, input: {left: Math.round(input.left), right: Math.round(input.right), height: Math.round(input.height), width: Math.round(input.width)}, btn: {left: Math.round(btn.left), right: Math.round(btn.right), height: Math.round(btn.height)} };
                }"""
            )
            ok = (
                info["panel"]["left"] >= 0
                and info["panel"]["right"] <= 390
                and info["input"]["left"] >= 0
                and info["input"]["right"] <= 390
                and info["btn"]["left"] >= 0
                and info["btn"]["right"] <= 390
                and info["input"]["height"] >= 40
                and info["btn"]["height"] >= 40
            )
            return R(ok, info)

        r.check(g, "移动端 Newsletter 面板/输入框/按钮均在视口内且触控高度≥40px", mobile_newsletter_layout, "无溢出、可点按")

        def mobile_images():
            st = ensure_all_images(pg)
            m = measure_overflow(pg)
            r.record_overflow("H-home-mobile", (390, 844), "/ (after scroll)", m, group=g)
            ok = (
                st["total"] >= 20
                and st["loaded"] == st["total"]
                and not st["broken"]
                and st["fallbackCount"] == 0
                and not m["docOverflow"]
                and not m["issues"]
            )
            return R(ok, {"images": {k: st[k] for k in ("total", "loaded", "broken", "fallbackCount")}, "overflow": {"docOverflow": m["docOverflow"], "issues": m["issues"][:4]}})

        r.check(g, "移动端首页滚动加载所有图片成功、无破图/fallback、无横向溢出", mobile_images, "全部加载成功")
        r.diag_check(g, "H-home-mobile 会话", d)


# --------------------------------------------------------------------------
# GROUP J — Journal
# --------------------------------------------------------------------------

def group_J(r):
    g = "J"
    r.start_group(g, "Journal（默认 12 篇、过滤栏、URL 同步、搜索防抖、排序、组合过滤、Load more、空态、深链刷新、前进后退、移动端）")
    latest = api_posts(BASE, sort="latest", limit=50)["items"]
    latest_slugs = [p["slug"] for p in latest]
    popular_slugs = [p["slug"] for p in api_posts(BASE, sort="popular", limit=50)["items"]]
    quick_slugs = [p["slug"] for p in api_posts(BASE, sort="quick", limit=50)["items"]]
    pgr_slugs = [p["slug"] for p in api_posts(BASE, game="pgr", limit=50)["items"]]
    wuwa_items = api_posts(BASE, game="wuwa", limit=50)["items"]
    pen_items = api_posts(BASE, q="Penacony", limit=50)["items"]
    after_dark_items = api_posts(BASE, q="After Dark", limit=50)["items"]
    crew_combo = api_posts(BASE, q="Crew", game="pgr", sort="popular", limit=50)["items"]

    with r.session("J-journal-desktop", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        req_log = []
        pg.on("request", lambda req: req_log.append(req.url) if "/api/posts?" in req.url else None)
        s.goto("/journal")
        wait_ready(pg, "journal")
        wait_cards(pg, ".journal-grid", latest_slugs[:9])

        def default_state():
            info = pg.evaluate(
                """() => ({
                    headCount: (document.querySelector('.journal-head__count strong')?.textContent || '').trim(),
                    headText: (document.querySelector('.journal-head__count')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    cards: document.querySelectorAll('.journal-grid .post-card').length,
                    toolbar: (document.querySelector('.journal-toolbar__count')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    moreText: (document.querySelector('.journal-more__btn')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    meta: (document.querySelector('.journal-more__meta')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    pressed: Array.from(document.querySelectorAll('.journal-toolbar .chip[aria-pressed="true"]')).map(x => (x.textContent || '').trim()),
                    sort: Array.from(document.querySelectorAll('.segmented__btn[aria-pressed="true"]')).map(x => (x.textContent || '').trim()),
                    h1: (document.querySelector('.journal-head__title')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                })"""
            )
            ok = (
                info["headCount"] == "12"
                and "dispatches in the index" in info["headText"]
                and info["cards"] == 9
                and "Showing 9 of 12" in info["toolbar"]
                and "Load more dispatches" in info["moreText"]
                and "Showing 9 of 12" in info["meta"]
                and info["pressed"] == ["All worlds"]
                and info["sort"] == ["Latest"]
                and info["h1"] == "The Journal"
                and card_hrefs(pg) == [f"/journal/{s}" for s in latest_slugs[:9]]
            )
            return R(ok, info)

        r.check(g, "默认 /journal：masthead 计数 12、首屏 9 卡（顺序 = latest API）、Showing 9 of 12、Load more 存在", default_state, "9 cards / total 12 / Latest")
        r.shot(pg, "desktop-1440-journal.png", settle_ms=300)

        def chip_filter_and_url():
            pg.locator(".journal-toolbar .chip", has_text="PGR").click()
            wait_js(pg, "() => location.search.includes('game=pgr')", timeout=4000)
            wait_cards(pg, ".journal-grid", pgr_slugs)
            pg.wait_for_timeout(120)
            info = pg.evaluate(
                """() => ({
                    search: location.search,
                    pressed: Array.from(document.querySelectorAll('.journal-toolbar .chip[aria-pressed="true"]')).map(x => (x.textContent || '').trim()),
                    pills: Array.from(document.querySelectorAll('.journal-grid .post-card .game-pill')).map(x => (x.textContent || '').trim()),
                    headCount: (document.querySelector('.journal-head__count strong')?.textContent || '').trim(),
                    toolbar: (document.querySelector('.journal-toolbar__count')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                })"""
            )
            pg.locator(".journal-toolbar .chip", has_text="All worlds").click()
            wait_js(pg, "() => !location.search.includes('game=')", timeout=4000)
            wait_cards(pg, ".journal-grid", latest_slugs[:9])
            info["afterAll"] = pg.evaluate("() => ({ cards: document.querySelectorAll('.journal-grid .post-card').length, search: location.search })")
            ok = (
                info["search"] == "?game=pgr"
                and info["pressed"] == ["PGR"]
                and info["pills"] == ["PGR"] * 3
                and info["headCount"] == "3"
                and "Showing 3 of 3" in info["toolbar"]
                and info["afterAll"]["cards"] == 9
                and "game=" not in info["afterAll"]["search"]
            )
            return R(ok, info)

        r.check(g, "游戏 chip 过滤 PGR 并同步 ?game=pgr：3 篇全 PGR、计数 3；All worlds 恢复 9 卡", chip_filter_and_url, "URL ?game=pgr + 3 PGR")

        def sort_order():
            out = {}
            pg.locator(".segmented__btn", has_text="Most loved").click()
            wait_js(pg, "() => location.search.includes('sort=popular')", timeout=4000)
            wait_cards(pg, ".journal-grid", popular_slugs[:9])
            out["popular"] = pg.evaluate(
                "() => ({ search: location.search, hrefs: Array.from(document.querySelectorAll('.journal-grid .post-card__link')).map(a => a.getAttribute('href')), pressed: Array.from(document.querySelectorAll('.segmented__btn[aria-pressed=\"true\"]')).map(x => x.textContent.trim()), summary: (document.querySelector('.journal-toolbar__active')?.textContent || '').trim() })"
            )
            pg.locator(".segmented__btn", has_text="Quick reads").click()
            wait_js(pg, "() => location.search.includes('sort=quick')", timeout=4000)
            wait_cards(pg, ".journal-grid", quick_slugs[:9])
            out["quick"] = pg.evaluate(
                "() => ({ search: location.search, hrefs: Array.from(document.querySelectorAll('.journal-grid .post-card__link')).map(a => a.getAttribute('href')), pressed: Array.from(document.querySelectorAll('.segmented__btn[aria-pressed=\"true\"]')).map(x => x.textContent.trim()), summary: (document.querySelector('.journal-toolbar__active')?.textContent || '').trim() })"
            )
            pg.locator(".segmented__btn", has_text="Latest").click()
            wait_js(pg, "() => !location.search.includes('sort=')", timeout=4000)
            wait_cards(pg, ".journal-grid", latest_slugs[:9])
            out["latest"] = pg.evaluate(
                "() => ({ search: location.search, hrefs: Array.from(document.querySelectorAll('.journal-grid .post-card__link')).map(a => a.getAttribute('href')), pressed: Array.from(document.querySelectorAll('.segmented__btn[aria-pressed=\"true\"]')).map(x => x.textContent.trim()) })"
            )
            ok = (
                out["popular"]["search"] == "?sort=popular"
                and out["popular"]["pressed"] == ["Most loved"]
                and "sorted by Most loved" in out["popular"]["summary"]
                and out["popular"]["hrefs"] == [f"/journal/{x}" for x in popular_slugs[:9]]
                and out["quick"]["search"] == "?sort=quick"
                and out["quick"]["pressed"] == ["Quick reads"]
                and "sorted by Quick reads" in out["quick"]["summary"]
                and out["quick"]["hrefs"] == [f"/journal/{x}" for x in quick_slugs[:9]]
                and out["latest"]["pressed"] == ["Latest"]
                and "sort=" not in out["latest"]["search"]
                and out["latest"]["hrefs"] == [f"/journal/{x}" for x in latest_slugs[:9]]
            )
            return R(ok, {"popularFirst3": out["popular"]["hrefs"][:3], "quickFirst3": out["quick"]["hrefs"][:3], "latestFirst3": out["latest"]["hrefs"][:3], "summaries": [out["popular"]["summary"], out["quick"]["summary"]]})

        r.check(g, "排序 segmented：Latest / Most loved（likes 降序）/ Quick reads（readTime 升序）顺序与 API 完全一致并同步 ?sort=", sort_order, "3 种排序顺序 = API")

        def search_debounce():
            req_log.clear()
            inp = pg.locator("#journal-search")
            inp.click()
            pg.keyboard.type("Penacony", delay=30)
            wait_js(pg, "() => location.search.includes('q=Penacony')", timeout=5000, desc="搜索更新 ?q=Penacony")
            wait_cards(pg, ".journal-grid", [p["slug"] for p in pen_items])
            pg.wait_for_timeout(420)
            pen_reqs = [u for u in req_log if "q=Penacony" in u]
            info = pg.evaluate(
                """() => ({
                    value: document.querySelector('#journal-search')?.value,
                    search: location.search,
                    cards: document.querySelectorAll('.journal-grid .post-card').length,
                    pills: Array.from(document.querySelectorAll('.journal-grid .post-card .game-pill')).map(x => x.textContent.trim()),
                    toolbar: (document.querySelector('.journal-toolbar__count')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    active: (document.querySelector('.journal-toolbar__active')?.textContent || '').trim(),
                    clearBtn: !!document.querySelector('.field-search__clear'),
                })"""
            )
            # 唯一搜索词 "After Dark"
            inp.fill("After Dark")
            wait_js(pg, "() => location.search.includes('q=After+Dark') || location.search.includes('q=After%20Dark')", timeout=5000, desc="搜索更新 ?q=After Dark")
            wait_cards(pg, ".journal-grid", [p["slug"] for p in after_dark_items])
            pg.wait_for_timeout(120)
            unique = pg.evaluate("() => ({ cards: document.querySelectorAll('.journal-grid .post-card').length, value: document.querySelector('#journal-search')?.value })")
            # 清空按钮
            pg.locator(".field-search__clear").click()
            wait_js(pg, "() => !location.search.includes('q=')", timeout=4000)
            wait_cards(pg, ".journal-grid", latest_slugs[:9])
            cleared = pg.evaluate("() => ({ value: document.querySelector('#journal-search')?.value, search: location.search, cards: document.querySelectorAll('.journal-grid .post-card').length })")
            ok = (
                info["value"] == "Penacony"
                and "q=Penacony" in info["search"]
                and info["cards"] == len(pen_items)
                and info["pills"] == [GAME_SHORT[p["game"]] for p in pen_items]
                and "Showing 2 of 2" in info["toolbar"]
                and "matching “Penacony”" in info["active"]
                and len(pen_reqs) == 1
                and len(after_dark_items) == 1
                and unique["cards"] == 1
                and unique["value"] == "After Dark"
                and cleared["value"] == ""
                and "q=" not in cleared["search"]
                and cleared["cards"] == 9
            )
            return R(ok, {"penacony": info, "penaconyRequests": len(pen_reqs), "uniqueAfterDark": unique, "cleared": cleared})

        r.check(g, "搜索防抖：输入 Penacony 只发 1 次请求并同步 ?q=（命中 2 篇，均 HSR，与 API 全文检索一致）；After Dark 唯一命中 1 篇；清空恢复 9 卡", search_debounce, "防抖 1 请求，URL q= 同步，结果 = API")

        def combined_filters():
            pg.locator(".journal-toolbar .chip", has_text="PGR").click()
            wait_js(pg, "() => location.search.includes('game=pgr')", timeout=4000)
            pg.locator(".segmented__btn", has_text="Most loved").click()
            wait_js(pg, "() => location.search.includes('sort=popular')", timeout=4000)
            pg.locator("#journal-search").fill("Crew")
            wait_js(pg, "() => location.search.includes('q=Crew')", timeout=5000)
            wait_cards(pg, ".journal-grid", [p["slug"] for p in crew_combo])
            pg.wait_for_timeout(120)
            info = pg.evaluate(
                """() => ({
                    search: location.search,
                    cards: document.querySelectorAll('.journal-grid .post-card').length,
                    active: (document.querySelector('.journal-toolbar__active')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    toolbar: (document.querySelector('.journal-toolbar__count')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    clearVisible: !!Array.from(document.querySelectorAll('.link-btn')).find(b => (b.textContent || '').includes('Clear filters')),
                })"""
            )
            pg.locator(".journal-toolbar .link-btn", has_text="Clear filters").click()
            wait_js(pg, "() => location.search === ''", timeout=4000)
            wait_cards(pg, ".journal-grid", latest_slugs[:9])
            after = pg.evaluate(
                """() => ({
                    search: location.search,
                    cards: document.querySelectorAll('.journal-grid .post-card').length,
                    value: document.querySelector('#journal-search')?.value,
                    pressed: Array.from(document.querySelectorAll('.journal-toolbar .chip[aria-pressed="true"]')).map(x => x.textContent.trim()),
                    sort: Array.from(document.querySelectorAll('.segmented__btn[aria-pressed="true"]')).map(x => x.textContent.trim()),
                })"""
            )
            ok = (
                info["cards"] == len(crew_combo) == 1
                and all(k in info["active"] for k in ("matching “Crew”", "in Punishing: Gray Raven", "sorted by Most loved"))
                and info["search"] == "?game=pgr&sort=popular&q=Crew"
                and info["clearVisible"]
                and after["search"] == ""
                and after["cards"] == 9
                and after["value"] == ""
                and after["pressed"] == ["All worlds"]
                and after["sort"] == ["Latest"]
            )
            return R(ok, {"combined": info, "afterClear": after})

        r.check(g, "组合过滤 game=pgr + sort=popular + q=Crew（1 篇）并显示摘要；Clear filters 一键还原默认状态", combined_filters, "?game=pgr&sort=popular&q=Crew")

        def load_more():
            before_meta = norm_ws(pg.locator(".journal-more__meta").text_content() or "")
            pg.locator(".journal-more__btn").click()
            wait_js(pg, "() => document.querySelectorAll('.journal-grid .post-card').length === 12", timeout=8000, desc="Load more 追加到 12")
            pg.wait_for_timeout(150)
            hrefs = card_hrefs(pg)
            info = pg.evaluate(
                """() => ({
                    cards: document.querySelectorAll('.journal-grid .post-card').length,
                    moreBtn: !!document.querySelector('.journal-more__btn'),
                    done: (document.querySelector('.journal-more__done')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    toolbar: (document.querySelector('.journal-toolbar__count')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                })"""
            )
            expected = [f"/journal/{s}" for s in latest_slugs[:12]]
            ok = (
                info["cards"] == 12
                and hrefs == expected
                and len(set(hrefs)) == 12
                and not info["moreBtn"]
                and "End of the trail" in info["done"]
                and "12 dispatches" in info["done"]
                and "Showing 12 of 12" in info["toolbar"]
                and "Showing 9 of 12" in before_meta
            )
            return R(ok, {"beforeMeta": before_meta, **info, "unique": len(set(hrefs))})

        r.check(g, "Load more 追加第二页（offset 9）：12 卡无重复且顺序 = API latest 全部 12 篇，按钮消失并显示 End of the trail", load_more, "9 → 12，无重复")

        def empty_state():
            pg.locator("#journal-search").fill("zzzzzz")
            wait_js(pg, "() => location.search.includes('q=zzzzzz')", timeout=5000)
            pg.wait_for_selector(".journal-page .state--empty", timeout=6000)
            pg.wait_for_timeout(120)
            info = pg.evaluate(
                """() => ({
                    search: location.search,
                    title: (document.querySelector('.state--empty .state__title')?.textContent || '').trim(),
                    text: (document.querySelector('.state--empty .state__text')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    action: (document.querySelector('.state--empty .state__actions button')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    cards: document.querySelectorAll('.journal-grid .post-card').length,
                    headCount: (document.querySelector('.journal-head__count strong')?.textContent || '').trim(),
                    toolbar: (document.querySelector('.journal-toolbar__count')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                })"""
            )
            pg.locator(".state--empty .state__actions button").click()
            wait_js(pg, "() => location.search === ''", timeout=4000)
            wait_cards(pg, ".journal-grid", latest_slugs[:9])
            after = pg.evaluate(
                "() => ({ value: document.querySelector('#journal-search')?.value, cards: document.querySelectorAll('.journal-grid .post-card').length, headCount: (document.querySelector('.journal-head__count strong')?.textContent || '').trim(), search: location.search })"
            )
            ok = (
                info["cards"] == 0
                and "Nothing in this corner of the hive" in info["title"]
                and "Try a different world" in info["text"]
                and "Clear filters & start over" in info["action"]
                and info["headCount"] == "0"
                and "Showing 0 of 0" in info["toolbar"]
                and after["value"] == ""
                and after["cards"] == 9
                and after["headCount"] == "12"
                and after["search"] == ""
            )
            return R(ok, {"empty": info, "afterReset": after})

        r.check(g, "空状态（搜 zzzzzz）：Nothing in this corner of the hive + Reset 按钮；点击后清空筛选恢复 12 篇", empty_state, "空态 + Reset")

        def deep_link_and_reload():
            s.goto("/journal?game=pgr&sort=quick")
            wait_js(pg, "() => !!document.querySelector('.journal-grid .post-card') && !document.querySelector('.journal-grid .post-card--skeleton')", timeout=10000)
            exp = api_posts(BASE, game="pgr", sort="quick", limit=50)["items"]
            wait_cards(pg, ".journal-grid", [p["slug"] for p in exp])
            pg.wait_for_timeout(120)
            before = pg.evaluate(
                """() => ({
                    url: location.pathname + location.search,
                    pressed: Array.from(document.querySelectorAll('.journal-toolbar .chip[aria-pressed="true"]')).map(x => x.textContent.trim()),
                    sort: Array.from(document.querySelectorAll('.segmented__btn[aria-pressed="true"]')).map(x => x.textContent.trim()),
                    hrefs: Array.from(document.querySelectorAll('.journal-grid .post-card__link')).map(a => a.getAttribute('href')),
                })"""
            )
            pg.reload(wait_until="domcontentloaded")
            wait_ready(pg, "journal")
            wait_cards(pg, ".journal-grid", [p["slug"] for p in exp])
            pg.wait_for_timeout(120)
            after = pg.evaluate(
                """() => ({
                    url: location.pathname + location.search,
                    pressed: Array.from(document.querySelectorAll('.journal-toolbar .chip[aria-pressed="true"]')).map(x => x.textContent.trim()),
                    sort: Array.from(document.querySelectorAll('.segmented__btn[aria-pressed="true"]')).map(x => x.textContent.trim()),
                    hrefs: Array.from(document.querySelectorAll('.journal-grid .post-card__link')).map(a => a.getAttribute('href')),
                })"""
            )
            ok = (
                before["url"] == "/journal?game=pgr&sort=quick"
                and before["pressed"] == ["PGR"]
                and before["sort"] == ["Quick reads"]
                and before["hrefs"] == [f"/journal/{p['slug']}" for p in exp]
                and after == before
            )
            return R(ok, {"before": before, "after": after})

        r.check(g, "直接打开 /journal?game=pgr&sort=quick：预选 PGR + Quick reads、3 篇顺序正确；刷新后深链与筛选状态完全保留", deep_link_and_reload, "刷新前后一致")

        def direct_wuwa():
            s.goto("/journal?game=wuwa")
            wait_ready(pg, "journal")
            wait_cards(pg, ".journal-grid", [p["slug"] for p in wuwa_items])
            pg.wait_for_timeout(120)
            info = pg.evaluate(
                """() => ({
                    pressed: Array.from(document.querySelectorAll('.journal-toolbar .chip[aria-pressed="true"]')).map(x => x.textContent.trim()),
                    cards: document.querySelectorAll('.journal-grid .post-card').length,
                    pills: Array.from(document.querySelectorAll('.journal-grid .post-card .game-pill')).map(x => x.textContent.trim()),
                    headCount: (document.querySelector('.journal-head__count strong')?.textContent || '').trim(),
                })"""
            )
            ok = info["pressed"] == ["WuWa"] and info["cards"] == 3 and info["pills"] == ["WuWa"] * 3 and info["headCount"] == "3"
            return R(ok, info)

        r.check(g, "直接打开 /journal?game=wuwa：预选 WuWa chip，3 篇全部 WuWa 且计数 3", direct_wuwa, "3 篇全 WuWa")

        def history_back_forward():
            s.goto("/journal")
            wait_ready(pg, "journal")
            wait_cards(pg, ".journal-grid", latest_slugs[:9])
            pg.locator(".journal-toolbar .chip", has_text="PGR").click()
            wait_js(pg, "() => location.search.includes('game=pgr')", timeout=4000)
            wait_cards(pg, ".journal-grid", pgr_slugs)
            pg.locator(".journal-toolbar .chip", has_text="WuWa").click()
            wait_js(pg, "() => location.search.includes('game=wuwa')", timeout=4000)
            wait_cards(pg, ".journal-grid", [p["slug"] for p in wuwa_items])
            pg.go_back()
            wait_js(pg, "() => location.search.includes('game=pgr')", timeout=4000, desc="后退到 game=pgr")
            wait_cards(pg, ".journal-grid", pgr_slugs)
            pg.wait_for_timeout(120)
            b1 = pg.evaluate("() => ({ search: location.search, pressed: Array.from(document.querySelectorAll('.journal-toolbar .chip[aria-pressed=\"true\"]')).map(x => x.textContent.trim()), pills: Array.from(document.querySelectorAll('.journal-grid .post-card .game-pill')).map(x => x.textContent.trim()) })")
            pg.go_back()
            wait_js(pg, "() => location.search === ''", timeout=4000, desc="后退到 /journal")
            wait_cards(pg, ".journal-grid", latest_slugs[:9])
            b2 = pg.evaluate("() => ({ search: location.search, cards: document.querySelectorAll('.journal-grid .post-card').length, pressed: Array.from(document.querySelectorAll('.journal-toolbar .chip[aria-pressed=\"true\"]')).map(x => x.textContent.trim()) })")
            pg.go_forward()
            wait_js(pg, "() => location.search.includes('game=pgr')", timeout=4000, desc="前进到 game=pgr")
            wait_cards(pg, ".journal-grid", pgr_slugs)
            b3 = pg.evaluate("() => ({ search: location.search, cards: document.querySelectorAll('.journal-grid .post-card').length, pressed: Array.from(document.querySelectorAll('.journal-toolbar .chip[aria-pressed=\"true\"]')).map(x => x.textContent.trim()) })")
            ok = (
                b1["search"] == "?game=pgr" and b1["pressed"] == ["PGR"] and b1["pills"] == ["PGR"] * 3
                and b2["search"] == "" and b2["cards"] == 9 and b2["pressed"] == ["All worlds"]
                and b3["search"] == "?game=pgr" and b3["cards"] == 3 and b3["pressed"] == ["PGR"]
            )
            return R(ok, {"back1": b1, "back2": b2, "forward": b3})

        r.check(g, "浏览器后退/前进（PGR → WuWa → 后退 → 后退 → 前进）正确恢复 URL、chip 高亮与文章列表", history_back_forward, "后退恢复 PGR 与默认列表，前进恢复 PGR")
        r.diag_check(g, "J-journal-desktop 会话", d)

    with r.session("J-journal-mobile", viewport=(390, 844), has_touch=True, is_mobile=True) as s:
        pg, d = s.page, s.diag
        s.goto("/journal")
        wait_ready(pg, "journal")
        wait_cards(pg, ".journal-grid", latest_slugs[:9])

        def mobile_layout():
            info = pg.evaluate(
                """() => {
                    const cards = Array.from(document.querySelectorAll('.journal-grid .post-card'));
                    const r0 = cards[0].getBoundingClientRect();
                    const r1 = cards[1].getBoundingClientRect();
                    const grid = document.querySelector('.journal-grid');
                    const inp = document.querySelector('#journal-search').getBoundingClientRect();
                    const seg = document.querySelector('.segmented').getBoundingClientRect();
                    const chips = document.querySelector('.journal-toolbar .chips').getBoundingClientRect();
                    return {
                        cols: getComputedStyle(grid).gridTemplateColumns,
                        singleColumn: r1.top >= r0.bottom - 4,
                        cardWidth: Math.round(r0.width),
                        viewport: document.documentElement.clientWidth,
                        scrollWidth: document.documentElement.scrollWidth,
                        input: { left: Math.round(inp.left), right: Math.round(inp.right), height: Math.round(inp.height) },
                        segmented: { left: Math.round(seg.left), right: Math.round(seg.right), height: Math.round(seg.height) },
                        chips: { left: Math.round(chips.left), right: Math.round(chips.right), height: Math.round(chips.height) },
                    };
                }"""
            )
            st = ensure_all_images(pg)
            scroll_to_top(pg)
            pg.wait_for_timeout(200)
            r.shot(pg, "mobile-390-journal.png", settle_ms=250)
            m = measure_overflow(pg)
            r.record_overflow("J-journal-mobile", (390, 844), "/journal", m, group=g)
            ok = (
                info["singleColumn"]
                and info["cardWidth"] >= 320
                and info["scrollWidth"] <= info["viewport"]
                and info["input"]["left"] >= 0 and info["input"]["right"] <= 390 and info["input"]["height"] >= 40
                and info["segmented"]["left"] >= 0 and info["segmented"]["right"] <= 390 and info["segmented"]["height"] >= 32
                and info["chips"]["left"] >= 0 and info["chips"]["right"] <= 390
                and st["loaded"] == st["total"] and not st["broken"] and st["fallbackCount"] == 0
                and not m["docOverflow"] and not m["issues"]
            )
            return R(ok, {"layout": info, "images": {k: st[k] for k in ("total", "loaded", "broken", "fallbackCount")}, "overflow": {"docOverflow": m["docOverflow"], "issues": m["issues"][:3]}})

        r.check(g, "移动端（390）Journal：单列卡片、搜索框/排序 segmented/chips 均在视口内、图片加载完整、无横向溢出", mobile_layout, "单列、控件可用、无溢出")

        def mobile_search():
            pg.locator("#journal-search").fill("Penacony")
            wait_js(pg, "() => location.search.includes('q=Penacony')", timeout=5000)
            wait_cards(pg, ".journal-grid", [p["slug"] for p in pen_items])
            pg.wait_for_timeout(120)
            info = pg.evaluate("() => ({ cards: document.querySelectorAll('.journal-grid .post-card').length, toolbar: (document.querySelector('.journal-toolbar__count')?.textContent || '').replace(/\\s+/g, ' ').trim() })")
            return R(info["cards"] == len(pen_items) and "Showing 2 of 2" in info["toolbar"], info)

        r.check(g, "移动端 Journal 搜索可用（输入 Penacony → 2 篇 HSR，URL 同步）", mobile_search, "2 篇结果")
        r.diag_check(g, "J-journal-mobile 会话", d)


# --------------------------------------------------------------------------
# GROUP R — 文章页
# --------------------------------------------------------------------------

def group_R(r):
    g = "R"
    r.start_group(g, "文章页（元信息、封面/内联图、Markdown/TOC/进度条、Like/Bookmark/Copy、Related/Tags/Author、评论与 XSS、未知 slug、其他游戏、移动端）")
    slug = "the-long-winter-of-babylonia"
    post = itv(BASE, f"/api/posts/{slug}")[1]
    gallery_items = api_gallery(BASE)["items"]
    by_file = {it["file"]: it for it in gallery_items}
    h2_texts = [m.group(1).strip() for m in re.finditer(r"^##\s+(.+)$", post["body"], flags=re.M)]
    comments_api = itv(BASE, f"/api/posts/{slug}/comments")[1]["items"]
    all_posts = api_posts(BASE, limit=50, sort="latest")["items"]
    others = [p for p in all_posts if p["slug"] != slug]
    related_expected = ([p for p in others if p["game"] == post["game"]] + [p for p in others if p["game"] != post["game"]])[:3]

    with r.session(
        "R-article-desktop",
        viewport=(1440, 900),
        permissions=["clipboard-read", "clipboard-write"],
    ) as s:
        pg, d = s.page, s.diag
        s.goto(f"/journal/{slug}")
        wait_ready(pg, "article")
        wait_js(pg, "() => document.querySelectorAll('.article-related .post-card').length === 3", timeout=8000, desc="相关文章 3 篇")
        wait_js(pg, "() => document.querySelectorAll('.comment-list > li').length === 2", timeout=8000, desc="种子评论 2 条")

        def header_meta():
            info = pg.evaluate(
                """() => ({
                    h1: (document.querySelector('.article-title')?.textContent || '').trim(),
                    h1Count: document.querySelectorAll('h1').length,
                    pill: (document.querySelector('.article-meta .game-pill')?.textContent || '').trim(),
                    meta: (document.querySelector('.article-meta')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    standfirst: (document.querySelector('.article-standfirst')?.textContent || '').trim(),
                    author: (document.querySelector('.article-byline__name')?.textContent || '').trim(),
                    role: (document.querySelector('.article-byline__role')?.textContent || '').trim(),
                    crumbs: Array.from(document.querySelectorAll('.breadcrumb a')).map(a => ({ text: a.textContent.trim(), href: a.getAttribute('href') })),
                    time: document.querySelector('.article-meta time')?.getAttribute('datetime'),
                })"""
            )
            ok = (
                info["h1"] == post["title"]
                and info["h1Count"] == 1
                and info["pill"] == "PGR"
                and "Dec 18, 2026" in info["meta"]
                and "8 min read" in info["meta"]
                and info["standfirst"] == post["excerpt"]
                and info["author"] == "Mira Voss"
                and info["role"] == "Editor-at-Large"
                and info["crumbs"] == [{"text": "Journal", "href": "/journal"}, {"text": "PGR", "href": "/journal?game=pgr"}]
                and info["time"] == post["createdAt"]
            )
            return R(ok, info)

        r.check(g, "头部元信息：标题/游戏 pill PGR/日期/8 min read/作者 Mira Voss/角色/摘要/面包屑/h1=1", header_meta, "全部与 API 一致")

        def cover_check():
            wait_js(
                pg,
                "() => { const i = document.querySelector('.article-cover__media img'); return !!i && i.complete && i.naturalWidth > 0; }",
                timeout=8000,
                desc="文章封面加载",
            )
            info = pg.evaluate(
                """() => {
                    const img = document.querySelector('.article-cover__media img');
                    const cap = document.querySelector('.article-cover__caption');
                    return {
                        src: img?.getAttribute('src'),
                        nw: img?.naturalWidth || 0,
                        loading: img?.loading,
                        fp: img?.getAttribute('fetchpriority'),
                        alt: img?.getAttribute('alt'),
                        caption: (cap?.textContent || '').replace(/\\s+/g, ' ').trim(),
                        fallback: !!document.querySelector('.article-cover__media .smart-img--fallback'),
                    };
                }"""
            )
            ok = (
                info["src"] == "/images/gallery/pgr-cover.jpg"
                and info["nw"] > 0
                and info["loading"] == "eager"
                and info["fp"] == "high"
                and len(info["alt"]) > 10
                and by_file["pgr-cover.jpg"]["title"] in info["caption"]
                and by_file["pgr-cover.jpg"]["credit"] in info["caption"]
                and not info["fallback"]
            )
            return R(ok, info)

        r.check(g, "封面真实加载：/images/gallery/pgr-cover.jpg、eager + fetchpriority=high、图注含 gallery 标题与 credit", cover_check, "封面对 = pgr-cover.jpg 且已解码")
        r.shot(pg, "desktop-1440-article-top.png", settle_ms=300)

        def markdown_check():
            pg.locator("#article-body .md-figure").scroll_into_view_if_needed()
            pg.wait_for_timeout(300)
            wait_js(
                pg,
                "() => { const i = document.querySelector('.md-figure img'); return !!i && i.complete && i.naturalWidth > 0; }",
                timeout=8000,
                desc="内联图 pgr-liv.jpg 加载",
            )
            info = pg.evaluate(
                """() => {
                    const figs = Array.from(document.querySelectorAll('#article-body .md-figure'));
                    const fig = figs[0];
                    const img = fig?.querySelector('img');
                    const cap = fig?.querySelector('figcaption');
                    const next = fig?.nextElementSibling;
                    const captionText = (cap?.textContent || '').trim() || (
                        next && next.tagName === 'P' && next.children.length === 1 && next.firstElementChild?.tagName === 'EM'
                            ? (next.textContent || '').trim() : ''
                    );
                    const captionSource = (cap?.textContent || '').trim() ? 'figcaption' : (captionText ? 'following-italic-p' : 'none');
                    const h2s = Array.from(document.querySelectorAll('#article-body h2.md-h2'));
                    const quote = document.querySelector('#article-body blockquote.md-quote');
                    const list = document.querySelector('#article-body ul.md-list');
                    const strong = document.querySelector('#article-body strong');
                    return {
                        h2s: h2s.map(h => ({ text: (h.textContent || '').trim(), id: h.id, font: getComputedStyle(h).fontFamily, size: getComputedStyle(h).fontSize })),
                        quotes: document.querySelectorAll('#article-body blockquote.md-quote').length,
                        quoteText: (quote?.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 80),
                        quoteStyle: quote ? getComputedStyle(quote).borderLeftStyle : null,
                        listStyle: list ? getComputedStyle(list).listStyleType : null,
                        listPadding: list ? getComputedStyle(list).paddingLeft : null,
                        listItems: document.querySelectorAll('#article-body ul.md-list li').length,
                        strongText: (strong?.textContent || '').trim(),
                        figures: figs.length,
                        figImg: img ? { src: img.getAttribute('src'), nw: img.naturalWidth, alt: img.getAttribute('alt'), loading: img.loading } : null,
                        figCap: captionText,
                        figCapSource: captionSource,
                        figCapStyle: (() => {
                            if (captionSource === 'figcaption' && cap) { const cs = getComputedStyle(cap); return { fontStyle: cs.fontStyle, borderLeft: cs.borderLeftStyle }; }
                            if (captionSource === 'following-italic-p') { const em = next.querySelector('em'); const cs = getComputedStyle(em); return { fontStyle: cs.fontStyle, borderLeft: cs.borderLeftStyle, fontSize: cs.fontSize }; }
                            return null;
                        })(),
                    };
                }"""
            )
            ok = (
                [x["text"] for x in info["h2s"]] == h2_texts
                and all("Fraunces" in x["font"] for x in info["h2s"])
                and info["quotes"] >= 1
                and "Bleakness is the weather" in info["quoteText"]
                and info["quoteStyle"] not in (None, "none")
                and info["listStyle"] not in (None, "none")
                and info["listItems"] == 3
                and info["strongText"] == "The dormitory."
                and info["figures"] == 1
                and info["figImg"] and info["figImg"]["src"] == "/images/gallery/pgr-liv.jpg" and info["figImg"]["nw"] > 0 and info["figImg"]["loading"] == "lazy"
                and "Liv brings a softer light to a frozen world" in info["figCap"]
                and info["figCapStyle"] and info["figCapStyle"].get("fontStyle") == "italic"
            )
            if info["figCapSource"] != "figcaption":
                r.notes.append(
                    f"种子文章内联图图注渲染为紧随 <figure> 的斜体段落（{info['figCapSource']}），视觉上为斜体左侧蜂蜜色边线图注，但并非 <figcaption> 语义元素；属实现取舍，已按 figure + 可见斜体图注验收。"
                )
            return R(ok, {k: info[k] for k in ("quotes", "quoteStyle", "listStyle", "listItems", "strongText", "figures", "figImg", "figCap", "figCapSource", "figCapStyle", "h2s")})

        r.check(g, "正文 Markdown：3 个 h2（Fraunces）、引用 blockquote、列表、粗体、figure 内联图 pgr-liv.jpg 加载且带斜体图注", markdown_check, "h2/引用/列表/图注齐全")
        r.shot(pg, "desktop-1440-article-body.png", settle_ms=250)

        def toc_check():
            info = pg.evaluate(
                "() => ({ links: Array.from(document.querySelectorAll('.toc__link')).map(a => ({ text: (a.textContent || '').trim(), href: a.getAttribute('href') })), items: document.querySelectorAll('.toc__item').length })"
            )
            links = info["links"]
            ok = (
                info["items"] >= 3
                and len(links) == len(h2_texts)
                and [l["text"] for l in links] == h2_texts
                and all((l["href"] or "").startswith("#") for l in links)
            )
            # 点击第 3 项，验证滚动与高亮
            pg.locator(".toc__link").nth(2).click()
            wait_js(
                pg,
                "() => { const hs = document.querySelectorAll('#article-body h2.md-h2'); const r = hs[2].getBoundingClientRect(); return r.top > -80 && r.top < 260; }",
                timeout=5000,
                desc="点击 TOC 后标题进入视口",
            )
            pg.wait_for_timeout(420)
            after = pg.evaluate(
                """() => {
                    const hs = document.querySelectorAll('#article-body h2.md-h2');
                    const r = hs[2].getBoundingClientRect();
                    const active = Array.from(document.querySelectorAll('.toc__link.is-active')).map(a => (a.textContent || '').trim());
                    const cur = document.querySelector('.toc__link[aria-current="location"]');
                    return { top: Math.round(r.top), active, current: (cur?.textContent || '').trim(), scrollY: Math.round(window.scrollY), progress: (() => { const el = document.querySelector('.reading-progress__bar'); const m = new DOMMatrixReadOnly(getComputedStyle(el).transform); return m.a; })() };
                }"""
            )
            ok = ok and -80 < after["top"] < 260 and after["scrollY"] > 300 and after["active"] == [h2_texts[2]] and after["current"] == h2_texts[2] and after["progress"] > 0.05
            return R(ok, {"links": links, "itemCount": info["items"], "afterClick": after})

        r.check(g, "TOC：3 项且文本/数量与正文 h2 一一对应；点击第 3 项平滑滚动到该标题（进入视口）并高亮 aria-current=location", toc_check, "TOC 数量匹配，点击滚动生效")

        def progress_bar():
            def scale():
                return pg.evaluate(
                    "() => { const el = document.querySelector('.reading-progress__bar'); if (!el) return null; const t = getComputedStyle(el).transform; if (!t || t === 'none') return 1; return new DOMMatrixReadOnly(t).a; }"
                )
            pg.evaluate("() => window.scrollTo(0, 0)")
            pg.wait_for_timeout(300)
            start = scale()
            pg.evaluate("() => window.scrollTo(0, (document.documentElement.scrollHeight - window.innerHeight) * 0.5)")
            pg.wait_for_timeout(320)
            mid = scale()
            pg.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")
            pg.wait_for_timeout(360)
            end = scale()
            pg.evaluate("() => window.scrollTo(0, 0)")
            pg.wait_for_timeout(250)
            ok = start <= 0.02 and mid >= 0.35 and end >= 0.97
            return R(ok, {"start": round(start, 4), "mid": round(mid, 4), "end": round(end, 4)})

        r.check(g, "阅读进度条随滚动从 0 增长到 100%（顶部≈0、中部≈0.5、底部≥0.97）", progress_bar, "0 → ~0.5 → >=0.97")

        def sticky_toc():
            pg.locator("#article-body .md-figure").scroll_into_view_if_needed()
            pg.wait_for_timeout(450)
            info = pg.evaluate(
                """() => {
                    const toc = document.querySelector('.toc');
                    const sticky = document.querySelector('.article-aside__sticky');
                    const aside = document.querySelector('.article-aside');
                    const tr = toc ? toc.getBoundingClientRect() : null;
                    const ar = aside ? aside.getBoundingClientRect() : null;
                    const cs = sticky ? getComputedStyle(sticky) : null;
                    const vh = window.innerHeight;
                    return {
                        scrollY: Math.round(window.scrollY),
                        position: cs?.position,
                        stickyTop: cs?.top,
                        asideHeight: ar ? Math.round(ar.height) : null,
                        toc: tr ? { top: Math.round(tr.top), bottom: Math.round(tr.bottom), height: Math.round(tr.height) } : null,
                        viewportH: vh,
                        visibleInViewport: !!tr && tr.bottom > 0 && tr.top < vh && tr.height > 20,
                    };
                }"""
            )
            pg.evaluate("() => window.scrollTo(0, 0)")
            pg.wait_for_timeout(250)
            ok = bool(info["visibleInViewport"]) and info["toc"] is not None and -2 <= info["toc"]["top"] <= info["viewportH"] * 0.6
            return R(ok, info)

        r.check(g, "桌面文章侧栏 sticky：滚动到正文中段后 In this dispatch TOC / Dispatch details 仍固定在视口内可见", sticky_toc, "position:sticky 在整篇阅读过程中保持可见")

        # ---------------- Like ----------------
        def like_btn():
            return pg.locator(".article-actions button").nth(0)

        def api_likes():
            st, data = itv(BASE, f"/api/posts/{slug}")
            return (data or {}).get("likes") if st == 200 else None

        client_id_holder = {}

        def like_initial_and_toggle():
            base_ui = pg.evaluate(
                """() => { const b = document.querySelectorAll('.article-actions button')[0]; return { pressed: b?.getAttribute('aria-pressed'), label: b?.getAttribute('aria-label'), text: (b?.textContent || '').replace(/\\s+/g, ' ').trim() }; }"""
            )
            base_api = api_likes()
            like_btn().click()
            wait_js(pg, "() => document.querySelectorAll('.article-actions button')[0]?.getAttribute('aria-pressed') === 'true'", timeout=6000, desc="Like 激活")
            wait_until(lambda: api_likes() == base_api + 1, timeout=5, desc="API likes +1")
            pg.wait_for_timeout(150)
            after_ui = pg.evaluate(
                """() => { const b = document.querySelectorAll('.article-actions button')[0]; return { pressed: b?.getAttribute('aria-pressed'), label: b?.getAttribute('aria-label'), text: (b?.textContent || '').replace(/\\s+/g, ' ').trim(), likedFlag: localStorage.getItem('nectar.liked'), clientId: localStorage.getItem('nectar.clientId') }; }"""
            )
            client_id_holder["id"] = after_ui.get("clientId")
            ok = (
                base_ui["pressed"] == "false"
                and "Like this dispatch" in (base_ui["label"] or "")
                and "72 likes" in (base_ui["label"] or "")
                and base_api == 72
                and after_ui["pressed"] == "true"
                and "Unlike this dispatch" in (after_ui["label"] or "")
                and "73 likes" in (after_ui["label"] or "")
                and "Liked" in after_ui["text"] and "73" in after_ui["text"]
                and after_ui["likedFlag"] and slug in after_ui["likedFlag"]
                and after_ui["clientId"] and 6 <= len(after_ui["clientId"]) <= 80
            )
            return R(ok, {"before": base_ui, "after": after_ui, "apiLikes": api_likes()})

        r.check(g, "Like：初始 72/liked=false；点击后 aria-pressed=true、计数 73、API likes 72→73、localStorage clientId/liked 写入", like_initial_and_toggle, "UI 与 API 同步 +1")

        def like_persist_reload():
            pg.reload(wait_until="domcontentloaded")
            wait_ready(pg, "article")
            wait_js(pg, "() => document.querySelectorAll('.article-actions button')[0]?.getAttribute('aria-pressed') === 'true'", timeout=6000, desc="刷新后 Like 保持")
            pg.wait_for_timeout(150)
            ui = pg.evaluate(
                """() => { const b = document.querySelectorAll('.article-actions button')[0]; return { pressed: b?.getAttribute('aria-pressed'), text: (b?.textContent || '').replace(/\\s+/g, ' ').trim(), label: b?.getAttribute('aria-label'), clientId: localStorage.getItem('nectar.clientId') }; }"""
            )
            api = api_likes()
            ok = ui["pressed"] == "true" and "Liked" in ui["text"] and "73" in ui["text"] and "73 likes" in (ui["label"] or "") and api == 73 and ui["clientId"] == client_id_holder.get("id")
            return R(ok, {"ui": ui, "apiLikes": api})

        r.check(g, "Like 刷新后保持：aria-pressed=true、计数 73、API likes 仍为 73（刷新不重复切换）", like_persist_reload, "刷新后保持一致")

        def like_unlike():
            like_btn().click()
            wait_js(pg, "() => document.querySelectorAll('.article-actions button')[0]?.getAttribute('aria-pressed') === 'false'", timeout=6000, desc="取消 Like")
            wait_until(lambda: api_likes() == 72, timeout=5, desc="API likes 恢复 72")
            pg.wait_for_timeout(150)
            ui = pg.evaluate(
                """() => { const b = document.querySelectorAll('.article-actions button')[0]; return { pressed: b?.getAttribute('aria-pressed'), text: (b?.textContent || '').replace(/\\s+/g, ' ').trim(), label: b?.getAttribute('aria-label'), likedFlag: localStorage.getItem('nectar.liked'), toast: Array.from(document.querySelectorAll('.toast__msg')).map(t => t.textContent) }; }"""
            )
            flag_map = json.loads(ui["likedFlag"]) if ui["likedFlag"] else {}
            ok = (
                ui["pressed"] == "false"
                and "Like" in ui["text"] and "72" in ui["text"]
                and "Like this dispatch" in (ui["label"] or "") and "72 likes" in (ui["label"] or "")
                and slug not in flag_map
                and any("Like removed" in t for t in ui["toast"])
            )
            return R(ok, {"ui": ui, "apiLikes": api_likes()})

        r.check(g, "再次点击取消 Like：aria-pressed=false、计数回到 72、API likes 回到 72、localStorage 标记清除、toast Like removed", like_unlike, "恢复 72 且不污染")

        def restore_likes_cleanup():
            aid = client_id_holder.get("id") or pg.evaluate("() => localStorage.getItem('nectar.clientId')")
            cur = api_likes()
            if cur != 72 and aid:
                itv(BASE, f"/api/posts/{slug}/like", method="POST", body={"clientId": aid})
            return api_likes()

        cleaned_likes = restore_likes_cleanup()
        r.notes.append(f"Like 清理后 API likes={cleaned_likes}")

        # ---------------- Bookmark / Copy link ----------------
        def bookmark_flow():
            btn = pg.locator(".article-actions button").nth(1)
            btn.click()
            wait_js(pg, "() => document.querySelectorAll('.article-actions button')[1]?.getAttribute('aria-pressed') === 'true'", timeout=4000, desc="Bookmark 激活")
            wait_toast(pg, "Saved to your reading list.")
            pg.wait_for_timeout(100)
            info1 = pg.evaluate(
                """() => ({
                    pressed: document.querySelectorAll('.article-actions button')[1]?.getAttribute('aria-pressed'),
                    text: (document.querySelectorAll('.article-actions button')[1]?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    stored: localStorage.getItem('nectar.bookmarks'),
                })"""
            )
            pg.reload(wait_until="domcontentloaded")
            wait_ready(pg, "article")
            wait_js(pg, "() => document.querySelectorAll('.article-actions button')[1]?.getAttribute('aria-pressed') === 'true'", timeout=6000, desc="刷新后 Bookmark 保持")
            pg.wait_for_timeout(120)
            info2 = pg.evaluate(
                """() => ({
                    pressed: document.querySelectorAll('.article-actions button')[1]?.getAttribute('aria-pressed'),
                    text: (document.querySelectorAll('.article-actions button')[1]?.textContent || '').replace(/\\s+/g, ' ').trim(),
                })"""
            )
            pg.locator(".article-actions button").nth(1).click()
            wait_js(pg, "() => document.querySelectorAll('.article-actions button')[1]?.getAttribute('aria-pressed') === 'false'", timeout=4000, desc="取消 Bookmark")
            wait_toast(pg, "Removed from your reading list.")
            pg.wait_for_timeout(100)
            info3 = pg.evaluate(
                """() => ({
                    pressed: document.querySelectorAll('.article-actions button')[1]?.getAttribute('aria-pressed'),
                    text: (document.querySelectorAll('.article-actions button')[1]?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    stored: localStorage.getItem('nectar.bookmarks'),
                })"""
            )
            stored1 = json.loads(info1["stored"]) if info1["stored"] else []
            stored3 = json.loads(info3["stored"]) if info3["stored"] else []
            ok = (
                info1["pressed"] == "true" and info1["text"] == "Saved" and slug in stored1
                and info2["pressed"] == "true" and info2["text"] == "Saved"
                and info3["pressed"] == "false" and info3["text"] == "Save" and slug not in stored3
            )
            return R(ok, {"saved": info1, "afterReload": info2, "removed": info3})

        r.check(g, "Bookmark：点击后 Saved + toast + localStorage；刷新保持；再次点击恢复 Save 并移除本地记录", bookmark_flow, "本地书签切换与持久化正确")

        def copy_link():
            pg.locator(".article-actions button").nth(2).click()
            pg.wait_for_selector(".toast__msg", timeout=4000)
            pg.wait_for_timeout(200)
            info = pg.evaluate(
                """() => ({ toasts: Array.from(document.querySelectorAll('.toast__msg')).map(t => t.textContent), tone: Array.from(document.querySelectorAll('.toast')).map(t => t.className) })"""
            )
            ok_toast = any(("Link copied" in t or "Could not copy" in t) for t in info["toasts"])
            msg = next((t for t in info["toasts"] if "Link copied" in t or "Could not copy" in t), "")
            return R(ok_toast, {"message": msg, "toasts": info["toasts"], "tone": info["tone"]})

        r.check(g, "Copy link 点击后出现 toast（成功或降级错误提示）", copy_link, "出现复制结果 toast")

        def copy_link_success():
            # 重新点击，读取 toast 与剪贴板
            pg.locator(".article-actions button").nth(2).click()
            pg.wait_for_timeout(350)
            info = pg.evaluate(
                """async () => {
                    const toasts = Array.from(document.querySelectorAll('.toast__msg')).map(t => t.textContent);
                    let clip = null;
                    try { clip = await navigator.clipboard.readText(); } catch (e) { clip = 'ERR:' + e.message; }
                    return { toasts, clip, url: location.href };
                }"""
            )
            copied = any("Link copied to clipboard." in t for t in info["toasts"])
            if copied:
                ok = info["clip"] == info["url"]
                return R(ok, {"clipboardMatchesUrl": info["clip"] == info["url"], "url": info["url"], "clip": str(info["clip"])[:80]})
            # 若出现降级错误 toast，如实记录但不阻塞（仅当 toast 存在）
            degraded = any("Could not copy" in t for t in info["toasts"])
            if degraded:
                r.notes.append("Copy link 在当前无头环境下走降级路径并显示错误 toast：" + str(info["toasts"]))
                return R(True, {"degradedToast": info["toasts"], "clip": str(info["clip"])[:60]})
            return R(False, info)

        r.check(g, "Copy link 写入系统剪贴板且内容等于当前文章 URL（或如实记录降级 toast）", copy_link_success, "toast=Link copied to clipboard. 且剪贴板=URL")

        # ---------------- Related / Tags / Author ----------------
        def related_check():
            info = pg.evaluate(
                """() => Array.from(document.querySelectorAll('.article-related .post-card')).map(c => ({ href: c.querySelector('.post-card__link')?.getAttribute('href'), title: (c.querySelector('.post-card__title')?.textContent || '').trim() }))"""
            )
            exp = [f"/journal/{p['slug']}" for p in related_expected]
            ok = len(info) == 3 and [x["href"] for x in info] == exp and all(x["href"] != f"/journal/{slug}" for x in info)
            return R(ok, info)

        r.check(g, "Related 3 篇：不含当前文章，同游戏优先、顺序与规则一致", related_check, "3 篇且排除当前文章")

        def tags_flow():
            info = pg.evaluate(
                "() => Array.from(document.querySelectorAll('.article-tags .tag-chip')).map(a => ({ text: (a.textContent || '').trim(), href: a.getAttribute('href') }))"
            )
            ok_shape = [x["text"] for x in info] == post["tags"] and all(x["href"] == "/journal?q=" + urllib.parse.quote(x["text"]) for x in info)
            pg.locator(".article-tags .tag-chip").first.click()
            pg.wait_for_selector(".journal-page", timeout=8000)
            tag0 = post["tags"][0]
            tag_items = api_posts(BASE, q=tag0, limit=50)["items"]
            wait_cards(pg, ".journal-grid", [p["slug"] for p in tag_items])
            pg.wait_for_timeout(150)
            jinfo = pg.evaluate(
                "() => ({ input: document.querySelector('#journal-search')?.value, cards: document.querySelectorAll('.journal-grid .post-card').length })"
            )
            pg.go_back()
            wait_ready(pg, "article")
            wait_js(pg, "() => document.querySelectorAll('.article-related .post-card').length === 3", timeout=8000)
            ok = ok_shape and jinfo["input"] == tag0 and jinfo["cards"] == len(tag_items) and urllib.parse.urlparse(pg.url).path == f"/journal/{slug}"
            return R(ok, {"tags": info, "journal": jinfo, "expectedCount": len(tag_items)})

        r.check(g, "Tags：3 个标签 chip 链接为 /journal?q=<tag>；点击 Cover Story 跳 Journal 搜索并命中对应文章，返回文章", tags_flow, "tag 导航与筛选正确")

        def author_flow():
            info = pg.evaluate(
                """() => ({
                    name: (document.querySelector('.author-card__name')?.textContent || '').trim(),
                    role: (document.querySelector('.author-card__role')?.textContent || '').trim(),
                    bio: (document.querySelector('.author-card__bio')?.textContent || '').trim(),
                    href: document.querySelector('.author-card__link')?.getAttribute('href'),
                    text: (document.querySelector('.author-card__link')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                })"""
            )
            author_items = api_posts(BASE, q=post["author"], limit=50)["items"]
            pg.locator(".author-card__link").click()
            pg.wait_for_selector(".journal-page", timeout=8000)
            wait_cards(pg, ".journal-grid", [p["slug"] for p in author_items])
            pg.wait_for_timeout(150)
            j = pg.evaluate("() => ({ input: document.querySelector('#journal-search')?.value, cards: document.querySelectorAll('.journal-grid .post-card').length })")
            pg.go_back()
            wait_ready(pg, "article")
            wait_js(pg, "() => document.querySelectorAll('.article-related .post-card').length === 3", timeout=8000)
            ok = (
                info["name"] == "Mira Voss"
                and "Editor-at-Large" in info["role"]
                and len(info["bio"]) > 30
                and info["href"] == "/journal?q=Mira%20Voss"
                and "More from Mira Voss" in info["text"]
                and j["input"] == "Mira Voss"
                and j["cards"] == len(author_items) == 2
            )
            return R(ok, {"author": info, "journal": j, "expectedCount": len(author_items)})

        r.check(g, "作者卡：Mira Voss / Editor-at-Large / 简介；More from Mira Voss → /journal?q=Mira Voss 命中 2 篇", author_flow, "作者区完整且链接可用")

        # ---------------- Comments ----------------
        def comments_seed():
            wait_js(pg, "() => document.querySelectorAll('.comment-list > li').length === 2", timeout=8000)
            info = pg.evaluate(
                """() => ({
                    count: (document.querySelector('.comments__count')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    items: Array.from(document.querySelectorAll('.comment-list > li')).map(li => ({
                        author: (li.querySelector('.comment__author')?.textContent || '').trim(),
                        body: (li.querySelector('.comment__text')?.textContent || '').trim(),
                        time: li.querySelector('time')?.getAttribute('datetime'),
                    })),
                })"""
            )
            pg.locator(".comments").scroll_into_view_if_needed()
            pg.wait_for_timeout(380)
            r.shot(pg, "desktop-1440-article-comments.png", settle_ms=200)
            exp = [{"author": c["author"], "body": c["body"], "time": c["createdAt"]} for c in comments_api]
            ok = info["count"] == "2 notes" and info["items"] == exp and info["items"][0]["author"] == "Mono"
            return R(ok, {"count": info["count"], "authors": [i["author"] for i in info["items"]], "firstBody": info["items"][0]["body"][:50]})

        r.check(g, "评论：种子 2 条按最新在前显示（Mono、Aster），计数 2 notes，作者/正文/时间与 API 一致", comments_seed, "2 条种子评论完整")

        def post_comment(author, body):
            pg.locator("#comment-author").fill(author)
            pg.locator("#comment-body").fill(body)
            pg.locator(".comment-form button[type=submit]").click()

        def comments_validation():
            pg.locator("#comment-author").fill("")
            pg.locator("#comment-body").fill("")
            pg.locator(".comment-form button[type=submit]").click()
            pg.wait_for_selector("#comment-author-error", timeout=3000)
            e1 = pg.evaluate(
                """() => ({
                    author: (document.querySelector('#comment-author-error')?.textContent || '').trim(),
                    body: (document.querySelector('#comment-body-error')?.textContent || '').trim(),
                    count: (document.querySelector('.comments__count')?.textContent || '').trim(),
                    aria: [document.querySelector('#comment-author')?.getAttribute('aria-invalid'), document.querySelector('#comment-body')?.getAttribute('aria-invalid')],
                })"""
            )
            pg.locator("#comment-author").fill("A")
            pg.locator("#comment-body").fill("x")
            pg.locator(".comment-form button[type=submit]").click()
            pg.wait_for_timeout(120)
            e2 = pg.evaluate(
                "() => ({ author: !!document.querySelector('#comment-author-error'), body: !!document.querySelector('#comment-body-error'), count: document.querySelectorAll('.comment-list > li').length })"
            )
            pg.locator("#comment-author").fill("QA Tester")
            pg.locator("#comment-body").fill("")
            pg.locator(".comment-form button[type=submit]").click()
            pg.wait_for_timeout(120)
            e3 = pg.evaluate(
                "() => ({ authorErr: !!document.querySelector('#comment-author-error'), bodyErr: !!document.querySelector('#comment-body-error'), count: document.querySelectorAll('.comment-list > li').length })"
            )
            st, data = itv(BASE, f"/api/posts/{slug}/comments")
            api_count = len((data or {}).get("items", []))
            ok = (
                "at least 2 characters" in e1["author"]
                and "at least 2 characters" in e1["body"]
                and e1["aria"] == ["true", "true"]
                and "2 notes" in e1["count"]
                and e2["author"] and e2["body"] and e2["count"] == 2
                and not e3["authorErr"] and e3["bodyErr"] and e3["count"] == 2
                and api_count == 2
            )
            return R(ok, {"empty": e1, "oneChar": e2, "validAuthorOnly": e3, "apiCount": api_count})

        r.check(g, "评论校验：空提交/过短作者与正文均显示字段错误且不调用 API；合法作者+空正文仅正文报错", comments_validation, "校验错误展示且无副作用")

        note_text = f"E2E note {r.suffix} — the dormitory chapter is quietly wonderful."

        def comment_submit():
            post_comment("QA Tester", note_text)
            wait_js(pg, "(t) => (document.querySelector('.comment-list > li:first-child .comment__text')?.textContent || '').includes(t)", arg=note_text, timeout=6000, desc="新评论立即出现")
            pg.wait_for_timeout(150)
            info = pg.evaluate(
                """() => ({
                    firstAuthor: (document.querySelector('.comment-list > li:first-child .comment__author')?.textContent || '').trim(),
                    firstBody: (document.querySelector('.comment-list > li:first-child .comment__text')?.textContent || '').trim(),
                    count: (document.querySelector('.comments__count')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    success: (document.querySelector('.comment-form .form-msg--ok')?.textContent || '').trim(),
                    bodyValue: document.querySelector('#comment-body')?.value,
                })"""
            )
            st, data = itv(BASE, f"/api/posts/{slug}/comments")
            api_items = (data or {}).get("items", [])
            api_ok = st == 200 and api_items and api_items[0]["author"] == "QA Tester" and api_items[0]["body"] == note_text and (data or {}).get("total") == 3
            pg.reload(wait_until="domcontentloaded")
            wait_ready(pg, "article")
            wait_js(pg, "() => document.querySelectorAll('.comment-list > li').length === 3", timeout=8000, desc="刷新后 3 条评论")
            pg.wait_for_timeout(150)
            after = pg.evaluate(
                """() => ({
                    firstAuthor: (document.querySelector('.comment-list > li:first-child .comment__author')?.textContent || '').trim(),
                    firstBody: (document.querySelector('.comment-list > li:first-child .comment__text')?.textContent || '').trim(),
                    count: (document.querySelector('.comments__count')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                })"""
            )
            ok = (
                info["firstAuthor"] == "QA Tester"
                and note_text in info["firstBody"]
                and "3 notes" in info["count"]
                and "Note posted" in info["success"]
                and info["bodyValue"] == ""
                and api_ok
                and after["firstAuthor"] == "QA Tester"
                and note_text in after["firstBody"]
                and "3 notes" in after["count"]
            )
            return R(ok, {"ui": info, "apiTotal": (data or {}).get("total"), "afterReload": after})

        r.check(g, "合法评论提交：立即出现在列表首位、成功提示、API 可查（total 3）；刷新后仍保留", comment_submit, "评论端到端持久化")

        xss_body = '<img src=x onerror=window.__xss=1> <script>window.__xss=2</script> **not markdown**'

        def comment_xss():
            post_comment("QA XSS", xss_body)
            wait_js(pg, "() => (document.querySelector('.comment-list > li:first-child .comment__text')?.textContent || '').includes('<img src=x')", timeout=6000, desc="XSS 评论渲染为纯文本")
            pg.wait_for_timeout(250)
            info = pg.evaluate(
                """() => {
                    const li = document.querySelector('.comment-list > li:first-child');
                    return {
                        xss: window.__xss,
                        author: (li?.querySelector('.comment__author')?.textContent || '').trim(),
                        text: (li?.querySelector('.comment__text')?.textContent || ''),
                        html: li?.innerHTML || '',
                        imgs: li?.querySelectorAll('img').length,
                        scripts: li?.querySelectorAll('script').length,
                        strong: li?.querySelectorAll('.comment__text strong').length,
                        listImgs: document.querySelectorAll('.comment-list img, .comment-list script').length,
                        dialogs: document.querySelectorAll('[role="dialog"], [role="alertdialog"]').length,
                        count: (document.querySelector('.comments__count')?.textContent || '').trim(),
                    };
                }"""
            )
            st, data = itv(BASE, f"/api/posts/{slug}/comments")
            api_first = (data or {}).get("items", [{}])[0]
            api_ok = api_first.get("author") == "QA XSS" and api_first.get("body") == xss_body and (data or {}).get("total") == 4
            pg.reload(wait_until="domcontentloaded")
            wait_ready(pg, "article")
            wait_js(pg, "() => document.querySelectorAll('.comment-list > li').length === 4", timeout=8000, desc="刷新后 4 条评论")
            pg.wait_for_timeout(200)
            after = pg.evaluate(
                """() => ({
                    xss: window.__xss,
                    text: (document.querySelector('.comment-list > li:first-child .comment__text')?.textContent || ''),
                    listImgs: document.querySelectorAll('.comment-list img, .comment-list script').length,
                    count: (document.querySelector('.comments__count')?.textContent || '').trim(),
                })"""
            )
            ok = (
                info["xss"] is None
                and info["author"] == "QA XSS"
                and "<img src=x onerror=window.__xss=1>" in info["text"]
                and "<script>window.__xss=2</script>" in info["text"]
                and info["imgs"] == 0
                and info["scripts"] == 0
                and info["strong"] == 0
                and info["listImgs"] == 0
                and info["dialogs"] == 0
                and api_ok
                and after["xss"] is None
                and "<img src=x onerror=window.__xss=1>" in after["text"]
                and after["listImgs"] == 0
                and "4 notes" in after["count"]
            )
            return R(ok, {"firstRender": {k: info[k] for k in ("xss", "author", "imgs", "scripts", "strong", "listImgs", "dialogs", "count")}, "apiFirst": {"author": api_first.get("author"), "body": api_first.get("body")}, "afterReload": after})

        r.check(g, "XSS 评论（<img onerror>/<script>/**markdown**）渲染为纯文本：无 img/script/strong 注入、window.__xss 未定义、无弹窗；API 存原文；刷新仍安全", comment_xss, "XSS 无效且原文保留")

        def back_to_top():
            pg.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")
            pg.wait_for_timeout(300)
            pg.locator(".article-share button", has_text="Back to top").click()
            wait_js(pg, "() => window.scrollY < 5", timeout=4000, desc="Back to top 回到顶部")
            return R(True, {"scrollY": pg.evaluate("() => Math.round(window.scrollY)")})

        r.check(g, "文章尾部 Back to top 按钮平滑回到页面顶部（scrollY≈0）", back_to_top, "回到顶部")

        def final_images():
            st = ensure_all_images(pg)
            m = measure_overflow(pg)
            r.record_overflow("R-article-desktop", (1440, 900), f"/journal/{slug}", m, group=g)
            ok = st["loaded"] == st["total"] and not st["broken"] and st["fallbackCount"] == 0 and not st["incomplete"] and not m["docOverflow"] and not m["issues"]
            return R(ok, {"images": {k: st[k] for k in ("total", "loaded", "broken", "incomplete", "fallbackCount")}, "overflow": {"docOverflow": m["docOverflow"], "issues": m["issues"][:3]}})

        r.check(g, "文章页滚动后全部图片加载成功（无破图/fallback），桌面 1440 无横向溢出", final_images, "全部图片正常")
        r.diag_check(g, "R-article-desktop 会话", d)

    # 未知 slug
    with r.session("R-article-missing", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        d.allow_url("/api/posts/no-such-dispatch")
        s.goto("/journal/no-such-dispatch")
        pg.wait_for_selector(".article-missing", timeout=10000)
        pg.wait_for_timeout(200)
        info = pg.evaluate(
            """() => ({
                h1: (document.querySelector('.article-missing__title')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                eyebrow: (document.querySelector('.article-missing .eyebrow')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                text: (document.querySelector('.article-missing__text')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                title: document.title,
                h1Count: document.querySelectorAll('h1').length,
                links: Array.from(document.querySelectorAll('.article-missing__actions a')).map(a => ({ text: (a.textContent || '').replace(/\\s+/g, ' ').trim(), href: a.getAttribute('href') })),
                skeleton: !!document.querySelector('.article-skeleton'),
            })"""
        )
        pg.locator(".article-missing__actions a", has_text="Back to the Journal").click()
        pg.wait_for_selector(".journal-page", timeout=8000)
        after_path = urllib.parse.urlparse(pg.url).path
        ok = (
            "drifted off the wire" in info["h1"]
            and "404" in info["eyebrow"]
            and len(info["text"]) > 40
            and "Dispatch not found" in info["title"]
            and info["h1Count"] == 1
            and not info["skeleton"]
            and any(l["href"] == "/journal" for l in info["links"])
            and any(l["href"] == "/" for l in info["links"])
            and after_path == "/journal"
        )
        r.check(g, "未知文章 slug /journal/no-such-dispatch：设计好的 404 状态（非白屏/无 skeleton）、标题/文案/回 Journal/回首页入口可用", lambda: R(ok, {**info, "afterClickPath": after_path}), "ArticleMissing 页面完整，API 404 已豁免")
        r.diag_check(g, "R-article-missing 会话", d, extra_expected="未知 slug 的 API 404（/api/posts/no-such-dispatch）")

    # 第 3 篇 Penacony（HSR 特殊封面/内联图）
    with r.session("R-article-penacony", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        s.goto("/journal/penacony-after-dark")
        wait_ready(pg, "article")
        wait_js(pg, "() => !!document.querySelector('.md-figure img')", timeout=8000)

        def penacony_check():
            wait_js(pg, "() => { const i = document.querySelector('.article-cover__media img'); return !!i && i.complete && i.naturalWidth > 0; }", timeout=8000)
            pg.locator(".md-figure").scroll_into_view_if_needed()
            pg.wait_for_timeout(300)
            wait_js(pg, "() => { const i = document.querySelector('.md-figure img'); return !!i && i.complete && i.naturalWidth > 0; }", timeout=8000)
            pg.wait_for_timeout(150)
            info = pg.evaluate(
                """() => {
                    const cover = document.querySelector('.article-cover__media img');
                    const inline = document.querySelector('.md-figure img');
                    const fig = document.querySelector('.md-figure');
                    const capEl = fig?.querySelector('figcaption');
                    const next = fig?.nextElementSibling;
                    const cap = (capEl?.textContent || '').trim() || (next && next.tagName === 'P' ? (next.textContent || '').trim() : '');
                    return {
                        h1: (document.querySelector('.article-title')?.textContent || '').trim(),
                        coverSrc: cover?.getAttribute('src'),
                        coverNw: cover?.naturalWidth || 0,
                        inlineSrc: inline?.getAttribute('src'),
                        inlineNw: inline?.naturalWidth || 0,
                        inlineAlt: inline?.getAttribute('alt'),
                        cap: cap.trim(),
                        hasFigure: !!fig,
                        pill: (document.querySelector('.article-meta .game-pill')?.textContent || '').trim(),
                        author: (document.querySelector('.article-byline__name')?.textContent || '').trim(),
                        h2: document.querySelectorAll('#article-body h2.md-h2').length,
                        toc: document.querySelectorAll('.toc__link').length,
                        comments: (document.querySelector('.comments__count')?.textContent || '').trim(),
                        coverCaption: (document.querySelector('.article-cover__caption')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    };
                }"""
            )
            ok = (
                "Penacony After Dark" in info["h1"]
                and info["coverSrc"] == "/images/gallery/hsr-penacony.jpg" and info["coverNw"] > 0
                and info["inlineSrc"] == "/images/gallery/hsr-acheron.jpg" and info["inlineNw"] > 0
                and len(info["inlineAlt"]) > 5
                and len(info["cap"]) > 5
                and info["pill"] == "HSR"
                and info["author"] == "Sable Quinn"
                and info["h2"] == 3 and info["toc"] == 3
                and info["comments"] == "1 note"
                and ("Penacony" in info["coverCaption"] or "Golden" in info["coverCaption"])
            )
            return R(ok, info)

        r.check(g, "第 3 篇 penacony-after-dark：封面 hsr-penacony.jpg、内联图 hsr-acheron.jpg 均真实加载且有图注、HSR pill、3 h2/TOC、1 条评论", penacony_check, "封面/内联图路径正确且解码成功")
        r.diag_check(g, "R-article-penacony 会话", d)

    # 其他游戏（ZZZ）
    with r.session("R-article-zzz", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        s.goto("/journal/new-eridu-style-guide")
        wait_ready(pg, "article")
        wait_js(pg, "() => !!document.querySelector('.comments__empty')", timeout=8000)

        def zzz_check():
            wait_js(pg, "() => { const i = document.querySelector('.article-cover__media img'); return !!i && i.complete && i.naturalWidth > 0; }", timeout=8000)
            pg.locator(".md-figure").scroll_into_view_if_needed()
            pg.wait_for_timeout(300)
            wait_js(pg, "() => { const i = document.querySelector('.md-figure img'); return !!i && i.complete && i.naturalWidth > 0; }", timeout=8000)
            pg.wait_for_timeout(150)
            info = pg.evaluate(
                """() => {
                    const cover = document.querySelector('.article-cover__media img');
                    const inline = document.querySelector('.md-figure img');
                    return {
                        h1: (document.querySelector('.article-title')?.textContent || '').trim(),
                        coverSrc: cover?.getAttribute('src'), coverNw: cover?.naturalWidth || 0,
                        inlineSrc: inline?.getAttribute('src'), inlineNw: inline?.naturalWidth || 0,
                        pill: (document.querySelector('.article-meta .game-pill')?.textContent || '').trim(),
                        author: (document.querySelector('.article-byline__name')?.textContent || '').trim(),
                        empty: (document.querySelector('.comments__empty')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                        comments: (document.querySelector('.comments__count')?.textContent || '').trim(),
                    };
                }"""
            )
            ok = (
                "New Eridu Style Guide" in info["h1"]
                and info["coverSrc"] == "/images/gallery/zzz-cover.jpg" and info["coverNw"] > 0
                and info["inlineSrc"] == "/images/gallery/zzz-anby.jpg" and info["inlineNw"] > 0
                and info["pill"] == "ZZZ"
                and info["author"] == "Juno Park"
                and "No notes yet" in info["empty"]
                and info["comments"] == "0 notes"
            )
            return R(ok, info)

        r.check(g, "其他游戏文章 new-eridu-style-guide（ZZZ）：封面 zzz-cover.jpg、内联图 zzz-anby.jpg 加载、ZZZ pill、0 评论空态", zzz_check, "ZZZ 文章图片与空评论正常")
        r.diag_check(g, "R-article-zzz 会话", d)

    # 移动端文章页
    with r.session("R-article-mobile", viewport=(390, 844), has_touch=True, is_mobile=True) as s:
        pg, d = s.page, s.diag
        s.goto(f"/journal/{slug}")
        wait_ready(pg, "article")
        wait_js(pg, "() => { const i = document.querySelector('.article-cover__media img'); return !!i && i.complete && i.naturalWidth > 0; }", timeout=8000)
        pg.wait_for_timeout(200)
        r.shot(pg, "mobile-390-article-top.png", settle_ms=300)

        def mobile_layout():
            info = pg.evaluate(
                """() => {
                    const h1 = document.querySelector('.article-title').getBoundingClientRect();
                    const btns = Array.from(document.querySelectorAll('.article-actions button')).map(b => { const r = b.getBoundingClientRect(); return { left: Math.round(r.left), right: Math.round(r.right), top: Math.round(r.top), height: Math.round(r.height), text: (b.textContent || '').replace(/\\s+/g, ' ').trim() }; });
                    const p = document.querySelector('#article-body p');
                    const aside = document.querySelector('.article-aside');
                    const asideCS = aside ? getComputedStyle(aside) : null;
                    return {
                        vw: document.documentElement.clientWidth,
                        h1: { left: Math.round(h1.left), right: Math.round(h1.right), fontSize: getComputedStyle(document.querySelector('.article-title')).fontSize },
                        buttons: btns,
                        pFont: getComputedStyle(p).fontSize,
                        pLineHeight: getComputedStyle(p).lineHeight,
                        asideDisplay: asideCS ? asideCS.display : null,
                    };
                }"""
            )
            styles = ensure_all_images(pg)
            m = measure_overflow(pg)
            r.record_overflow("R-article-mobile", (390, 844), f"/journal/{slug}", m, group=g)
            ok = (
                info["h1"]["left"] >= 0 and info["h1"]["right"] <= 390
                and all(b["left"] >= 0 and b["right"] <= 390 and b["height"] >= 36 for b in info["buttons"])
                and float(info["pFont"].replace("px", "")) >= 15
                and styles["loaded"] == styles["total"] and not styles["broken"] and styles["fallbackCount"] == 0
                and not m["docOverflow"] and not m["issues"]
            )
            return R(ok, {"layout": info, "images": {k: styles[k] for k in ("total", "loaded", "broken", "fallbackCount")}, "overflow": {"docOverflow": m["docOverflow"], "issues": m["issues"][:3]}})

        r.check(g, "移动端（390）文章页：标题/操作按钮在视口内且触控高度≥36px、正文≥15px、所有图片加载、无横向溢出", mobile_layout, "布局完好、无溢出")
        r.diag_check(g, "R-article-mobile 会话", d)


# --------------------------------------------------------------------------
# GROUP W — 画廊 The Wall
# --------------------------------------------------------------------------

def wait_lightbox_counter(page, idx, total=37, timeout=5000):
    label = f"{idx:02d} / {total:02d}"
    wait_js(
        page,
        "(label) => ((document.querySelector('.lightbox__counter')?.textContent || '').replace(/\\s+/g, ' ').trim()) === label",
        arg=label,
        timeout=timeout,
        desc=f"Lightbox 计数 {label}",
    )


def wait_lightbox_image(page, src, timeout=6000):
    wait_js(
        page,
        "(src) => { const i = document.querySelector('.lightbox__media img'); return !!i && i.getAttribute('src') === src && i.complete && i.naturalWidth > 0; }",
        arg=src,
        timeout=timeout,
        desc=f"Lightbox 图片 {src} 加载",
    )


def group_W(r):
    g = "W"
    r.start_group(g, "画廊 The Wall（37 works、HSR/WuWa 过滤、Masonry、Lightbox 按钮/键盘/遮罩/Esc/URL 深链/焦点、移动端触摸）")
    all_items = api_gallery(BASE)["items"]
    by_id = {it["id"]: it for it in all_items}
    hsr_items = api_gallery(BASE, game="hsr")["items"]
    wuwa_items = api_gallery(BASE, game="wuwa")["items"]
    featured_items = [it for it in all_items if it.get("featured")]

    with r.session("W-gallery-desktop", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        s.goto("/gallery")
        wait_ready(pg, "gallery")
        wait_js(pg, "() => document.querySelectorAll('.wall-card').length === 37", timeout=10000, desc="Gallery 37 卡")

        def initial():
            info = pg.evaluate(
                """() => ({
                    count: document.querySelectorAll('.wall-card').length,
                    countText: (document.querySelector('.wall-toolbar__count')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    h1: (document.querySelector('.wall-head__title')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    h1Count: document.querySelectorAll('h1').length,
                    columns: getComputedStyle(document.querySelector('.wall-grid')).columnCount,
                    featured: document.querySelectorAll('.wall-card__featured').length,
                    portrait: document.querySelectorAll('.wall-card--portrait').length,
                    landscape: document.querySelectorAll('.wall-card--landscape').length,
                    firstLabel: document.querySelector('.wall-card')?.getAttribute('aria-label'),
                    ownership: (document.querySelector('.wall-head__ownership')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    pageTitle: document.title,
                })"""
            )
            ok = (
                info["count"] == 37
                and info["countText"] == "37 works"
                and info["h1"] == "The Wall"
                and info["h1Count"] == 1
                and info["columns"] == "4"
                and info["featured"] == len(featured_items)
                and info["portrait"] == 1
                and info["landscape"] == 36
                and "pgr-liv.jpg" in (pg.locator(".wall-card--portrait img").first.get_attribute("src") or "")
                and "Kuro Games" in info["ownership"] and "HoYoverse" in info["ownership"]
                and "Visual archive" in info["pageTitle"]
            )
            return R(ok, info)

        r.check(g, "初始 /gallery：37 works、h1=1、4 列 Masonry、6 个 Featured 徽标、仅 pgr-liv.jpg 为 portrait（1/36）、版权说明完整", initial, "37 works，4 列，1 portrait")

        def filters():
            out = {}
            pg.locator(".wall-toolbar .chip", has_text="HSR").click()
            wait_js(pg, "() => location.search.includes('game=hsr')", timeout=4000)
            wait_js(pg, "() => document.querySelectorAll('.wall-card').length === 7", timeout=8000, desc="HSR 7 张")
            pg.wait_for_timeout(120)
            out["hsr"] = pg.evaluate(
                """() => ({
                    cards: document.querySelectorAll('.wall-card').length,
                    labels: Array.from(document.querySelectorAll('.wall-card')).map(b => b.getAttribute('aria-label')),
                    srcs: Array.from(document.querySelectorAll('.wall-card img')).map(i => i.getAttribute('src')),
                    count: (document.querySelector('.wall-toolbar__count')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    search: location.search,
                })"""
            )
            pg.locator(".wall-toolbar .chip", has_text="WuWa").click()
            wait_js(pg, "() => location.search.includes('game=wuwa')", timeout=4000)
            wait_js(pg, "() => document.querySelectorAll('.wall-card').length === 8", timeout=8000, desc="WuWa 8 张")
            pg.wait_for_timeout(120)
            out["wuwa"] = pg.evaluate(
                "() => ({ cards: document.querySelectorAll('.wall-card').length, labels: Array.from(document.querySelectorAll('.wall-card')).map(b => b.getAttribute('aria-label')), count: (document.querySelector('.wall-toolbar__count')?.textContent || '').replace(/\\s+/g, ' ').trim() })"
            )
            pg.locator(".wall-toolbar .chip", has_text="All worlds").click()
            wait_js(pg, "() => !location.search.includes('game=')", timeout=4000)
            wait_js(pg, "() => document.querySelectorAll('.wall-card').length === 37", timeout=8000, desc="All 恢复 37")
            out["all"] = pg.evaluate("() => ({ cards: document.querySelectorAll('.wall-card').length, search: location.search, count: (document.querySelector('.wall-toolbar__count')?.textContent || '').replace(/\\s+/g, ' ').trim() })")
            ok = (
                out["hsr"]["cards"] == 7
                and all("— HSR" in x for x in out["hsr"]["labels"])
                and out["hsr"]["srcs"] == [it["src"] for it in hsr_items]
                and out["hsr"]["search"] == "?game=hsr"
                and "7 works" in out["hsr"]["count"] and "HSR" in out["hsr"]["count"]
                and out["wuwa"]["cards"] == 8
                and all("— WuWa" in x for x in out["wuwa"]["labels"])
                and "8 works" in out["wuwa"]["count"]
                and out["all"]["cards"] == 37 and out["all"]["search"] == "" and out["all"]["count"] == "37 works"
            )
            return R(ok, {"hsrCount": out["hsr"]["cards"], "hsrCountText": out["hsr"]["count"], "wuwaCount": out["wuwa"]["cards"], "wuwaCountText": out["wuwa"]["count"], "all": out["all"]})

        r.check(g, "游戏过滤：HSR → 7 张（全 HSR、顺序/图片 = API）、WuWa → 8 张、All worlds → 37 张，URL ?game= 同步", filters, "7 / 8 / 37 与 API 一致")

        def full_images():
            st = ensure_all_images(pg)
            scroll_to_top(pg)
            pg.wait_for_timeout(220)
            r.shot(pg, "desktop-1440-gallery.png", settle_ms=250)
            ok = st["total"] == 37 and st["loaded"] == 37 and not st["broken"] and not st["incomplete"] and st["fallbackCount"] == 0
            return R(ok, {k: st[k] for k in ("total", "loaded", "broken", "incomplete", "fallbackCount")})

        r.check(g, "滚动加载完整后 37 张作品图片全部解码成功：无破图、无 incomplete、无 .smart-img--fallback", full_images, "37/37 loaded")

        first = all_items[0]
        second = all_items[1]
        last = all_items[-1]

        def open_lightbox():
            pg.locator(".wall-card").first.click()
            pg.wait_for_selector(".lightbox__dialog", timeout=5000)
            wait_lightbox_counter(pg, 1)
            wait_lightbox_image(pg, first["src"])
            pg.wait_for_timeout(250)
            info = pg.evaluate(
                """() => {
                    const dlg = document.querySelector('.lightbox__dialog');
                    const img = document.querySelector('.lightbox__media img');
                    const src = document.querySelector('.lightbox__source');
                    const drect = dlg?.getBoundingClientRect();
                    return {
                        role: dlg?.getAttribute('role'),
                        modal: dlg?.getAttribute('aria-modal'),
                        label: dlg?.getAttribute('aria-label'),
                        counter: (document.querySelector('.lightbox__counter')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                        imgSrc: img?.getAttribute('src'),
                        imgNw: img?.naturalWidth || 0,
                        title: (document.querySelector('.lightbox__title')?.textContent || '').trim(),
                        caption: (document.querySelector('.lightbox__caption')?.textContent || '').trim(),
                        credit: (document.querySelector('.lightbox__credit')?.textContent || '').trim(),
                        pill: (document.querySelector('.lightbox__badges .game-pill')?.textContent || '').trim(),
                        sourceHref: src?.getAttribute('href'),
                        sourceTarget: src?.getAttribute('target'),
                        sourceRel: src?.getAttribute('rel'),
                        sourceText: (src?.textContent || '').replace(/\\s+/g, ' ').trim(),
                        url: location.pathname + location.search,
                        overflow: document.body.style.overflow,
                        focusInside: !!dlg && dlg.contains(document.activeElement),
                        focusCls: (document.activeElement?.className || '').toString(),
                        rect: drect ? { left: Math.round(drect.left), top: Math.round(drect.top), width: Math.round(drect.width), height: Math.round(drect.height) } : null,
                        closeLabel: document.querySelector('.lightbox__close')?.getAttribute('aria-label'),
                        prevLabel: document.querySelector('.lightbox__nav--prev')?.getAttribute('aria-label'),
                        nextLabel: document.querySelector('.lightbox__nav--next')?.getAttribute('aria-label'),
                    };
                }"""
            )
            r.shot(pg, "desktop-1440-lightbox.png", settle_ms=180)
            ok = (
                info["role"] == "dialog"
                and info["modal"] == "true"
                and first["title"] in (info["label"] or "")
                and "Image 1 of 37" in (info["label"] or "")
                and info["counter"] == "01 / 37"
                and info["imgSrc"] == first["src"] and info["imgNw"] > 0
                and info["title"] == first["title"]
                and info["caption"] == first["caption"]
                and info["credit"] == first["credit"]
                and info["pill"] == GAME_SHORT[first["game"]]
                and info["sourceHref"] == first["sourceUrl"]
                and info["sourceTarget"] == "_blank"
                and "noopener" in (info["sourceRel"] or "")
                and info["url"] == f"/gallery?image={first['id']}"
                and info["overflow"] == "hidden"
                and info["focusInside"]
                and info["closeLabel"] == "Close image viewer"
                and info["prevLabel"] == "Previous image"
                and info["nextLabel"] == "Next image"
            )
            return R(ok, info)

        r.check(g, "Lightbox 打开第 1 张：role=dialog/aria-modal、图片加载、标题/图注/credit/游戏 pill/Source 链接(target=_blank rel 含 noopener) 可见，计数 01/37，URL ?image=1，body 滚动锁定，焦点入内", open_lightbox, "dialog 语义与内容完整")

        def nav_and_wrap():
            out = {}
            pg.locator(".lightbox__nav--next").click()
            wait_lightbox_counter(pg, 2)
            wait_lightbox_image(pg, second["src"])
            pg.wait_for_timeout(120)
            out["next"] = pg.evaluate(
                "() => ({ counter: (document.querySelector('.lightbox__counter')?.textContent || '').replace(/\\s+/g, ' ').trim(), title: (document.querySelector('.lightbox__title')?.textContent || '').trim(), img: document.querySelector('.lightbox__media img')?.getAttribute('src'), url: location.pathname + location.search, nw: document.querySelector('.lightbox__media img')?.naturalWidth || 0 })"
            )
            pg.locator(".lightbox__nav--prev").click()
            wait_lightbox_counter(pg, 1)
            wait_lightbox_image(pg, first["src"])
            pg.locator(".lightbox__nav--prev").click()
            wait_lightbox_counter(pg, 37)
            wait_lightbox_image(pg, last["src"])
            pg.wait_for_timeout(120)
            out["wrapPrev"] = pg.evaluate(
                "() => ({ counter: (document.querySelector('.lightbox__counter')?.textContent || '').replace(/\\s+/g, ' ').trim(), title: (document.querySelector('.lightbox__title')?.textContent || '').trim(), img: document.querySelector('.lightbox__media img')?.getAttribute('src'), url: location.pathname + location.search, nw: document.querySelector('.lightbox__media img')?.naturalWidth || 0 })"
            )
            pg.locator(".lightbox__nav--next").click()
            wait_lightbox_counter(pg, 1)
            wait_lightbox_image(pg, first["src"])
            out["wrapNext"] = pg.evaluate("() => ({ counter: (document.querySelector('.lightbox__counter')?.textContent || '').replace(/\\s+/g, ' ').trim(), url: location.pathname + location.search })")
            ok = (
                out["next"]["counter"] == "02 / 37"
                and out["next"]["title"] == second["title"]
                and out["next"]["img"] == second["src"] and out["next"]["nw"] > 0
                and out["next"]["url"] == f"/gallery?image={second['id']}"
                and out["wrapPrev"]["counter"] == "37 / 37"
                and out["wrapPrev"]["title"] == last["title"]
                and out["wrapPrev"]["img"] == last["src"] and out["wrapPrev"]["nw"] > 0
                and out["wrapPrev"]["url"] == f"/gallery?image={last['id']}"
                and out["wrapNext"]["counter"] == "01 / 37"
                and out["wrapNext"]["url"] == f"/gallery?image={first['id']}"
            )
            return R(ok, out)

        r.check(g, "Lightbox 按钮切换与循环：next → 02/37、prev → 01/37、首张再 prev 回绕到 37/37、末张 next 回绕到 01/37，图片与 URL 同步", nav_and_wrap, "next/prev 与首尾回绕正确")

        def keyboard_and_close():
            out = {}
            pg.keyboard.press("ArrowRight")
            wait_lightbox_counter(pg, 2)
            wait_lightbox_image(pg, second["src"])
            out["right"] = pg.evaluate("() => ({ counter: (document.querySelector('.lightbox__counter')?.textContent || '').replace(/\\s+/g, ' ').trim(), title: (document.querySelector('.lightbox__title')?.textContent || '').trim(), url: location.pathname + location.search })")
            pg.keyboard.press("ArrowLeft")
            wait_lightbox_counter(pg, 1)
            wait_lightbox_image(pg, first["src"])
            out["left"] = pg.evaluate("() => ({ counter: (document.querySelector('.lightbox__counter')?.textContent || '').replace(/\\s+/g, ' ').trim(), url: location.pathname + location.search })")
            pg.keyboard.press("Escape")
            wait_js(pg, "() => !document.querySelector('.lightbox')", timeout=3000, desc="Esc 关闭 Lightbox")
            pg.wait_for_timeout(180)
            out["afterEsc"] = pg.evaluate(
                "() => ({ lightbox: !!document.querySelector('.lightbox'), overflow: document.body.style.overflow, url: location.pathname + location.search, imageParam: new URLSearchParams(location.search).has('image') })"
            )
            ok = (
                out["right"]["counter"] == "02 / 37" and out["right"]["title"] == second["title"] and out["right"]["url"] == f"/gallery?image={second['id']}"
                and out["left"]["counter"] == "01 / 37" and out["left"]["url"] == f"/gallery?image={first['id']}"
                and not out["afterEsc"]["lightbox"]
                and out["afterEsc"]["overflow"] != "hidden"
                and not out["afterEsc"]["imageParam"]
                and out["afterEsc"]["url"] == "/gallery"
            )
            return R(ok, out)

        r.check(g, "键盘 ArrowRight/ArrowLeft 切图并同步 URL；Esc 关闭 Lightbox、body 滚动恢复、?image 参数清除", keyboard_and_close, "←/→/Esc 全部生效")

        def backdrop_and_button_close():
            pg.locator(".wall-card").first.click()
            pg.wait_for_selector(".lightbox__dialog")
            wait_lightbox_counter(pg, 1)
            pg.wait_for_timeout(220)
            drect = pg.evaluate("() => { const r = document.querySelector('.lightbox__dialog').getBoundingClientRect(); return { left: r.left, top: r.top }; }")
            pg.mouse.click(5, 5)
            wait_js(pg, "() => !document.querySelector('.lightbox')", timeout=3000, desc="点击遮罩关闭 Lightbox")
            pg.wait_for_timeout(150)
            after_backdrop = pg.evaluate("() => ({ lightbox: !!document.querySelector('.lightbox'), overflow: document.body.style.overflow, url: location.pathname + location.search })")
            # 再用关闭按钮
            pg.locator(".wall-card").nth(2).click()
            pg.wait_for_selector(".lightbox__dialog")
            wait_lightbox_counter(pg, 3)
            pg.locator(".lightbox__close").click()
            wait_js(pg, "() => !document.querySelector('.lightbox')", timeout=3000, desc="关闭按钮关闭 Lightbox")
            pg.wait_for_timeout(150)
            after_btn = pg.evaluate("() => ({ lightbox: !!document.querySelector('.lightbox'), overflow: document.body.style.overflow, url: location.pathname + location.search })")
            ok = (
                drect["left"] > 5 and drect["top"] > 5
                and not after_backdrop["lightbox"] and after_backdrop["overflow"] != "hidden" and after_backdrop["url"] == "/gallery"
                and not after_btn["lightbox"] and after_btn["overflow"] != "hidden" and after_btn["url"] == "/gallery"
            )
            return R(ok, {"dialogOrigin": drect, "afterBackdrop": after_backdrop, "afterCloseButton": after_btn})

        r.check(g, "点击遮罩关闭 Lightbox（且按钮/标题区域不误关）与关闭按钮关闭均恢复 body 滚动并清理 URL", backdrop_and_button_close, "遮罩与关闭按钮均生效")

        def focus_trap():
            pg.locator(".wall-card").first.click()
            pg.wait_for_selector(".lightbox__dialog")
            pg.wait_for_timeout(200)
            inside = []
            for _ in range(8):
                pg.keyboard.press("Tab")
                inside.append(pg.evaluate("() => !!document.activeElement?.closest('.lightbox__dialog')"))
            pg.keyboard.press("Escape")
            wait_js(pg, "() => !document.querySelector('.lightbox')", timeout=3000)
            pg.wait_for_timeout(120)
            return R(all(inside) and len(inside) == 8, {"tabStopsInside": inside})

        r.check(g, "Lightbox Tab 焦点陷阱：8 次 Tab 焦点始终留在 dialog 内", focus_trap, "8/8 在 dialog 内")

        def deep_links():
            fifth = all_items[4]
            s.goto("/gallery?image=5")
            wait_ready(pg, "gallery")
            pg.wait_for_selector(".lightbox__dialog", timeout=8000)
            wait_lightbox_counter(pg, 5)
            wait_lightbox_image(pg, fifth["src"])
            pg.wait_for_timeout(150)
            out = {}
            out["direct"] = pg.evaluate(
                "() => ({ counter: (document.querySelector('.lightbox__counter')?.textContent || '').replace(/\\s+/g, ' ').trim(), title: (document.querySelector('.lightbox__title')?.textContent || '').trim(), img: document.querySelector('.lightbox__media img')?.getAttribute('src'), url: location.pathname + location.search, overflow: document.body.style.overflow })"
            )
            pg.keyboard.press("Escape")
            wait_js(pg, "() => !document.querySelector('.lightbox')", timeout=3000)
            pg.wait_for_timeout(150)
            out["afterEsc"] = pg.evaluate("() => ({ url: location.pathname + location.search, imageParam: new URLSearchParams(location.search).has('image'), overflow: document.body.style.overflow })")
            # 不存在的图片 id
            s.goto("/gallery?image=9999")
            wait_ready(pg, "gallery")
            wait_js(pg, "() => document.querySelectorAll('.wall-card').length === 37", timeout=8000)
            wait_js(pg, "() => !new URLSearchParams(location.search).has('image')", timeout=5000, desc="无效 image 参数被清理")
            out["invalidImage"] = pg.evaluate("() => ({ lightbox: !!document.querySelector('.lightbox'), url: location.pathname + location.search, cards: document.querySelectorAll('.wall-card').length })")
            # 从首页 Wall strip 点击进入对应 Lightbox
            s.goto("/")
            wait_ready(pg, "home")
            strip_href = pg.locator(".wall-strip__item").first.get_attribute("href")
            pg.locator(".wall-strip__item").first.click()
            pg.wait_for_selector(".lightbox__dialog", timeout=8000)
            wait_lightbox_counter(pg, 1)
            wait_lightbox_image(pg, first["src"])
            out["fromHome"] = {"stripHref": strip_href, **pg.evaluate("() => ({ url: location.pathname + location.search, title: (document.querySelector('.lightbox__title')?.textContent || '').trim() })")}
            pg.keyboard.press("Escape")
            wait_js(pg, "() => !document.querySelector('.lightbox')", timeout=3000)
            ok = (
                out["direct"]["counter"] == "05 / 37" and out["direct"]["title"] == fifth["title"] and out["direct"]["img"] == fifth["src"]
                and out["direct"]["url"] == "/gallery?image=5" and out["direct"]["overflow"] == "hidden"
                and out["afterEsc"]["url"] == "/gallery" and not out["afterEsc"]["imageParam"] and out["afterEsc"]["overflow"] != "hidden"
                and not out["invalidImage"]["lightbox"] and out["invalidImage"]["cards"] == 37 and out["invalidImage"]["url"] == "/gallery"
                and strip_href == "/gallery?image=1"
                and out["fromHome"]["url"] == "/gallery?image=1" and out["fromHome"]["title"] == first["title"]
            )
            return R(ok, out)

        r.check(g, "深链：直接打开 /gallery?image=5 自动打开第 5 张（05/37）且 Esc 清理参数；无效 image=9999 被优雅清除；首页 Wall strip 点击进入 /gallery?image=1 并打开对应 Lightbox", deep_links, "深链与首页入口联动正确")

        def unknown_game_empty():
            s.goto("/gallery?game=unknown")
            pg.wait_for_selector(".wall-page .state--empty", timeout=8000)
            pg.wait_for_timeout(120)
            info = pg.evaluate(
                """() => ({
                    title: (document.querySelector('.state--empty .state__title')?.textContent || '').trim(),
                    text: (document.querySelector('.state--empty .state__text')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    action: (document.querySelector('.state--empty .state__actions button')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    cards: document.querySelectorAll('.wall-card').length,
                })"""
            )
            pg.locator(".state--empty .state__actions button").click()
            wait_js(pg, "() => !location.search.includes('game=')", timeout=4000)
            wait_js(pg, "() => document.querySelectorAll('.wall-card').length === 37", timeout=8000)
            after = pg.evaluate("() => ({ url: location.pathname + location.search, cards: document.querySelectorAll('.wall-card').length })")
            ok = info["cards"] == 0 and "No artwork pinned here yet" in info["title"] and "Show all artwork" in info["action"] and after["cards"] == 37 and after["url"] == "/gallery"
            return R(ok, {"empty": info, "after": after})

        r.check(g, "未知游戏过滤 ?game=unknown：空状态 + Show all artwork 按钮恢复全部 37 张", unknown_game_empty, "空态与恢复可用")
        r.diag_check(g, "W-gallery-desktop 会话", d)

    with r.session("W-gallery-mobile", viewport=(390, 844), has_touch=True, is_mobile=True) as s:
        pg, d = s.page, s.diag
        s.goto("/gallery")
        wait_ready(pg, "gallery")
        wait_js(pg, "() => document.querySelectorAll('.wall-card').length === 37", timeout=10000)

        def mobile_gallery():
            cols = pg.evaluate("() => ({ columns: getComputedStyle(document.querySelector('.wall-grid')).columnCount, cards: document.querySelectorAll('.wall-card').length, vw: document.documentElement.clientWidth, sw: document.documentElement.scrollWidth })")
            st = ensure_all_images(pg)
            scroll_to_top(pg)
            pg.wait_for_timeout(220)
            r.shot(pg, "mobile-390-gallery.png", settle_ms=250)
            ok = cols["columns"] == "2" and cols["cards"] == 37 and cols["sw"] <= cols["vw"] and st["loaded"] == st["total"] and not st["broken"] and st["fallbackCount"] == 0
            return R(ok, {"columns": cols, "images": {k: st[k] for k in ("total", "loaded", "broken", "fallbackCount")}})

        r.check(g, "移动端（390）画廊：2 列 Masonry、37 张全部加载、无破图/fallback、无横向溢出", mobile_gallery, "2 列，37/37 loaded")

        def mobile_lightbox():
            out = {}
            pg.locator(".wall-card").first.tap()
            pg.wait_for_selector(".lightbox__dialog", timeout=5000)
            wait_lightbox_counter(pg, 1)
            wait_lightbox_image(pg, first["src"])
            pg.wait_for_timeout(250)
            r.shot(pg, "mobile-390-lightbox.png", settle_ms=180)
            out["open"] = pg.evaluate(
                """() => {
                    const dlg = document.querySelector('.lightbox__dialog');
                    const r = dlg.getBoundingClientRect();
                    const btn = (sel) => { const b = document.querySelector(sel); const br = b.getBoundingClientRect(); return { w: Math.round(br.width), h: Math.round(br.height) }; };
                    return {
                        role: dlg.getAttribute('role'), modal: dlg.getAttribute('aria-modal'),
                        rect: { left: Math.round(r.left), top: Math.round(r.top), width: Math.round(r.width), height: Math.round(r.height) },
                        counter: (document.querySelector('.lightbox__counter')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                        title: (document.querySelector('.lightbox__title')?.textContent || '').trim(),
                        imgNw: document.querySelector('.lightbox__media img')?.naturalWidth || 0,
                        overflow: document.body.style.overflow,
                        close: btn('.lightbox__close'), prev: btn('.lightbox__nav--prev'), next: btn('.lightbox__nav--next'),
                        vw: document.documentElement.clientWidth,
                    };
                }"""
            )
            pg.locator(".lightbox__nav--next").tap()
            wait_lightbox_counter(pg, 2)
            wait_lightbox_image(pg, second["src"])
            out["afterNext"] = pg.evaluate("() => ({ counter: (document.querySelector('.lightbox__counter')?.textContent || '').replace(/\\s+/g, ' ').trim(), title: (document.querySelector('.lightbox__title')?.textContent || '').trim() })")
            pg.locator(".lightbox__nav--prev").tap()
            wait_lightbox_counter(pg, 1)
            pg.locator(".lightbox__nav--prev").tap()
            wait_lightbox_counter(pg, 37)
            wait_lightbox_image(pg, last["src"])
            out["afterPrevWrap"] = pg.evaluate("() => ({ counter: (document.querySelector('.lightbox__counter')?.textContent || '').replace(/\\s+/g, ' ').trim(), title: (document.querySelector('.lightbox__title')?.textContent || '').trim() })")
            pg.locator(".lightbox__nav--next").tap()
            wait_lightbox_counter(pg, 1)
            pg.locator(".lightbox__close").tap()
            wait_js(pg, "() => !document.querySelector('.lightbox')", timeout=3000, desc="移动端关闭按钮")
            pg.wait_for_timeout(180)
            out["closed"] = pg.evaluate("() => ({ lightbox: !!document.querySelector('.lightbox'), overflow: document.body.style.overflow, url: location.pathname + location.search })")
            m = measure_overflow(pg)
            r.record_overflow("W-gallery-mobile", (390, 844), "/gallery (closed lightbox)", m, group=g)
            o = out["open"]
            ok = (
                o["role"] == "dialog" and o["modal"] == "true"
                and o["rect"]["left"] == 0 and o["rect"]["top"] == 0 and o["rect"]["width"] == 390 and o["rect"]["height"] == 844
                and o["counter"] == "01 / 37" and o["title"] == first["title"] and o["imgNw"] > 0
                and o["overflow"] == "hidden"
                and min(o["close"]["w"], o["close"]["h"], o["prev"]["w"], o["prev"]["h"], o["next"]["w"], o["next"]["h"]) >= 36
                and out["afterNext"]["counter"] == "02 / 37" and out["afterNext"]["title"] == second["title"]
                and out["afterPrevWrap"]["counter"] == "37 / 37" and out["afterPrevWrap"]["title"] == last["title"]
                and not out["closed"]["lightbox"] and out["closed"]["overflow"] != "hidden" and out["closed"]["url"] == "/gallery"
                and not m["docOverflow"] and not m["issues"]
            )
            return R(ok, out)

        r.check(g, "移动端 Lightbox：全屏 dialog（390×844）、点按 next/prev 切换与首尾回绕、关闭按钮关闭并恢复滚动；按钮触控尺寸≥36px", mobile_lightbox, "触摸切换/关闭可用")
        r.diag_check(g, "W-gallery-mobile 会话", d)


# --------------------------------------------------------------------------
# GROUP T — Studio
# --------------------------------------------------------------------------

def seed_slugs(token=None):
    st, data = itv(BASE, "/api/admin/posts", token=token) if token else (0, None)
    return [p["slug"] for p in (data or {}).get("items", [])]


def group_T(r):
    g = "T"
    r.start_group(g, "Studio（登录 gate、校验、封面选择、草稿/预览/编辑/发布/下线/重发/删除、401、登出、种子保护、移动端）")
    studio_slug = r.studio_slug
    studio_title = r.studio_title

    with r.session("T-studio-desktop", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        d.allow_url("/api/auth/login", {401})
        d.allow_url("/api/auth/me", {401})
        d.allow_url(f"/api/posts/{studio_slug}", {404})
        d.allow_url("/api/posts", {400})
        s.goto("/studio")
        pg.wait_for_selector(".studio-page--gate .gate", timeout=12000)
        pg.wait_for_timeout(500)
        r.shot(pg, "desktop-1440-studio-gate.png", settle_ms=200)

        def gate_ui():
            info = pg.evaluate(
                """() => ({
                    h1: (document.querySelector('.gate__title')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    h1Count: document.querySelectorAll('h1').length,
                    hint: (document.querySelector('.gate__hint')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    inputType: document.querySelector('#studio-passphrase')?.getAttribute('type'),
                    btn: (document.querySelector('.gate__form-el button[type=submit]')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    token: localStorage.getItem('nectar.token'),
                    rows: document.querySelectorAll('.studio-row').length,
                })"""
            )
            ok = (
                "Keeper of the keys" in info["h1"]
                and info["h1Count"] == 1
                and "Demo passphrase: honeycomb" in info["hint"]
                and info["inputType"] == "password"
                and "Unlock the studio" in info["btn"]
                and info["token"] is None
                and info["rows"] == 0
            )
            return R(ok, info)

        r.check(g, "未登录 /studio：显示 Keeper of the keys gate（h1=1、密码输入框、Demo passphrase: honeycomb），无 token、无列表", gate_ui, "gate 正常")

        def gate_errors():
            pg.locator(".gate__form-el button[type=submit]").click()
            pg.wait_for_selector("#studio-pass-error", timeout=3000)
            e1 = (pg.locator("#studio-pass-error").text_content() or "").strip()
            aria1 = pg.locator("#studio-passphrase").get_attribute("aria-invalid")
            pg.locator("#studio-passphrase").fill("wrong-pass")
            pg.locator(".gate__form-el button[type=submit]").click()
            wait_js(pg, "() => (document.querySelector('#studio-pass-error')?.textContent || '').includes('did not open the door')", timeout=5000, desc="错误口令提示")
            e2 = (pg.locator("#studio-pass-error").text_content() or "").strip()
            info = pg.evaluate("() => ({ token: localStorage.getItem('nectar.token'), gate: !!document.querySelector('.studio-page--gate'), rows: document.querySelectorAll('.studio-row').length })")
            ok = (
                "Enter the passphrase" in e1
                and aria1 == "true"
                and "did not open the door" in e2
                and info["token"] is None and info["gate"] and info["rows"] == 0
            )
            return R(ok, {"emptyError": e1, "emptyAria": aria1, "wrongError": e2, **info})

        r.check(g, "gate 校验：空提交提示 Enter the passphrase；错误口令提示 did not open the door；均无 token/无副作用", gate_errors, "两种错误提示正确，仍停留 gate")

        def login_success():
            pg.locator("#studio-passphrase").fill("honeycomb")
            pg.locator(".gate__form-el button[type=submit]").click()
            wait_js(pg, "() => document.querySelectorAll('.studio-row').length === 12 && !document.querySelector('.studio-row--skeleton')", timeout=12000, desc="登录后 12 行列表")
            wait_toast(pg, "Welcome back")
            pg.wait_for_timeout(250)
            info = pg.evaluate(
                """() => ({
                    h1: (document.querySelector('.studio-head__title')?.textContent || '').trim(),
                    h1Count: document.querySelectorAll('h1').length,
                    rows: document.querySelectorAll('.studio-row').length,
                    countText: (document.querySelector('.studio-list-head__count')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    pills: Array.from(document.querySelectorAll('.studio-row .status-pill')).map(p => (p.textContent || '').trim()),
                    thumbs: Array.from(document.querySelectorAll('.studio-row__thumb img')).slice(0, 12).map(i => ({ src: i.getAttribute('src'), nw: i.naturalWidth, loading: i.loading })),
                    token: localStorage.getItem('nectar.token'),
                    actions: Array.from(document.querySelectorAll('.studio-head__actions button')).map(b => (b.textContent || '').replace(/\\s+/g, ' ').trim()),
                    gate: !!document.querySelector('.studio-page--gate'),
                })"""
            )
            r.studio_token = info["token"]
            # 等首屏行缩略图加载
            wait_js(pg, "() => Array.from(document.querySelectorAll('.studio-row__thumb img')).slice(0, 4).every(i => i.complete && i.naturalWidth > 0)", timeout=6000)
            info["thumbsLoaded"] = pg.evaluate("() => Array.from(document.querySelectorAll('.studio-row__thumb img')).slice(0, 4).map(i => i.naturalWidth)")
            ok = (
                info["h1"] == "Studio" and info["h1Count"] == 1
                and info["rows"] == 12
                and "12 total" in info["countText"]
                and info["pills"] == ["Published"] * 12
                and all(t["nw"] > 0 for t in info["thumbs"][:4]) and all(t["loading"] == "lazy" for t in info["thumbs"])
                and bool(info["token"])
                and "New dispatch" in info["actions"] and "Log out" in info["actions"]
                and not info["gate"]
            )
            return R(ok, {k: info[k] for k in ("h1", "h1Count", "rows", "countText", "thumbsLoaded", "actions", "gate")} | {"tokenLen": len(info["token"] or ""), "allPublished": info["pills"] == ["Published"] * 12})

        r.check(g, "口令 honeycomb 登录：进入 Studio 工作台（h1=1、12 行种子文章全部 Published、封面缩略图加载、New dispatch/Log out、token 写入）", login_success, "12 行列表正常")

        def refresh_keeps_login():
            pg.reload(wait_until="domcontentloaded")
            wait_js(pg, "() => document.querySelectorAll('.studio-row').length === 12 && !document.querySelector('.studio-row--skeleton')", timeout=12000, desc="刷新后保持登录")
            pg.wait_for_timeout(150)
            info = pg.evaluate("() => ({ gate: !!document.querySelector('.studio-page--gate'), rows: document.querySelectorAll('.studio-row').length, token: !!localStorage.getItem('nectar.token') })")
            return R(info["token"] and not info["gate"] and info["rows"] == 12, info)

        r.check(g, "刷新 /studio 保持登录状态（不回到 gate，12 行仍在）", refresh_keeps_login, "会话持久")

        # 打开 New dispatch
        def open_new():
            pg.locator(".studio-head__actions button", has_text="New dispatch").click()
            pg.wait_for_timeout(350)
            info = pg.evaluate(
                """() => ({
                    eyebrow: (document.querySelector('.editor-head .eyebrow')?.textContent || '').trim(),
                    title: document.querySelector('#f-title')?.value,
                    slug: document.querySelector('#f-slug')?.value,
                    game: document.querySelector('#f-game')?.value,
                    status: document.querySelector('#f-status')?.value,
                    readTime: document.querySelector('#f-readTime')?.value,
                    author: document.querySelector('#f-author')?.value,
                    coverPath: (document.querySelector('.cover-field__path')?.textContent || '').trim(),
                    bodyRows: document.querySelector('#f-body')?.getAttribute('rows'),
                    saveText: (document.querySelector('.editor-actions button[type=submit]')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    selectedRows: document.querySelectorAll('.studio-row.is-selected').length,
                })"""
            )
            ok = (
                info["eyebrow"] == "New dispatch"
                and info["title"] == "" and info["slug"] == ""
                and info["game"] == "pgr" and info["status"] == "draft"
                and info["readTime"] == "5" and info["author"] == "Nectar Desk"
                and info["coverPath"] == "/images/gallery/pgr-cover.jpg"
                and info["bodyRows"] == "16"
                and "Save dispatch" in info["saveText"]
                and info["selectedRows"] == 0
            )
            return R(ok, info)

        r.check(g, "New dispatch：编辑器进入新建模式（空白标题/自动 slug、默认 game=pgr、status=draft、默认封面 pgr-cover.jpg、Body 16 行）", open_new, "默认表单值正确")

        def validation_empty():
            pg.locator(".editor-actions button[type=submit]").click()
            pg.wait_for_selector("#f-title-err", timeout=6000)
            pg.wait_for_timeout(250)
            info = pg.evaluate(
                """() => ({
                    banner: (document.querySelector('.form-banner--error')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                    titleErr: (document.querySelector('#f-title-err')?.textContent || '').trim(),
                    excerptErr: (document.querySelector('#f-excerpt-err')?.textContent || '').trim(),
                    bodyErr: (document.querySelector('#f-body-err')?.textContent || '').trim(),
                    aria: [document.querySelector('#f-title')?.getAttribute('aria-invalid'), document.querySelector('#f-excerpt')?.getAttribute('aria-invalid'), document.querySelector('#f-body')?.getAttribute('aria-invalid')],
                    errorCount: document.querySelectorAll('.editor-form .field__error').length,
                    rows: document.querySelectorAll('.studio-row').length,
                })"""
            )
            st, data = itv(BASE, "/api/admin/posts", token=r.studio_token)
            api_total = (data or {}).get("total")
            ok = (
                "Some fields need another look" in info["banner"]
                and len(info["titleErr"]) > 3 and len(info["excerptErr"]) > 3 and len(info["bodyErr"]) > 3
                and info["aria"] == ["true", "true", "true"]
                and info["errorCount"] >= 3
                and info["rows"] == 12
                and api_total == 12
            )
            return R(ok, {**info, "apiTotal": api_total})

        r.check(g, "空表单直接保存：API 400 字段校验错误映射到 title/excerpt/body（aria-invalid=true、banner 提示），未创建任何记录（仍 12 条）", validation_empty, "3 个字段错误 + 无副作用")

        def fill_draft():
            pg.locator("#f-title").fill(studio_title)
            slug = pg.locator("#f-slug").input_value()
            hint = norm_ws(pg.locator("#f-slug-hint").text_content() or "")
            pg.locator("#f-excerpt").fill("A short QA excerpt written by the end-to-end test bee to verify the studio workflow.")
            pg.locator("#f-game").select_option("wuwa")
            pg.locator("#f-tags").fill("QA, Field Notes, WuWa")
            pg.locator("#f-readTime").fill("4")
            pg.locator("#f-author").fill("QA Tester")
            pg.locator("#f-authorRole").fill("Guest Reviewer")
            pg.locator("#f-body").fill(r.studio_body)
            # 封面选择器
            pg.locator("#cover-field button", has_text="Choose from The Wall").click()
            pg.wait_for_selector("#cover-picker", timeout=5000)
            wait_js(pg, "() => document.querySelectorAll('#cover-picker .cover-option').length === 37", timeout=8000, desc="封面选择器 37 张")
            target_opt = pg.locator('#cover-picker .cover-option:has(img[src="/images/gallery/wuwa-jiyan.jpg"])')
            target_opt.scroll_into_view_if_needed()
            target_opt.click()
            wait_js(pg, "() => { const i = document.querySelector('.cover-field__preview img'); return !!i && i.getAttribute('src') === '/images/gallery/wuwa-jiyan.jpg' && i.complete && i.naturalWidth > 0; }", timeout=6000, desc="封面预览 wuwa-jiyan.jpg")
            pg.wait_for_timeout(150)
            info = pg.evaluate(
                """() => ({
                    slug: document.querySelector('#f-slug')?.value,
                    hint: (document.querySelector('#f-slug-hint')?.textContent || '').trim(),
                    selectedCount: document.querySelectorAll('#cover-picker .cover-option.is-selected').length,
                    selectedAria: document.querySelector('#cover-picker .cover-option.is-selected')?.getAttribute('aria-selected'),
                    selectedImg: document.querySelector('#cover-picker .cover-option.is-selected img')?.getAttribute('src'),
                    coverPath: (document.querySelector('.cover-field__path')?.textContent || '').trim(),
                    previewSrc: document.querySelector('.cover-field__preview img')?.getAttribute('src'),
                    previewNw: document.querySelector('.cover-field__preview img')?.naturalWidth || 0,
                    status: document.querySelector('#f-status')?.value,
                    game: document.querySelector('#f-game')?.value,
                })"""
            )
            ok = (
                slug == studio_slug
                and "Suggested from the title" in hint
                and info["slug"] == studio_slug
                and info["selectedCount"] == 1
                and info["selectedAria"] == "true"
                and info["selectedImg"] == "/images/gallery/wuwa-jiyan.jpg"
                and info["coverPath"] == "/images/gallery/wuwa-jiyan.jpg"
                and info["previewSrc"] == "/images/gallery/wuwa-jiyan.jpg"
                and info["previewNw"] > 0
                and info["status"] == "draft"
                and info["game"] == "wuwa"
            )
            # 收起图片选择器、清理临时提示并回到页面顶部后留一张清爽的编辑器证据截图
            pg.locator("#cover-field button", has_text="Hide gallery").click()
            dismiss_toasts(pg)
            scroll_to_top(pg)
            pg.wait_for_timeout(320)
            r.shot(pg, "desktop-1440-studio-editor.png", settle_ms=250)
            return R(ok, {"autoSlug": slug, "hint": hint, **info})

        r.check(g, "填写草稿：标题自动生成 slug；封面选择器 37 张可选、选中 wuwa-jiyan.jpg 后选中态(is-selected aria-selected=true)+预览路径/图片加载；其余字段写入", fill_draft, f"slug={studio_slug}，封面选中态正确")

        def save_draft():
            pg.locator(".editor-actions button[type=submit]").click()
            wait_toast(pg, "Draft saved.", timeout=8000)
            wait_js(pg, "() => document.querySelectorAll('.studio-row').length === 13", timeout=8000, desc="列表 13 行")
            wait_js(pg, "() => (document.querySelector('.editor-head .eyebrow')?.textContent || '').trim() === 'Editing dispatch'", timeout=5000, desc="进入编辑模式")
            pg.wait_for_timeout(250)
            row = pg.locator(".studio-row", has_text=f"QA Test Dispatch {r.suffix}")
            info = {
                "rowTitle": norm_ws(row.locator(".studio-row__title").text_content() or ""),
                "rowPill": norm_ws(row.locator(".status-pill").text_content() or ""),
                "rowSelected": "is-selected" in (row.get_attribute("class") or ""),
                "thumbSrc": row.locator(".studio-row__thumb img").get_attribute("src"),
                "thumbNw": row.locator(".studio-row__thumb img").evaluate("i => i.naturalWidth"),
                "editorEyebrow": norm_ws(pg.locator(".editor-head .eyebrow").text_content() or ""),
                "editorHeadPill": norm_ws(pg.locator(".editor-head__pills .status-pill").text_content() or ""),
                "lastSaved": norm_ws(pg.locator(".editor-head__saved").text_content() or ""),
                "formStatus": pg.locator("#f-status").input_value(),
                "formTitle": pg.locator("#f-title").input_value(),
                "formSlug": pg.locator("#f-slug").input_value(),
            }
            st, adm = itv(BASE, "/api/admin/posts", token=r.studio_token)
            items = (adm or {}).get("items", [])
            saved = next((p for p in items if p["slug"] == studio_slug), None)
            info["apiTotal"] = (adm or {}).get("total")
            info["apiItem"] = {k: (saved or {}).get(k) for k in ("slug", "title", "excerpt", "game", "tags", "readTime", "author", "authorRole", "cover", "status", "featured", "id", "likes", "views")}
            st_pub, pub = itv(BASE, f"/api/posts/{studio_slug}")
            st_list, lst = itv(BASE, "/api/posts?" + urllib.parse.urlencode({"q": studio_title}))
            info["publicDetail"] = st_pub
            info["publicSearchTotal"] = (lst or {}).get("total")
            ok = (
                info["rowTitle"] == studio_title
                and info["rowPill"] == "Draft"
                and info["rowSelected"]
                and info["thumbSrc"] == "/images/gallery/wuwa-jiyan.jpg" and info["thumbNw"] > 0
                and info["editorEyebrow"] == "Editing dispatch"
                and info["editorHeadPill"] == "Draft"
                and "Last saved" in info["lastSaved"]
                and info["formStatus"] == "draft"
                and info["formTitle"] == studio_title
                and info["formSlug"] == studio_slug
                and info["apiTotal"] == 13
                and saved is not None
                and info["apiItem"]["title"] == studio_title
                and info["apiItem"]["game"] == "wuwa"
                and info["apiItem"]["tags"] == ["QA", "Field Notes", "WuWa"]
                and info["apiItem"]["readTime"] == 4
                and info["apiItem"]["author"] == "QA Tester"
                and info["apiItem"]["authorRole"] == "Guest Reviewer"
                and info["apiItem"]["cover"] == "/images/gallery/wuwa-jiyan.jpg"
                and info["apiItem"]["status"] == "draft"
                and info["apiItem"]["featured"] is False
                and info["apiItem"]["likes"] == 0 and info["apiItem"]["views"] == 0
                and st_pub == 404
                and info["publicSearchTotal"] == 0
            )
            return R(ok, info)

        r.check(g, "保存草稿：toast Draft saved、列表新增第 13 行（Draft 状态/选中/封面缩略图）、编辑器转为 Editing dispatch；API 字段完整、公共 API 404、公共搜索 0 条", save_draft, "草稿保存且仅 Studio 可见")

        def preview_tab():
            pg.locator("#tab-preview").click()
            pg.wait_for_selector(".editor-preview", timeout=4000)
            pg.wait_for_timeout(200)
            info = pg.evaluate(
                """() => {
                    const pv = document.querySelector('.editor-preview');
                    return {
                        h2: (pv?.querySelector('h2')?.textContent || '').trim(),
                        h3: (pv?.querySelector('h3')?.textContent || '').trim(),
                        quote: (pv?.querySelector('blockquote')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                        listItems: Array.from(pv?.querySelectorAll('ul li') || []).map(li => (li.textContent || '').trim()),
                        strong: Array.from(pv?.querySelectorAll('strong') || []).map(s => s.textContent.trim()),
                        links: Array.from(pv?.querySelectorAll('a') || []).map(a => a.getAttribute('href')),
                        previewLabel: pv?.getAttribute('aria-label'),
                        tabSelected: document.querySelector('#tab-preview')?.getAttribute('aria-selected'),
                        h3Font: pv?.querySelector('h3') ? getComputedStyle(pv.querySelector('h3')).fontFamily : '',
                    };
                }"""
            )
            pg.locator("#tab-write").click()
            pg.wait_for_selector("#f-body", timeout=3000)
            body_val = pg.locator("#f-body").input_value()
            tabs = pg.evaluate("() => ({ write: document.querySelector('#tab-write')?.getAttribute('aria-selected'), preview: document.querySelector('#tab-preview')?.getAttribute('aria-selected') })")
            ok = (
                info["h2"] == "A field note from the test hive"
                and info["h3"] == "A smaller heading"
                and "A quiet quote from the QA desk." in info["quote"]
                and len(info["listItems"]) == 2
                and "bold" in " ".join(info["strong"]).lower()
                and "/journal" in info["links"] and "/gallery" in info["links"]
                and info["tabSelected"] == "true"
                and "Fraunces" in info["h3Font"]
                and "## A field note from the test hive" in body_val
                and tabs["write"] == "true" and tabs["preview"] == "false"
            )
            return R(ok, info | {"tabsAfter": tabs})

        r.check(g, "Preview tab：渲染 Markdown（h2/h3/blockquote/列表 2 项/粗体/内部链接）；切回 Write 保留正文", preview_tab, "预览 Markdown 渲染正确")

        revised_title = f"{studio_title} — Revised"
        revised_excerpt = "A short QA excerpt written by the end-to-end test bee to verify the studio workflow. Revised."

        def edit_save():
            pg.locator("#f-title").fill(revised_title)
            pg.locator("#f-excerpt").fill(revised_excerpt)
            pg.locator(".editor-actions button[type=submit]").click()
            wait_toast(pg, "Dispatch saved.", timeout=8000)
            wait_js(pg, "(t) => Array.from(document.querySelectorAll('.studio-row__title')).some(x => (x.textContent || '').trim() === t)", arg=revised_title, timeout=8000, desc="列表标题更新")
            pg.wait_for_timeout(200)
            row = pg.locator(".studio-row", has_text=f"QA Test Dispatch {r.suffix}")
            st, adm = itv(BASE, "/api/admin/posts", token=r.studio_token)
            saved = next((p for p in (adm or {}).get("items", []) if p["slug"] == studio_slug), None)
            st_pub, pub = itv(BASE, f"/api/posts/{studio_slug}")
            info = {
                "rowTitle": norm_ws(row.locator(".studio-row__title").text_content() or ""),
                "rowPill": norm_ws(row.locator(".status-pill").text_content() or ""),
                "apiTitle": (saved or {}).get("title"),
                "apiExcerpt": (saved or {}).get("excerpt"),
                "apiStatus": (saved or {}).get("status"),
                "slug": (saved or {}).get("slug"),
                "publicStatus": st_pub,
            }
            ok = (
                info["rowTitle"] == revised_title
                and info["rowPill"] == "Draft"
                and info["apiTitle"] == revised_title
                and info["apiExcerpt"] == revised_excerpt
                and info["apiStatus"] == "draft"
                and info["slug"] == studio_slug
                and st_pub == 404
            )
            return R(ok, info)

        r.check(g, "Edit 修改 title/excerpt 保存：列表/API 更新、slug 不变、仍为 Draft 且公共 404", edit_save, "编辑生效")

        pub_ctx = {"page": None}

        def get_pub():
            if pub_ctx["page"] is None:
                pub_ctx["page"] = s.new_page()
            return pub_ctx["page"]

        def publish():
            pg.locator("#f-status").select_option("published")
            pg.locator(".editor-actions button[type=submit]").click()
            wait_toast(pg, "Dispatch saved.", timeout=8000)
            wait_js(pg, "() => document.querySelectorAll('.studio-row').length === 13 && Array.from(document.querySelectorAll('.studio-row')).some(r => r.textContent.includes('QA Test Dispatch') && r.querySelector('.status-pill')?.textContent.trim() === 'Published')", timeout=8000, desc="行状态 Published")
            pg.wait_for_timeout(200)
            row = pg.locator(".studio-row", has_text=f"QA Test Dispatch {r.suffix}")
            info = {
                "rowPill": norm_ws(row.locator(".status-pill").text_content() or ""),
                "viewLink": row.locator('a.mini-btn[target="_blank"]').get_attribute("href"),
                "viewLiveLink": pg.locator(".editor-head a.btn", has_text="View live").get_attribute("href"),
            }
            st_pub, pub_api = itv(BASE, f"/api/posts/{studio_slug}")
            info["publicStatus"] = st_pub
            info["publicPost"] = {k: (pub_api or {}).get(k) for k in ("slug", "title", "excerpt", "status", "game", "cover", "tags", "readTime", "author", "authorRole")}
            # 公共 Journal 列表出现
            pub = get_pub()
            pub.goto(s.url(f"/journal?q={urllib.parse.quote(r.suffix)}"), wait_until="domcontentloaded")
            wait_ready(pub, "journal")
            wait_js(pub, "() => document.querySelectorAll('.journal-grid .post-card').length === 1", timeout=8000, desc="公共 Journal 命中新文章 1 篇")
            pub.wait_for_timeout(150)
            info["journal"] = pub.evaluate(
                "() => ({ href: document.querySelector('.journal-grid .post-card__link')?.getAttribute('href'), title: (document.querySelector('.journal-grid .post-card__title')?.textContent || '').trim(), count: (document.querySelector('.journal-head__count strong')?.textContent || '').trim() })"
            )
            # 公共文章页
            pub.goto(s.url(f"/journal/{studio_slug}"), wait_until="domcontentloaded")
            wait_ready(pub, "article")
            wait_js(pub, "() => { const i = document.querySelector('.article-cover__media img'); return !!i && i.complete && i.naturalWidth > 0; }", timeout=8000, desc="新文章封面加载")
            wait_js(pub, "() => document.querySelectorAll('.article-related .post-card').length === 3", timeout=8000)
            pub.wait_for_timeout(200)
            info["article"] = pub.evaluate(
                """() => {
                    const prose = document.querySelector('#article-body .prose');
                    const cover = document.querySelector('.article-cover__media img');
                    const h3 = prose?.querySelector('h3.md-h3');
                    const link = prose?.querySelector('a[href="/journal"]');
                    const p = prose?.querySelector('p');
                    const strongs = Array.from(prose?.querySelectorAll('strong') || []).map(s => (s.textContent || '').trim());
                    return {
                        h1: (document.querySelector('.article-title')?.textContent || '').trim(),
                        h1Count: document.querySelectorAll('h1').length,
                        pill: (document.querySelector('.article-meta .game-pill')?.textContent || '').trim(),
                        author: (document.querySelector('.article-byline__name')?.textContent || '').trim(),
                        role: (document.querySelector('.article-byline__role')?.textContent || '').trim(),
                        coverSrc: cover?.getAttribute('src'),
                        coverNw: cover?.naturalWidth || 0,
                        h2: (prose?.querySelector('h2.md-h2')?.textContent || '').trim(),
                        h3: (h3?.textContent || '').trim(),
                        h3Font: h3 ? getComputedStyle(h3).fontFamily : '',
                        h3Size: h3 ? getComputedStyle(h3).fontSize : '',
                        quote: (prose?.querySelector('blockquote.md-quote')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                        listItems: prose?.querySelectorAll('ul.md-list li').length || 0,
                        strong: strongs,
                        links: Array.from(prose?.querySelectorAll('a') || []).map(a => a.getAttribute('href')),
                        linkColor: link ? getComputedStyle(link).color : '',
                        pColor: p ? getComputedStyle(p).color : '',
                        linkDecoration: link ? getComputedStyle(link).textDecorationLine : '',
                        empty: (document.querySelector('.comments__empty')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                        related: document.querySelectorAll('.article-related .post-card').length,
                        tags: Array.from(document.querySelectorAll('.article-tags .tag-chip')).map(a => (a.textContent || '').trim()),
                        title: document.title,
                    };
                }"""
            )
            st_all, allpub = itv(BASE, "/api/posts?limit=50")
            info["publicTotal"] = (allpub or {}).get("total")
            ok = (
                info["rowPill"] == "Published"
                and info["viewLink"] == f"/journal/{studio_slug}"
                and info["viewLiveLink"] == f"/journal/{studio_slug}"
                and st_pub == 200
                and info["publicPost"]["title"] == revised_title
                and info["publicPost"]["status"] == "published"
                and info["publicPost"]["game"] == "wuwa"
                and info["publicPost"]["cover"] == "/images/gallery/wuwa-jiyan.jpg"
                and info["journal"]["href"] == f"/journal/{studio_slug}"
                and info["journal"]["title"] == revised_title
                and info["journal"]["count"] == "1"
                and info["article"]["h1"] == revised_title and info["article"]["h1Count"] == 1
                and info["article"]["pill"] == "WuWa"
                and info["article"]["author"] == "QA Tester" and info["article"]["role"] == "Guest Reviewer"
                and info["article"]["coverSrc"] == "/images/gallery/wuwa-jiyan.jpg" and info["article"]["coverNw"] > 0
                and info["article"]["h2"] == "A field note from the test hive"
                and info["article"]["h3"] == "A smaller heading"
                and "Fraunces" in info["article"]["h3Font"]
                and "A quiet quote from the QA desk." in info["article"]["quote"]
                and info["article"]["listItems"] == 2
                and "strong ink" in info["article"]["strong"]
                and "/journal" in info["article"]["links"] and "/gallery" in info["article"]["links"]
                and (info["article"]["linkColor"] != info["article"]["pColor"] or "underline" in (info["article"]["linkDecoration"] or ""))
                and "No notes yet" in info["article"]["empty"]
                and info["article"]["related"] == 3
                and info["article"]["tags"] == ["QA", "Field Notes", "WuWa"]
                and info["publicTotal"] == 13
            )
            return R(ok, {"row": {k: info[k] for k in ("rowPill", "viewLink", "viewLiveLink")}, "publicStatus": st_pub, "publicPost": info["publicPost"], "journal": info["journal"], "article": info["article"], "publicTotal": info["publicTotal"]})

        r.check(g, "发布：状态 published 保存 → 列表 Published + View/View live 链接；公共 Journal 搜索命中、文章页可访问且封面 wuwa-jiyan.jpg 加载；Markdown 含 h2/h3（Fraunces）/引用/列表/粗体/内部链接样式；0 评论空态；3 篇相关", publish, "草稿→发布全链路生效")

        def unpublish():
            pg.locator("#f-status").select_option("draft")
            pg.locator(".editor-actions button[type=submit]").click()
            wait_toast(pg, "Dispatch saved.", timeout=8000)
            wait_js(pg, "() => Array.from(document.querySelectorAll('.studio-row')).some(r => r.textContent.includes('QA Test Dispatch') && r.querySelector('.status-pill')?.textContent.trim() === 'Draft')", timeout=8000, desc="行状态回到 Draft")
            pg.wait_for_timeout(200)
            st_pub, _ = itv(BASE, f"/api/posts/{studio_slug}")
            st_all, allpub = itv(BASE, "/api/posts?limit=50")
            pub = get_pub()
            pub.goto(s.url(f"/journal/{studio_slug}"), wait_until="domcontentloaded")
            pub.wait_for_selector(".article-missing", timeout=8000)
            pub.wait_for_timeout(150)
            ui = pub.evaluate("() => ({ h1: (document.querySelector('.article-missing__title')?.textContent || '').replace(/\\s+/g, ' ').trim(), title: document.title })")
            row = pg.locator(".studio-row", has_text=f"QA Test Dispatch {r.suffix}")
            out = {"rowPill": norm_ws(row.locator(".status-pill").text_content() or ""), "publicStatus": st_pub, "publicTotal": (allpub or {}).get("total"), "missingUI": ui}
            ok = out["rowPill"] == "Draft" and st_pub == 404 and out["publicTotal"] == 12 and "drifted off the wire" in ui["h1"]
            return R(ok, out)

        r.check(g, "下线：切回 draft 保存 → 列表 Draft，公共 API 404、公共文章页显示设计好的 not-found、公共总数回到 12", unpublish, "下线后公共 404")

        def republish():
            pg.locator("#f-status").select_option("published")
            pg.locator(".editor-actions button[type=submit]").click()
            wait_toast(pg, "Dispatch saved.", timeout=8000)
            wait_js(pg, "() => Array.from(document.querySelectorAll('.studio-row')).some(r => r.textContent.includes('QA Test Dispatch') && r.querySelector('.status-pill')?.textContent.trim() === 'Published')", timeout=8000, desc="行状态再次 Published")
            st_pub, data = itv(BASE, f"/api/posts/{studio_slug}")
            return R(st_pub == 200 and (data or {}).get("status") == "published", {"publicStatus": st_pub, "status": (data or {}).get("status")})

        r.check(g, "再次发布（draft → published）：公共 API 恢复 200，列表 Published", republish, "可重复发布")

        def delete_flow():
            row = pg.locator(".studio-row", has_text=f"QA Test Dispatch {r.suffix}")
            row.locator(".mini-btn--danger").click()
            pg.wait_for_selector(".modal[role=alertdialog]", timeout=4000)
            pg.wait_for_timeout(200)
            modal = pg.evaluate(
                """() => {
                    const m = document.querySelector('.modal');
                    return {
                        role: m?.getAttribute('role'), modal: m?.getAttribute('aria-modal'),
                        title: (m?.querySelector('.modal__title')?.textContent || '').trim(),
                        text: (m?.querySelector('.modal__text')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                        buttons: Array.from(m?.querySelectorAll('.modal__actions button') || []).map(b => (b.textContent || '').replace(/\\s+/g, ' ').trim()),
                        focusInside: !!m && m.contains(document.activeElement),
                        overflow: document.body.style.overflow,
                    };
                }"""
            )
            # 取消
            pg.locator(".modal .btn--ghost", has_text="Keep it").click()
            wait_js(pg, "() => !document.querySelector('.modal')", timeout=3000, desc="取消删除关闭对话框")
            pg.wait_for_timeout(150)
            st_after_cancel, _ = itv(BASE, f"/api/posts/{studio_slug}")
            cancel_info = {"modalClosed": pg.locator(".modal").count() == 0, "publicStatus": st_after_cancel, "rows": pg.locator(".studio-row").count()}
            # 再次删除并确认
            row.locator(".mini-btn--danger").click()
            pg.wait_for_selector(".modal[role=alertdialog]")
            pg.wait_for_timeout(150)
            pg.locator(".modal .btn--danger").click()
            wait_js(pg, "() => !document.querySelector('.modal')", timeout=5000, desc="确认删除关闭对话框")
            wait_toast(pg, "was deleted", timeout=6000)
            wait_js(pg, "() => document.querySelectorAll('.studio-row').length === 12", timeout=8000, desc="删除后列表 12 行")
            pg.wait_for_timeout(250)
            after = pg.evaluate("() => ({ rows: document.querySelectorAll('.studio-row').length, qaRows: Array.from(document.querySelectorAll('.studio-row')).filter(r => (r.textContent || '').includes('QA Test Dispatch')).length })")
            st_pub, _ = itv(BASE, f"/api/posts/{studio_slug}")
            st_all, allpub = itv(BASE, "/api/posts?limit=50")
            st_qa, qapub = itv(BASE, "/api/posts?" + urllib.parse.urlencode({"q": studio_title}))
            adm_st, adm = itv(BASE, "/api/admin/posts", token=r.studio_token)
            result = {
                "modal": modal,
                "afterCancel": cancel_info,
                "afterDelete": after,
                "publicDetailStatus": st_pub,
                "publicTotal": (allpub or {}).get("total"),
                "publicSearchTotal": (qapub or {}).get("total"),
                "adminTotal": (adm or {}).get("total"),
                "adminHasSlug": any(p["slug"] == studio_slug for p in (adm or {}).get("items", [])),
            }
            ok = (
                modal["role"] == "alertdialog" and modal["modal"] == "true"
                and modal["title"] == "Delete this dispatch?"
                and revised_title in modal["text"]
                and modal["buttons"] == ["Keep it", "Delete dispatch"]
                and modal["focusInside"] and modal["overflow"] == "hidden"
                and cancel_info["modalClosed"] and st_after_cancel == 200 and cancel_info["rows"] == 13
                and after["rows"] == 12 and after["qaRows"] == 0
                and st_pub == 404
                and result["publicTotal"] == 12
                and result["publicSearchTotal"] == 0
                and result["adminTotal"] == 12
                and not result["adminHasSlug"]
            )
            return R(ok, result)

        r.check(g, "删除确认对话框（role=alertdialog aria-modal=true、标题/文案/按钮）：Keep it 取消不删除；再次删除确认 → 列表/API/公共全部移除（总数回 12、公共 404）", delete_flow, "取消保留、确认删除")

        def tamper_401():
            pg.evaluate("() => localStorage.setItem('nectar.token', 'tampered.invalid.token')")
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_selector(".studio-page--gate .gate", timeout=10000)
            pg.wait_for_timeout(250)
            info = pg.evaluate("() => ({ gate: !!document.querySelector('.studio-page--gate'), token: localStorage.getItem('nectar.token'), rows: document.querySelectorAll('.studio-row').length })")
            # 重新登录以继续登出测试
            pg.locator("#studio-passphrase").fill("honeycomb")
            pg.locator(".gate__form-el button[type=submit]").click()
            wait_js(pg, "() => document.querySelectorAll('.studio-row').length === 12", timeout=12000, desc="401 后重新登录")
            wait_toast(pg, "Welcome back")
            pg.wait_for_timeout(200)
            ok = info["gate"] and info["token"] is None and info["rows"] == 0
            return R(ok, {"afterTamperReload": info})

        r.check(g, "篡改 localStorage token 后刷新：/api/auth/me 返回 401 → 清除会话回到登录 gate；重新输入口令可恢复登录", tamper_401, "损坏 token 被拒绝并清会话")

        def logout():
            pg.locator(".studio-head__actions button", has_text="Log out").click()
            pg.wait_for_selector(".studio-page--gate .gate", timeout=5000)
            pg.wait_for_timeout(200)
            info1 = pg.evaluate("() => ({ gate: !!document.querySelector('.studio-page--gate'), token: localStorage.getItem('nectar.token'), toast: Array.from(document.querySelectorAll('.toast__msg')).map(t => t.textContent) })")
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_selector(".studio-page--gate .gate", timeout=8000)
            info2 = pg.evaluate("() => ({ gate: !!document.querySelector('.studio-page--gate'), token: localStorage.getItem('nectar.token') })")
            ok = info1["gate"] and info1["token"] is None and any("Signed out" in t for t in info1["toast"]) and info2["gate"] and info2["token"] is None
            return R(ok, {"afterLogout": info1, "afterReload": info2})

        r.check(g, "Logout：回到登录 gate、清除 token、toast Signed out；刷新后仍为 gate", logout, "登出彻底")

        if pub_ctx["page"] is not None:
            try:
                pub_ctx["page"].close()
            except Exception:  # noqa: BLE001
                pass

        def seeds_untouched():
            st, login = itv(BASE, "/api/auth/login", method="POST", body={"password": "honeycomb"})
            tok = (login or {}).get("token")
            st_a, adm = itv(BASE, "/api/admin/posts", token=tok)
            items = (adm or {}).get("items", [])
            slugs = [p["slug"] for p in items]
            statuses = {p["status"] for p in items}
            st_health, health = itv(BASE, "/api/health")
            st_pub, pub = itv(BASE, "/api/posts?limit=50&sort=latest")
            pub_slugs = [p["slug"] for p in (pub or {}).get("items", [])]
            qa_left = [p["slug"] for p in items if p["slug"].startswith("qa-") or p["title"].startswith("QA ")]
            counts = (health or {}).get("counts", {})
            ok = (
                st_a == 200 and (adm or {}).get("total") == 12
                and sorted(slugs) == sorted(SEED_SLUGS)
                and statuses == {"published"}
                and pub_slugs == SEED_SLUGS
                and not qa_left
                and counts.get("posts") == 12 and counts.get("drafts") == 0
            )
            return R(ok, {"adminTotal": (adm or {}).get("total"), "seedSlugsMatch": sorted(slugs) == sorted(SEED_SLUGS), "statuses": sorted(statuses), "qaLeft": qa_left, "counts": counts})

        r.check(g, "种子保护与清理：12 篇种子文章 slug/顺序/状态完好（全 published），无任何 QA 测试记录残留，health posts=12 drafts=0", seeds_untouched, "12 篇种子未改动")
        r.diag_check(g, "T-studio-desktop 会话", d, extra_expected="错误口令/损坏 token 的 401，及未发布 QA 文章的公共 404")

    # 清理保险：万一中间步骤失败，用 API 删除自建 QA 文章（绝不触碰种子）
    try:
        st, login = itv(BASE, "/api/auth/login", method="POST", body={"password": "honeycomb"})
        tok = (login or {}).get("token")
        if tok:
            st_a, adm = itv(BASE, "/api/admin/posts", token=tok)
            for p in (adm or {}).get("items", []):
                if p.get("slug") == studio_slug or (p.get("title") or "").startswith("QA Test Dispatch"):
                    itv(BASE, f"/api/posts/{p['id']}", method="DELETE", token=tok)
                    r.notes.append(f"清理保险触发：已通过 API 删除残留测试文章 id={p['id']} slug={p.get('slug')}")
    except Exception as exc:  # noqa: BLE001
        r.notes.append(f"Studio 清理保险异常：{exc}")

    with r.session("T-studio-mobile", viewport=(390, 844), has_touch=True, is_mobile=True) as s:
        pg, d = s.page, s.diag
        s.goto("/studio")
        pg.wait_for_selector(".studio-page--gate .gate", timeout=12000)
        pg.wait_for_timeout(300)
        r.shot(pg, "mobile-390-studio-gate.png", settle_ms=200)

        def mobile_gate_and_login():
            gate_info = pg.evaluate(
                """() => {
                    const gate = document.querySelector('.gate').getBoundingClientRect();
                    const input = document.querySelector('#studio-passphrase').getBoundingClientRect();
                    const btn = document.querySelector('.gate__form-el button[type=submit]').getBoundingClientRect();
                    return {
                        gate: { left: Math.round(gate.left), right: Math.round(gate.right), top: Math.round(gate.top), width: Math.round(gate.width) },
                        input: { left: Math.round(input.left), right: Math.round(input.right), height: Math.round(input.height) },
                        btn: { left: Math.round(btn.left), right: Math.round(btn.right), height: Math.round(btn.height) },
                        h1: document.querySelectorAll('h1').length,
                        sw: document.documentElement.scrollWidth, vw: document.documentElement.clientWidth,
                    };
                }"""
            )
            pg.locator("#studio-passphrase").fill("honeycomb")
            pg.locator(".gate__form-el button[type=submit]").tap()
            wait_js(pg, "() => document.querySelectorAll('.studio-row').length === 12 && !document.querySelector('.studio-row--skeleton')", timeout=12000, desc="移动端登录 12 行")
            wait_toast(pg, "Welcome back")
            pg.wait_for_timeout(250)
            info = pg.evaluate(
                """() => ({
                    rows: document.querySelectorAll('.studio-row').length,
                    listScroll: (() => { const l = document.querySelector('.studio-list'); return l ? { overflowY: getComputedStyle(l).overflowY, scrollH: l.scrollHeight, clientH: l.clientHeight } : null; })(),
                    headBtns: Array.from(document.querySelectorAll('.studio-head__actions button')).map(b => (b.textContent || '').replace(/\\s+/g, ' ').trim()),
                    gridCols: getComputedStyle(document.querySelector('.studio-grid')).gridTemplateColumns,
                })"""
            )
            ok = (
                gate_info["gate"]["left"] >= 0 and gate_info["gate"]["right"] <= 390
                and gate_info["input"]["left"] >= 0 and gate_info["input"]["right"] <= 390 and gate_info["input"]["height"] >= 40
                and gate_info["btn"]["left"] >= 0 and gate_info["btn"]["right"] <= 390 and gate_info["btn"]["height"] >= 40
                and gate_info["h1"] == 1 and gate_info["sw"] <= gate_info["vw"]
                and info["rows"] == 12
                and "New dispatch" in info["headBtns"] and "Log out" in info["headBtns"]
                and len(info["gridCols"].split()) == 1
            )
            return R(ok, {"gate": gate_info, **info})

        r.check(g, "移动端（390）Studio：gate 卡片/输入框/按钮在视口内（触控高度≥40px）；登录后单列布局、12 行列表可滚动", mobile_gate_and_login, "移动 gate 与登录列表正常")

        def mobile_editor():
            pg.locator(".studio-head__actions button", has_text="New dispatch").tap()
            pg.wait_for_selector("#f-title", timeout=5000)
            pg.wait_for_timeout(500)
            pg.locator("#f-title").fill("Mobile smoke draft")
            pg.locator("#f-excerpt").fill("Mobile smoke excerpt that is never saved during this smoke check.")
            pg.locator("#f-body").fill("## Mobile preview\n\n- one\n- two\n\n> quote\n\n**bold**")
            pg.locator("#tab-preview").tap()
            pg.wait_for_selector(".editor-preview h2", timeout=4000)
            pg.wait_for_timeout(200)
            pv = pg.evaluate(
                "() => ({ h2: (document.querySelector('.editor-preview h2')?.textContent || '').trim(), items: document.querySelectorAll('.editor-preview ul li').length, quote: (document.querySelector('.editor-preview blockquote')?.textContent || '').trim(), strong: (document.querySelector('.editor-preview strong')?.textContent || '').trim() })"
            )
            pg.locator("#tab-write").tap()
            pg.wait_for_selector("#f-body", timeout=3000)
            dismiss_toasts(pg)
            pg.evaluate("() => { const el = document.querySelector('.studio-editor'); window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 8); }")
            pg.wait_for_timeout(420)
            r.shot(pg, "mobile-390-studio-editor.png", settle_ms=250)
            info = pg.evaluate(
                """() => {
                    const ed = document.querySelector('.studio-editor').getBoundingClientRect();
                    const title = document.querySelector('#f-title').getBoundingClientRect();
                    const save = document.querySelector('.editor-actions button[type=submit]').getBoundingClientRect();
                    const vw = document.documentElement.clientWidth;
                    return {
                        editor: { left: Math.round(ed.left), right: Math.round(ed.right), width: Math.round(ed.width) },
                        title: { left: Math.round(title.left), right: Math.round(title.right), height: Math.round(title.height) },
                        save: { left: Math.round(save.left), right: Math.round(save.right), height: Math.round(save.height), text: (document.querySelector('.editor-actions button[type=submit]')?.textContent || '').replace(/\\s+/g, ' ').trim() },
                        vw, sw: document.documentElement.scrollWidth,
                        allSaveVisible: !!document.querySelector('.editor-actions button[type=submit]'),
                    };
                }"""
            )
            m = measure_overflow(pg)
            r.record_overflow("T-studio-mobile", (390, 844), "/studio (new dispatch editor)", m, group=g)
            ok = (
                pv["h2"] == "Mobile preview" and pv["items"] == 2 and pv["quote"] == "quote" and pv["strong"] == "bold"
                and info["editor"]["left"] >= 0 and info["editor"]["right"] <= 390
                and info["title"]["left"] >= 0 and info["title"]["right"] <= 390 and info["title"]["height"] >= 40
                and info["save"]["left"] >= 0 and info["save"]["right"] <= 390 and info["save"]["height"] >= 40
                and info["sw"] <= info["vw"]
                and not m["docOverflow"] and not m["issues"]
            )
            return R(ok, {"preview": pv, "layout": info, "overflow": {"docOverflow": m["docOverflow"], "issues": m["issues"][:3]}})

        r.check(g, "移动端 Studio 编辑器 smoke：New dispatch 可打开、表单可填、Preview 正常渲染、保存按钮/字段在视口内（触控≥40px）、无溢出（不保存、无副作用）", mobile_editor, "编辑器移动端可用")
        r.diag_check(g, "T-studio-mobile 会话", d)


# --------------------------------------------------------------------------
# GROUP X — 韧性与 UX
# --------------------------------------------------------------------------

def group_X(r):
    g = "X"
    r.start_group(g, "韧性（API 断网错误态+Retry、坏图回退、快速路由切换 12+ 次、reduced-motion、历史前进后退）")

    with r.session("X-home-api-abort", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        d.allow_url("/api/posts")
        pg.route("**/api/posts*", lambda route: route.abort())
        s.goto("/")
        pg.wait_for_selector(".home-error .state--error", timeout=10000)
        pg.wait_for_timeout(220)
        info = pg.evaluate(
            """() => ({
                error: !!document.querySelector('.home-error .state--error'),
                title: (document.querySelector('.home-error .state__title')?.textContent || '').trim(),
                text: (document.querySelector('.home-error .state__text')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                retry: (document.querySelector('.home-error .state__actions button')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                hero: document.querySelectorAll('.hero-card').length,
                skeleton: document.querySelectorAll('.hero-card--skeleton, .buzz--skeleton').length,
                role: document.querySelector('.home-error .state--error')?.getAttribute('role'),
                h1: document.querySelectorAll('h1').length,
            })"""
        )
        r.shot(pg, "desktop-1440-home-error-state.png", settle_ms=150)
        ok = (
            info["error"] and info["role"] == "alert"
            and "The hive is quiet right now" in info["title"]
            and len(info["text"]) > 20
            and "Reload the issue" in info["retry"]
            and info["hero"] == 0 and info["skeleton"] == 0 and info["h1"] == 1
        )
        r.record(g, "拦截 /api/posts 断网：首页显示友好错误态 + Retry 按钮（非无限骨架/白屏）", ok, "错误态标题 The hive is quiet right now + Reload the issue", info)
        pg.unroute("**/api/posts*")
        pg.locator(".home-error .state__actions button").click()
        wait_ready(pg, "home")
        pg.wait_for_timeout(200)
        rec = pg.evaluate(
            """() => ({
                hero: !!document.querySelector('.hero-card'),
                title: (document.querySelector('.hero-card__title')?.textContent || '').trim(),
                cards: document.querySelectorAll('.dispatches .bento .post-card').length,
                wall: document.querySelectorAll('.wall-strip__item').length,
                error: !!document.querySelector('.state--error'),
            })"""
        )
        ok = rec["hero"] and "The Long Winter of Babylonia" in rec["title"] and rec["cards"] == 7 and rec["wall"] == 6 and not rec["error"]
        r.record(g, "解除拦截后点击 Retry：首页恢复完整内容（hero/7 卡片/6 Wall）", ok, "内容恢复、错误态消失", rec)
        r.diag_check(g, "X-home-api-abort 会话", d, extra_expected="故意中止的 /api/posts 请求")

    with r.session("X-gallery-api-abort", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        d.allow_url("/api/gallery")
        pg.route("**/api/gallery*", lambda route: route.abort())
        s.goto("/gallery")
        pg.wait_for_selector(".wall-page .state--error", timeout=10000)
        pg.wait_for_timeout(200)
        info = pg.evaluate(
            """() => ({
                error: !!document.querySelector('.wall-page .state--error'),
                title: (document.querySelector('.wall-page .state__title')?.textContent || '').trim(),
                retry: (document.querySelector('.wall-page .state__actions button')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                cards: document.querySelectorAll('.wall-card').length,
                skeleton: document.querySelectorAll('.sk-wall, .wall-grid--loading').length,
            })"""
        )
        ok = info["error"] and "The wall is out of reach" in info["title"] and "Reload the wall" in info["retry"] and info["cards"] == 0 and info["skeleton"] == 0
        r.record(g, "拦截 /api/gallery 断网：画廊显示错误态 + Reload the wall（无无限 spinner/骨架）", ok, "错误态 + Retry 按钮", info)
        pg.unroute("**/api/gallery*")
        pg.locator(".wall-page .state__actions button").click()
        wait_js(pg, "() => document.querySelectorAll('.wall-card').length === 37", timeout=10000, desc="画廊 Retry 恢复 37 张")
        pg.wait_for_timeout(200)
        rec = pg.evaluate(
            "() => ({ cards: document.querySelectorAll('.wall-card').length, count: (document.querySelector('.wall-toolbar__count')?.textContent || '').replace(/\\s+/g, ' ').trim(), error: !!document.querySelector('.state--error') })"
        )
        ok = rec["cards"] == 37 and rec["count"] == "37 works" and not rec["error"]
        r.record(g, "解除画廊拦截后点击 Retry：恢复 37 张作品与计数", ok, "37 works 恢复", rec)
        r.diag_check(g, "X-gallery-api-abort 会话", d, extra_expected="故意中止的 /api/gallery 请求")

    with r.session("X-broken-hero-image", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        d.allow_url("/images/gallery/pgr-cover.jpg")
        pg.route("**/images/gallery/pgr-cover.jpg", lambda route: route.fulfill(status=404, content_type="text/plain", body="not found"))
        s.goto("/")
        pg.wait_for_selector(".hero-card", timeout=12000)
        pg.wait_for_selector(".hero-card__media .smart-img--fallback", timeout=8000)
        pg.wait_for_timeout(300)
        info = pg.evaluate(
            """() => {
                const fb = document.querySelector('.hero-card__media .smart-img--fallback');
                const img = document.querySelector('.hero-card__media img');
                const card = document.querySelector('.hero-card').getBoundingClientRect();
                return {
                    fallback: !!fb,
                    fallbackRole: fb?.getAttribute('role'),
                    fallbackLabel: fb?.getAttribute('aria-label'),
                    heroImgCount: document.querySelectorAll('.hero-card__media img').length,
                    brokenImgs: Array.from(document.images).filter(i => i.complete && i.naturalWidth === 0).length,
                    title: (document.querySelector('.hero-card__title')?.textContent || '').trim(),
                    cardHeight: Math.round(card.height),
                    fallbackBg: fb ? getComputedStyle(fb).backgroundImage.slice(0, 60) : null,
                };
            }"""
        )
        r.shot(pg, "desktop-1440-home-image-fallback.png", settle_ms=150)
        ok = (
            info["fallback"] and info["fallbackRole"] == "img" and len(info["fallbackLabel"] or "") > 5
            and info["heroImgCount"] == 0 and info["brokenImgs"] == 0
            and "The Long Winter of Babylonia" in info["title"]
            and info["cardHeight"] > 300
        )
        r.record(g, "拦截 pgr-cover.jpg 返回 404：hero 优雅回退到 .smart-img--fallback（role=img、无破图图标、无未捕获异常、标题 CTA 完好）", ok, "SmartImage fallback 生效，无 broken img", info)
        r.diag_check(g, "X-broken-hero-image 会话", d, extra_expected="故意 404 的 pgr-cover.jpg")

    with r.session("X-rapid-navigation", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        s.goto("/")
        wait_ready(pg, "home")
        steps = []

        def do_step(name, fn, ready_expr, timeout=7000):
            t0 = time.time()
            fn()
            try:
                pg.wait_for_function(ready_expr, timeout=timeout)
            except Exception as exc:  # noqa: BLE001
                steps.append({"step": name, "ok": False, "error": str(exc)[:120]})
                raise
            pg.wait_for_timeout(55)
            steps.append({"step": name, "ok": True, "ms": int((time.time() - t0) * 1000)})

        do_step("Home→Journal", lambda: pg.locator('.site-nav a.nav-link[href="/journal"]').click(), "() => !!document.querySelector('.journal-page')")
        do_step("Journal→Gallery", lambda: pg.locator('.site-nav a.nav-link[href="/gallery"]').click(), "() => !!document.querySelector('.wall-page')")
        do_step("Gallery→Studio", lambda: pg.locator('.site-nav a.nav-link[href="/studio"]').click(), "() => !!document.querySelector('.studio-page')")
        do_step("Studio→Home(logo)", lambda: pg.locator(".site-header a.logo").click(), "() => !!document.querySelector('.hero-card')")
        do_step("Home→Journal", lambda: pg.locator('.site-nav a.nav-link[href="/journal"]').click(), "() => !!document.querySelector('.journal-page')")
        do_step("Journal→Article", lambda: (pg.wait_for_selector(".journal-grid .post-card__link", timeout=5000), pg.locator(".journal-grid .post-card__link").first.click()), "() => !!document.querySelector('.article-page')")
        do_step("Article→Gallery", lambda: pg.locator('.site-nav a.nav-link[href="/gallery"]').click(), "() => !!document.querySelector('.wall-page')")
        do_step("Gallery→Home(logo)", lambda: pg.locator(".site-header a.logo").click(), "() => !!document.querySelector('.hero-card')")
        do_step("Home→Studio", lambda: pg.locator('.site-nav a.nav-link[href="/studio"]').click(), "() => !!document.querySelector('.studio-page')")
        do_step("Studio→Journal", lambda: pg.locator('.site-nav a.nav-link[href="/journal"]').click(), "() => !!document.querySelector('.journal-page')")
        do_step("Journal→Gallery", lambda: pg.locator('.site-nav a.nav-link[href="/gallery"]').click(), "() => !!document.querySelector('.wall-page')")
        do_step("Gallery→Journal", lambda: pg.locator('.site-nav a.nav-link[href="/journal"]').click(), "() => !!document.querySelector('.journal-page')")
        do_step(
            "Journal→Article(Penacony)",
            lambda: (pg.wait_for_selector('.journal-grid a.post-card__link[href="/journal/penacony-after-dark"]', timeout=6000), pg.locator('.journal-grid a.post-card__link[href="/journal/penacony-after-dark"]').click()),
            "() => { const h = document.querySelector('.article-title'); return !!h && (h.textContent || '').includes('Penacony After Dark'); }",
        )
        do_step("Article→Gallery(final)", lambda: pg.locator('.site-nav a.nav-link[href="/gallery"]').click(), "() => document.querySelectorAll('.wall-card').length === 37")
        pg.wait_for_timeout(500)
        final = pg.evaluate(
            """() => ({
                path: location.pathname,
                cards: document.querySelectorAll('.wall-card').length,
                count: (document.querySelector('.wall-toolbar__count')?.textContent || '').replace(/\\s+/g, ' ').trim(),
                skeleton: document.querySelectorAll('.sk-wall, .wall-grid--loading, .article-skeleton, .home-page[aria-busy="true"]').length,
                errors: document.querySelectorAll('.state--error').length,
                errorText: (document.querySelector('.state--error')?.textContent || '').slice(0, 80),
                wallCardsBroken: Array.from(document.querySelectorAll('.wall-card img')).filter(i => i.complete && i.naturalWidth === 0).length,
            })"""
        )
        ok = (
            len(steps) == 14 and all(x["ok"] for x in steps)
            and final["path"] == "/gallery" and final["cards"] == 37
            and final["count"] == "37 works"
            and final["skeleton"] == 0 and final["errors"] == 0
        )
        r.record(g, "快速路由切换 14 次（Home/Journal/Article/Gallery/Studio 交错）：全部到达、无卡在骨架、无错误态、最终 Gallery 正确显示 37 works", ok, "14 次切换成功，最终页面完整", final | {"steps": steps})
        r.record(g, "快速路由切换后无 pageerror / console error / 意外失败请求", len(d.page_errors) == 0 and len(d.console_errors) == 0 and len(d.failed) == 0, "0 个错误", {"pageErrors": d.page_errors[:3], "consoleErrors": d.console_errors[:3], "failed": d.failed[:3], "aborted": len(d.aborted), "bad": d.bad[:3]})
        r.diag_check(g, "X-rapid-navigation 会话", d)

    with r.session("X-reduced-motion", viewport=(1440, 900), reduced_motion="reduce") as s:
        pg, d = s.page, s.diag
        s.goto("/")
        wait_ready(pg, "home")
        pg.wait_for_timeout(200)
        home = pg.evaluate(
            """() => ({
                tickerAnim: getComputedStyle(document.querySelector('.ticker__track')).animationName,
                mainAnim: getComputedStyle(document.querySelector('.site-main > *')).animationName,
                reveals: Array.from(document.querySelectorAll('.reveal')).map(e => ({ opacity: getComputedStyle(e).opacity, anim: getComputedStyle(e).animationName })),
                h1: document.querySelectorAll('h1').length,
                heroNw: document.querySelector('.hero-card__media img')?.naturalWidth || 0,
            })"""
        )
        m_home = measure_overflow(pg)
        r.record_overflow("X-reduced-motion", (1440, 900), "/", m_home, group=g)
        ok_home = (
            home["tickerAnim"] == "none"
            and home["mainAnim"] == "none"
            and all(rv["opacity"] == "1" for rv in home["reveals"])
            and home["h1"] == 1 and home["heroNw"] > 0
            and not m_home["docOverflow"] and not m_home["issues"]
        )
        r.record(g, "reduced-motion：首页动画禁用（ticker/页面进入）、所有 reveal 默认可见 opacity=1、布局完好无溢出", ok_home, "动画 none、opacity=1、无溢出", {"home": home | {"revealCount": len(home["reveals"])}, "overflow": {"docOverflow": m_home["docOverflow"], "issues": m_home["issues"][:3]}})
        s.goto("/journal/the-long-winter-of-babylonia")
        wait_ready(pg, "article")
        pg.evaluate("() => window.scrollTo(0, document.documentElement.scrollHeight)")
        pg.wait_for_timeout(320)
        art = pg.evaluate(
            """() => { const el = document.querySelector('.reading-progress__bar'); return { h1: (document.querySelector('.article-title')?.textContent || '').trim(), progress: el ? new DOMMatrixReadOnly(getComputedStyle(el).transform).a : null, revealOpacity: Array.from(document.querySelectorAll('.reveal')).map(e => getComputedStyle(e).opacity) }; }"""
        )
        m_art = measure_overflow(pg)
        r.record_overflow("X-reduced-motion", (1440, 900), "/journal/the-long-winter-of-babylonia", m_art, group=g)
        ok_art = "The Long Winter of Babylonia" in art["h1"] and art["progress"] is not None and art["progress"] >= 0.97 and all(x == "1" for x in art["revealOpacity"]) and not m_art["docOverflow"] and not m_art["issues"]
        r.record(g, "reduced-motion：文章页布局完好、进度条仍工作到 100%、内容可见、无溢出", ok_art, "布局完好且进度条有效", {"article": art, "overflow": {"docOverflow": m_art["docOverflow"], "issues": m_art["issues"][:3]}})
        s.goto("/gallery")
        wait_ready(pg, "gallery")
        wait_js(pg, "() => document.querySelectorAll('.wall-card').length === 37", timeout=8000)
        pg.locator(".wall-card").first.click()
        pg.wait_for_selector(".lightbox__dialog", timeout=4000)
        pg.wait_for_timeout(150)
        gal = {"lightboxOpen": True, "cards": pg.locator(".wall-card").count()}
        pg.keyboard.press("Escape")
        wait_js(pg, "() => !document.querySelector('.lightbox')", timeout=3000)
        m_gal = measure_overflow(pg)
        r.record_overflow("X-reduced-motion", (1440, 900), "/gallery", m_gal, group=g)
        ok_gal = gal["cards"] == 37 and not m_gal["docOverflow"] and not m_gal["issues"]
        r.record(g, "reduced-motion：画廊布局完好、Lightbox 开关正常、无溢出", ok_gal, "布局与交互正常", {"gallery": gal, "overflow": {"docOverflow": m_gal["docOverflow"], "issues": m_gal["issues"][:3]}})
        r.diag_check(g, "X-reduced-motion 会话", d)

    with r.session("X-history-article", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        s.goto("/")
        wait_ready(pg, "home")
        pg.locator(".buzz__list a.post-card__link").first.click()
        pg.wait_for_selector(".article-title", timeout=10000)
        first_path = urllib.parse.urlparse(pg.url).path
        first_title = norm_ws(pg.locator(".article-title").text_content() or "")
        pg.go_back()
        wait_ready(pg, "home")
        back_info = {"path": urllib.parse.urlparse(pg.url).path, "hero": pg.locator(".hero-card").count()}
        pg.go_forward()
        pg.wait_for_selector(".article-title", timeout=8000)
        fwd_title = norm_ws(pg.locator(".article-title").text_content() or "")
        ok = first_path == "/journal/the-long-winter-of-babylonia" and back_info["path"] == "/" and back_info["hero"] == 1 and fwd_title == first_title
        r.record(g, "浏览器历史：首页 → 文章 → 后退回首页 → 前进回文章，标题与页面恢复正确", ok, "前进后退恢复正确", {"firstPath": first_path, "back": back_info, "forwardTitle": fwd_title[:50]})
        r.diag_check(g, "X-history-article 会话", d)


# --------------------------------------------------------------------------
# GROUP V — 响应式
# --------------------------------------------------------------------------

def group_V(r):
    g = "V"
    r.start_group(g, "响应式（7 视口 × 6 页面无横向溢出与越界元素；360/768/1024 断点；触控尺寸与移动可读性）")

    for w, h in VIEWPORTS:
        with r.session(f"V-{w}x{h}", viewport=(w, h)) as s:
            pg, d = s.page, s.diag
            label = f"V-{w}x{h}"
            for path, sel in RESPONSIVE_PAGES:
                def run_page(path=path, sel=sel):
                    s.goto(path)
                    pg.wait_for_selector(sel, state="visible", timeout=15000)
                    if path == "/":
                        wait_ready(pg, "home")
                    elif path == "/journal":
                        wait_ready(pg, "journal")
                        wait_js(pg, "() => document.querySelectorAll('.journal-grid .post-card').length === 9", timeout=10000, desc="journal 9 cards")
                    elif path.startswith("/journal/"):
                        wait_ready(pg, "article")
                        wait_js(pg, "() => document.querySelectorAll('.article-related .post-card').length === 3", timeout=10000, desc="article related 3")
                    elif path == "/gallery":
                        wait_ready(pg, "gallery")
                        wait_js(pg, "() => document.querySelectorAll('.wall-card').length === 37", timeout=10000, desc="gallery 37")
                    elif path == "/studio":
                        wait_ready(pg, "studio_gate")
                    elif path == "/this-does-not-exist":
                        wait_ready(pg, "notfound")
                    pg.wait_for_timeout(180)
                    res = measure_overflow(pg)
                    r.overflow["tested"].append({"viewport": f"{w}x{h}", "url": path, "session": label, "docOverflow": res["docOverflow"], "scrollWidth": res["docScrollWidth"], "clientWidth": res["docClientWidth"], "issues": res["issues"]})
                    bad = bool(res["docOverflow"]) or bool(res["issues"])
                    if bad:
                        r.overflow["violations"].append(r.overflow["tested"][-1])
                    return R(not bad, {"scrollWidth": res["docScrollWidth"], "clientWidth": res["docClientWidth"], "issues": res["issues"][:6]})

                r.check(g, f"{label} {path}：scrollWidth ≤ clientWidth 且无越界可见元素", run_page, "无横向溢出")
            r.diag_check(g, label + " 会话", d)

    # 断点：header 行为
    def header_breakpoint(vw, vh, expect_burger, expect_nav, expect_join):
        with r.session(f"V-header-{vw}", viewport=(vw, vh)) as s:
            pg, d = s.page, s.diag
            s.goto("/")
            wait_ready(pg, "home")
            info = pg.evaluate(
                """() => {
                    const vis = (sel) => { const el = document.querySelector(sel); if (!el) return false; const cs = getComputedStyle(el); const r = el.getBoundingClientRect(); return cs.display !== 'none' && cs.visibility !== 'hidden' && r.width > 0 && r.height > 0; };
                    const logo = document.querySelector('.site-header a.logo').getBoundingClientRect();
                    const burger = document.querySelector('.burger').getBoundingClientRect();
                    const search = document.querySelector('.search-trigger').getBoundingClientRect();
                    return {
                        burger: vis('.burger'), nav: vis('.site-nav'), join: vis('.header-join'),
                        logo: { left: Math.round(logo.left), right: Math.round(logo.right) },
                        search: { left: Math.round(search.left), right: Math.round(search.right), w: Math.round(search.width), h: Math.round(search.height) },
                        burgerRect: { left: Math.round(burger.left), right: Math.round(burger.right), w: Math.round(burger.width), h: Math.round(burger.height) },
                        overlaps: !(logo.right <= search.left + 1 || search.right <= logo.left + 1) || !(search.right <= burger.left + 1 || burger.right <= search.left + 1),
                        vw: document.documentElement.clientWidth, sw: document.documentElement.scrollWidth,
                    };
                }"""
            )
            ok = info["burger"] == expect_burger and info["nav"] == expect_nav and info["join"] == expect_join and info["sw"] <= info["vw"]
            if vw <= 400:
                ok = ok and info["search"]["left"] >= 0 and info["burgerRect"]["right"] <= info["vw"] and info["search"]["w"] >= 40 and info["search"]["h"] >= 40 and not info["overlaps"]
            d_check = None
            try:
                r.diag_check(g, f"V-header-{vw} 会话", d)
            except Exception:  # noqa: BLE001
                pass
            return R(ok, info)

    r.check(g, "断点 360：burger 可见、桌面导航/Join 隐藏；logo/search/burger 不重叠且在视口内（触控≥40px）", lambda: header_breakpoint(360, 800, True, False, False), "burger 模式且不拥挤")
    r.check(g, "断点 768：burger 可见、桌面 nav 与 Join the hive 隐藏", lambda: header_breakpoint(768, 1024, True, False, False), "burger 模式")
    r.check(g, "断点 1024：桌面导航与 Join the hive 可见、burger 隐藏", lambda: header_breakpoint(1024, 768, False, True, True), "桌面导航模式")

    with r.session("V-touch-390", viewport=(390, 844), has_touch=True, is_mobile=True) as s:
        pg, d = s.page, s.diag
        s.goto("/")
        wait_ready(pg, "home")

        def touch_targets():
            home = pg.evaluate(
                """() => {
                    const size = (sel) => { const el = document.querySelector(sel); if (!el) return null; const r = el.getBoundingClientRect(); return { w: Math.round(r.width), h: Math.round(r.height) }; };
                    return {
                        burger: size('.burger'), search: size('.search-trigger'),
                        chip: size('.dispatches__chips .chip'), heroCta: size('.hero-card__cta'),
                        heroExcerptFont: getComputedStyle(document.querySelector('.hero-card__excerpt')).fontSize,
                        postExcerptFont: (() => { const e = document.querySelector('.dispatches .post-card__excerpt'); return e ? getComputedStyle(e).fontSize : null; })(),
                        navLinkHeights: Array.from(document.querySelectorAll('.mobile-menu__link')).length,
                    };
                }"""
            )
            pg.locator(".search-trigger").click()
            pg.wait_for_selector(".search-panel__input")
            pg.keyboard.type("Penacony")
            wait_js(pg, "() => document.querySelectorAll('button.search-result').length === 2", timeout=6000)
            pg.wait_for_timeout(120)
            search_info = pg.evaluate(
                """() => {
                    const size = (sel) => { const el = document.querySelector(sel); if (!el) return null; const r = el.getBoundingClientRect(); return { w: Math.round(r.width), h: Math.round(r.height) }; };
                    return { input: size('.search-panel__input'), close: size('.search-panel__close'), result: size('button.search-result'), resultFont: getComputedStyle(document.querySelector('.search-result__title')).fontSize };
                }"""
            )
            pg.locator(".search-panel__close").tap()
            wait_js(pg, "() => !document.querySelector('.search-panel')", timeout=3000)
            pg.wait_for_timeout(120)
            s.goto("/journal")
            wait_ready(pg, "journal")
            journal = pg.evaluate(
                """() => {
                    const size = (sel) => { const el = document.querySelector(sel); if (!el) return null; const r = el.getBoundingClientRect(); return { w: Math.round(r.width), h: Math.round(r.height) }; };
                    return { seg: size('.segmented__btn'), search: size('.journal-toolbar .field-search'), chip: size('.journal-toolbar .chip') };
                }"""
            )
            def px(v):
                return float(str(v).replace("px", ""))
            ok = (
                home["burger"]["w"] >= 40 and home["burger"]["h"] >= 40
                and home["search"]["w"] >= 40 and home["search"]["h"] >= 40
                and home["chip"]["h"] >= 32
                and px(home["heroExcerptFont"]) >= 14
                and (home["postExcerptFont"] is None or px(home["postExcerptFont"]) >= 13.5)
                and search_info["input"]["h"] >= 40 and search_info["result"]["h"] >= 44
                and (search_info["close"] is None or (search_info["close"]["w"] >= 36 and search_info["close"]["h"] >= 36))
                and px(search_info["resultFont"]) >= 15
                and journal["seg"]["h"] >= 32 and journal["chip"]["h"] >= 32
                and journal["search"]["h"] >= 40
            )
            return R(ok, {"home": home, "search": search_info, "journal": journal})

        r.check(g, "移动端（390）触控尺寸与可读性：burger/search≥40px、chips/segmented≥32px、搜索结果≥44px、正文摘要≥14px", touch_targets, "关键触控目标达标、正文可读")
        r.diag_check(g, "V-touch-390 会话", d)


# --------------------------------------------------------------------------
# GROUP Y — 可访问性基线
# --------------------------------------------------------------------------

def group_Y(r):
    g = "A11Y"
    r.start_group(g, "可访问性基线（每页 h1/main/lang/title/图片 alt/控件名称、Tab 焦点可见、对话框 aria-modal、调色板对比度）")

    def audit_page(pg, key, label):
        snap = a11y_snapshot(pg)
        r.accessibility["pages"][key] = snap
        r.check(g, f"[{label}] 恰好一个可见 <h1> 且存在 <main> 地标", lambda: R(snap["h1Count"] == 1 and snap["mainCount"] == 1 and bool(snap["h1Texts"] and snap["h1Texts"][0]), {"h1Count": snap["h1Count"], "h1": snap["h1Texts"], "mainCount": snap["mainCount"]}), "h1=1, main=1")
        r.check(g, f"[{label}] html lang=en 且 title 非空含 NECTAR", lambda: R(snap["lang"] == "en" and "NECTAR" in snap["title"], {"lang": snap["lang"], "title": snap["title"]}), "lang=en, title 含 NECTAR")
        r.check(g, f"[{label}] 可见内容图片 alt 非空（装饰图/命名控件内缩略图除外）", lambda: R(len(snap["imgNoAlt"]) == 0, {"visibleImgs": snap["visibleImgCount"], "missingAlt": snap["imgNoAlt"][:5]}), "无缺失 alt")

    with r.session("A11Y-pages", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        s.goto("/")
        wait_ready(pg, "home")
        audit_page(pg, "home", "首页 /")
        snap = a11y_snapshot(pg)
        r.check(g, "[首页 /] 可见按钮/链接均有可访问名称（含仅图标按钮 aria-label）", lambda: R(len(snap["unnamed"]) == 0, {"unnamed": snap["unnamed"][:6]}), "unnamed=0")

        s.goto("/journal")
        wait_ready(pg, "journal")
        wait_js(pg, "() => document.querySelectorAll('.journal-grid .post-card').length === 9", timeout=8000)
        audit_page(pg, "journal", "Journal /journal")
        snap = a11y_snapshot(pg)
        r.check(g, "[Journal /journal] 可见按钮/链接均有可访问名称", lambda: R(len(snap["unnamed"]) == 0, {"unnamed": snap["unnamed"][:6]}), "unnamed=0")

        s.goto("/journal/the-long-winter-of-babylonia")
        wait_ready(pg, "article")
        wait_js(pg, "() => document.querySelectorAll('.comment-list > li').length >= 2", timeout=8000)
        wait_js(pg, "() => document.querySelectorAll('.article-related .post-card').length === 3", timeout=8000)
        audit_page(pg, "article", "文章页 /journal/:slug")
        snap = a11y_snapshot(pg)
        r.check(g, "[文章页] 可见按钮/链接均有可访问名称", lambda: R(len(snap["unnamed"]) == 0, {"unnamed": snap["unnamed"][:6]}), "unnamed=0")

        s.goto("/gallery")
        wait_ready(pg, "gallery")
        wait_js(pg, "() => document.querySelectorAll('.wall-card').length === 37", timeout=8000)
        audit_page(pg, "gallery", "画廊 /gallery")
        snap = a11y_snapshot(pg)
        r.check(g, "[画廊 /gallery] 可见按钮/链接均有可访问名称", lambda: R(len(snap["unnamed"]) == 0, {"unnamed": snap["unnamed"][:6]}), "unnamed=0")

        s.goto("/studio")
        wait_ready(pg, "studio_gate")
        audit_page(pg, "studio_gate", "Studio 登录 gate")
        snap = a11y_snapshot(pg)
        r.check(g, "[Studio 登录 gate] 可见按钮/链接均有可访问名称", lambda: R(len(snap["unnamed"]) == 0 and snap["h1Count"] == 1, {"unnamed": snap["unnamed"][:6], "h1Count": snap["h1Count"]}), "unnamed=0, h1=1")

        pg.locator("#studio-passphrase").fill("honeycomb")
        pg.locator(".gate__form-el button[type=submit]").click()
        wait_js(pg, "() => document.querySelectorAll('.studio-row').length === 12 && !document.querySelector('.studio-row--skeleton')", timeout=12000, desc="A11Y Studio 登录")
        pg.wait_for_timeout(250)
        audit_page(pg, "studio_workspace", "Studio 工作台（已登录）")
        snap = a11y_snapshot(pg)
        r.check(g, "[Studio 工作台（已登录）] 恰好一个 h1、可见按钮/链接均有可访问名称", lambda: R(len(snap["unnamed"]) == 0 and snap["h1Count"] == 1 and snap["mainCount"] == 1, {"unnamed": snap["unnamed"][:6], "h1Count": snap["h1Count"], "h1": snap["h1Texts"]}), "unnamed=0, h1=1")

        s.goto("/this-does-not-exist")
        wait_ready(pg, "notfound")
        audit_page(pg, "not_found", "404 页面")
        snap = a11y_snapshot(pg)
        r.check(g, "[404 页面] 可见按钮/链接均有可访问名称", lambda: R(len(snap["unnamed"]) == 0 and snap["h1Count"] == 1, {"unnamed": snap["unnamed"][:6], "h1Count": snap["h1Count"]}), "unnamed=0, h1=1")
        r.diag_check(g, "A11Y-pages 会话", d)

    # Tab 遍历首页头部
    with r.session("A11Y-tab-home", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        s.goto("/")
        wait_ready(pg, "home")
        pg.evaluate("() => document.body.focus()")
        stops = []
        for idx in range(16):
            pg.keyboard.press("Tab")
            # skip-link 有 0.2s transform 过渡；统一稍等后再测量
            pg.wait_for_timeout(260 if idx == 0 else 70)
            info = pg.evaluate(
                """() => {
                    const el = document.activeElement;
                    if (!el || el === document.body) return { tag: 'BODY' };
                    const cs = getComputedStyle(el);
                    const after = getComputedStyle(el, '::after');
                    const r = el.getBoundingClientRect();
                    const fv = el.matches(':focus-visible');
                    const name = (el.getAttribute('aria-label') || el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 40);
                    const outlinePx = parseFloat(cs.outlineWidth) || 0;
                    const hasOutline = cs.outlineStyle !== 'none' && outlinePx >= 1;
                    const afterPx = parseFloat(after.outlineWidth) || 0;
                    const hasAfterOutline = after.content !== 'none' && after.outlineStyle !== 'none' && afterPx >= 1;
                    const hasShadow = cs.boxShadow && cs.boxShadow !== 'none';
                    return {
                        tag: el.tagName, cls: (el.className || '').toString().slice(0, 50), name, focusVisible: fv,
                        hasOutline, hasAfterOutline, hasShadow,
                        outline: `${cs.outlineStyle} ${cs.outlineWidth} ${cs.outlineColor}` + (hasAfterOutline ? ` | ::after ${after.outlineStyle} ${after.outlineWidth} ${after.outlineColor}` : ''),
                        visible: r.width > 0 && r.height > 0 && r.top >= 0 && r.bottom <= window.innerHeight,
                    };
                }"""
            )
            stops.append(info)
        r.accessibility["tabStops"] = stops
        ok = (
            len(stops) == 16
            and stops[0].get("cls") == "skip-link" and stops[0].get("visible")
            and all(x.get("tag") != "BODY" and x.get("name") for x in stops)
            and all(x.get("focusVisible") and (x.get("hasOutline") or x.get("hasAfterOutline") or x.get("hasShadow")) for x in stops)
            and any("nav-link" in (x.get("cls") or "") for x in stops)
            and any("search-trigger" in (x.get("cls") or "") for x in stops)
        )
        r.check(g, "键盘 Tab 遍历首页头部 16 站：首站为可见 Skip link，所有站点有名称、:focus-visible 命中且有可见 outline（含 ::after 焦点环），覆盖导航与搜索按钮", lambda: R(ok, [{"tag": x.get("tag"), "cls": x.get("cls"), "name": x.get("name"), "fv": x.get("focusVisible"), "outline": x.get("outline")} for x in stops[:12]]), "16/16 有可见焦点指示")
        r.diag_check(g, "A11Y-tab-home 会话", d)

    # 对话框属性与焦点
    with r.session("A11Y-dialogs", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        s.goto("/")
        wait_ready(pg, "home")
        pg.locator(".search-trigger").click()
        pg.wait_for_selector(".search-panel")
        pg.wait_for_timeout(150)
        dlg1 = pg.evaluate("() => { const p = document.querySelector('.search-panel'); return { role: p?.getAttribute('role'), modal: p?.getAttribute('aria-modal'), label: p?.getAttribute('aria-label'), focusInside: p?.contains(document.activeElement), overflow: document.body.style.overflow }; }")
        pg.keyboard.press("Escape")
        wait_js(pg, "() => !document.querySelector('.search-panel')", timeout=3000)
        r.check(g, "搜索面板 dialog：role=dialog、aria-modal=true、aria-label、初始焦点在面板内、body 滚动锁定", lambda: R(dlg1["role"] == "dialog" and dlg1["modal"] == "true" and bool(dlg1["label"]) and dlg1["focusInside"] and dlg1["overflow"] == "hidden", dlg1), "语义与焦点正确")
        s.goto("/gallery")
        wait_ready(pg, "gallery")
        wait_js(pg, "() => document.querySelectorAll('.wall-card').length === 37", timeout=8000)
        pg.locator(".wall-card").first.click()
        pg.wait_for_selector(".lightbox__dialog")
        pg.wait_for_timeout(150)
        dlg2 = pg.evaluate("() => { const p = document.querySelector('.lightbox__dialog'); return { role: p?.getAttribute('role'), modal: p?.getAttribute('aria-modal'), label: p?.getAttribute('aria-label'), focusInside: p?.contains(document.activeElement), overflow: document.body.style.overflow }; }")
        pg.keyboard.press("Escape")
        wait_js(pg, "() => !document.querySelector('.lightbox')", timeout=3000)
        r.check(g, "Lightbox dialog：role=dialog、aria-modal=true、aria-label 含序号与标题、初始焦点在面板内、body 滚动锁定", lambda: R(dlg2["role"] == "dialog" and dlg2["modal"] == "true" and "Image 1 of 37" in (dlg2["label"] or "") and dlg2["focusInside"] and dlg2["overflow"] == "hidden", dlg2), "语义与焦点正确")
        r.diag_check(g, "A11Y-dialogs 会话", d)

    with r.session("A11Y-dialog-menu", viewport=(390, 844), has_touch=True, is_mobile=True) as s:
        pg, d = s.page, s.diag
        s.goto("/")
        wait_ready(pg, "home")
        pg.locator(".burger").click()
        pg.wait_for_selector(".mobile-menu")
        pg.wait_for_timeout(200)
        dlg3 = pg.evaluate("() => { const m = document.querySelector('.mobile-menu'); return { role: m?.getAttribute('role'), modal: m?.getAttribute('aria-modal'), label: m?.getAttribute('aria-label'), focusInside: m?.contains(document.activeElement), overflow: document.body.style.overflow }; }")
        pg.keyboard.press("Escape")
        wait_js(pg, "() => !document.querySelector('.mobile-menu')", timeout=3000)
        r.check(g, "移动菜单 dialog：role=dialog、aria-modal=true、aria-label=Site menu、初始焦点在面板内、body 滚动锁定", lambda: R(dlg3["role"] == "dialog" and dlg3["modal"] == "true" and dlg3["label"] == "Site menu" and dlg3["focusInside"] and dlg3["overflow"] == "hidden", dlg3), "语义与焦点正确")
        r.diag_check(g, "A11Y-dialog-menu 会话", d)

    def palette():
        pairs = {
            "ink_on_paper": ("#14120e", "#f3ede2", True),
            "ink_body_on_card": ("#2c2821", "#fbf8f2", True),
            "ink_soft_on_paper": ("#4a453b", "#f3ede2", True),
            "ink_on_dark": ("#f3ede2", "#15130f", True),
            "on_dark_overlay_soft_approx": ("#b9b4ab", "#15130f", True),
            "ink_mute_on_paper": ("#6f6859", "#f3ede2", False),
            "ember_deep_on_paper": ("#c7431b", "#f3ede2", False),
            "honey_on_dark": ("#f2b233", "#15130f", True),
        }
        out = {}
        for name, (fg, bg, must_aa) in pairs.items():
            ratio = font_ratio(fg, bg)
            out[name] = {"fg": fg, "bg": bg, "ratio": ratio, "aaNormal": ratio >= 4.5}
            if not must_aa and ratio < 4.5:
                r.observations.append({"type": "contrast", "area": name, "detail": f"{fg} on {bg} 对比度 {ratio}:1（略低于 AA 4.5，用于小号 mono 标签/序号等次要文字；正文与标题均 ≥7:1）"})
        r.accessibility["paletteContrast"] = out
        primary = ["ink_on_paper", "ink_body_on_card", "ink_soft_on_paper", "ink_on_dark", "on_dark_overlay_soft_approx", "honey_on_dark"]
        ok = all(out[k]["ratio"] >= 4.5 for k in primary)
        return R(ok, {k: out[k]["ratio"] for k in out})

    r.check(g, "调色板主文字对比度（ink/body/soft/on-dark/honey）满足 WCAG AA ≥4.5:1；弱色项记录为观察", palette, "主文字对比度 ≥4.5")


# --------------------------------------------------------------------------
# GROUP PERF — 性能基线
# --------------------------------------------------------------------------

def measure_perf_page(r, label, path, ready_key, extra_ready_js=None):
    with r.session(f"PERF-{label}", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        pg.add_init_script(JS_LCP_INIT)
        reqs = []
        failed_local = []
        pg.on("request", lambda req: reqs.append(req.url) if req.url.startswith("http") else None)
        pg.on("requestfailed", lambda req: failed_local.append({"url": req.url, "failure": req.failure}))
        s.goto(path, wait_until="load")
        wait_ready(pg, ready_key)
        if extra_ready_js:
            wait_js(pg, extra_ready_js, timeout=10000)
        content_ready_ms = pg.evaluate("() => Math.round(performance.now())")
        pg.wait_for_timeout(900)
        initial = pg.evaluate(
            """() => {
                const nav = performance.getEntriesByType('navigation')[0] || {};
                return {
                    dcl: Math.round(nav.domContentLoadedEventEnd || 0),
                    load: Math.round(nav.loadEventEnd || 0),
                    responseEnd: Math.round(nav.responseEnd || 0),
                    lcp: window.__lcp || null,
                };
            }"""
        )
        # 滚动加载全部懒加载图片后统计完整资源
        st = ensure_all_images(pg)
        pg.wait_for_timeout(400)
        res = pg.evaluate(
            """() => {
                const entries = performance.getEntriesByType('resource');
                const sum = (arr, key) => arr.reduce((a, e) => a + (Number(e[key]) || 0), 0);
                const sorted = [...entries].sort((a, b) => (Number(b.transferSize) || 0) - (Number(a.transferSize) || 0));
                const top = sorted.slice(0, 5).map(e => ({ name: e.name.replace(location.origin, ''), transferSize: Number(e.transferSize) || 0, initiator: e.initiatorType }));
                const fonts = entries.filter(e => /\\.woff2?($|\\?)/.test(e.name));
                const images = entries.filter(e => e.initiatorType === 'img' || /\\.(jpg|jpeg|png|webp|svg)($|\\?)/.test(e.name));
                return {
                    resourceCount: entries.length,
                    totalTransfer: sum(entries, 'transferSize'),
                    totalEncoded: sum(entries, 'encodedBodySize'),
                    maxResource: top[0] || null,
                    top5: top,
                    fontCount: fonts.length,
                    fontTransfer: sum(fonts, 'transferSize'),
                    imageCount: images.length,
                    imageTransfer: sum(images, 'transferSize'),
                    jsCssTransfer: sum(entries.filter(e => e.initiatorType === 'script' || e.initiatorType === 'link' || e.initiatorType === 'css' || /\\.(js|css)($|\\?)/.test(e.name)), 'transferSize'),
                };
            }"""
        )
        origin = urllib.parse.urlparse(BASE).netloc
        same_origin = [u for u in reqs if urllib.parse.urlparse(u).netloc == origin]
        external = [u for u in reqs if urllib.parse.urlparse(u).netloc != origin]
        metrics = {
            "url": path,
            "domContentLoadedMs": initial["dcl"],
            "loadMs": initial["load"],
            "responseEndMs": initial["responseEnd"],
            "contentReadyMs": content_ready_ms,
            "lcp": initial["lcp"],
            "requests": {
                "total": len(reqs),
                "sameOrigin": len(same_origin),
                "external": len(external),
                "failed": len(failed_local),
                "failedDetail": failed_local[:5],
            },
            "resources": res,
            "images": {k: st[k] for k in ("total", "loaded", "broken", "fallbackCount")},
            "diagnostics": d.counts(),
        }
        r.performance["pages"][label] = metrics
        r.diag_check("PERF", f"PERF-{label} 会话", d)
        return metrics


def group_PERF(r):
    g = "PERF"
    r.start_group(g, "性能基线（隔离实例：首页/文章/画廊 DOMContentLoaded、load、LCP、最大资源、同源请求数、失败请求；图片加载属性）")
    home = measure_perf_page(r, "home", "/", "home")
    art = measure_perf_page(r, "article", "/journal/the-long-winter-of-babylonia", "article", "() => document.querySelectorAll('.article-related .post-card').length === 3")
    gal = measure_perf_page(r, "gallery", "/gallery", "gallery", "() => document.querySelectorAll('.wall-card').length === 37")

    def metrics_ok(m):
        lcp = m["lcp"]
        return (
            m["domContentLoadedMs"] > 0 and m["loadMs"] >= m["domContentLoadedMs"]
            and isinstance(lcp, dict) and isinstance(lcp.get("startTime"), (int, float)) and lcp["startTime"] > 0
            and m["requests"]["failed"] == 0 and m["requests"]["external"] == 0
            and m["images"]["fallbackCount"] == 0 and not m["images"]["broken"]
        )

    def brief(m):
        return {
            "DOMContentLoaded": m["domContentLoadedMs"], "load": m["loadMs"],
            "contentReady": m["contentReadyMs"],
            "LCP": m["lcp"], "requests": m["requests"],
            "maxResource": m["resources"]["maxResource"], "totalTransfer": m["resources"]["totalTransfer"],
            "fontTransfer": m["resources"]["fontTransfer"], "fontCount": m["resources"]["fontCount"],
        }

    r.check(g, "首页性能指标：DCL/load/LCP 可采集、0 失败/外链请求、图片全部加载", lambda: R(metrics_ok(home), brief(home)), "数值有效、0 失败")
    r.check(g, "文章页性能指标：DCL/load/LCP 可采集、0 失败/外链请求、图片全部加载", lambda: R(metrics_ok(art), brief(art)), "数值有效、0 失败")
    r.check(g, "画廊性能指标：DCL/load/LCP 可采集、0 失败/外链请求、37 张图片加载", lambda: R(metrics_ok(gal) and gal["images"]["loaded"] == 37, brief(gal)), "数值有效、0 失败")

    # 阈值观察项
    for name, m in (("首页", home), ("文章页", art), ("画廊", gal)):
        if m["loadMs"] > r.performance["thresholds"]["homeLoadMs"]:
            r.observations.append({"type": "performance", "area": name, "detail": f"load 耗时 {m['loadMs']}ms > 3000ms 阈值"})
        mx = m["resources"]["maxResource"]
        if mx and mx["transferSize"] > r.performance["thresholds"]["singleResourceBytes"]:
            r.observations.append({"type": "performance", "area": name, "detail": f"单资源传输 {mx['transferSize']} bytes ({mx['name']}) > 1.5MB 阈值"})
    r.performance["summary"] = {
        "home": brief(home),
        "article": brief(art),
        "gallery": brief(gal),
        "observations": [o for o in r.observations if o.get("type") == "performance"],
    }

    # 图片加载属性（hero eager/high，其余 lazy）
    with r.session("PERF-image-attrs", viewport=(1440, 900)) as s:
        pg, d = s.page, s.diag
        s.goto("/journal/the-long-winter-of-babylonia")
        wait_ready(pg, "article")
        pg.locator(".md-figure").scroll_into_view_if_needed()
        pg.wait_for_timeout(250)
        attrs = pg.evaluate(
            """() => {
                const imgs = Array.from(document.images);
                const cover = document.querySelector('.article-cover__media img');
                const inline = document.querySelector('.md-figure img');
                const others = imgs.filter(i => i !== cover);
                return {
                    cover: cover ? { src: cover.getAttribute('src'), loading: cover.loading, fp: cover.getAttribute('fetchpriority') } : null,
                    inline: inline ? { src: inline.getAttribute('src'), loading: inline.loading } : null,
                    othersAllLazy: others.every(i => i.loading === 'lazy'),
                    total: imgs.length,
                };
            }"""
        )
        ok = (
            attrs["cover"] and attrs["cover"]["loading"] == "eager" and attrs["cover"]["fp"] == "high"
            and attrs["inline"] and attrs["inline"]["loading"] == "lazy"
            and attrs["othersAllLazy"]
        )
        r.check(g, "文章页图片属性：封面 eager + fetchpriority=high；内联图及其余图片 loading=lazy", lambda: R(ok, attrs), "封面 eager/high，其余 lazy")
        r.diag_check(g, "PERF-image-attrs 会话", d)


def _placeholder_groups():
    return [
        ("S", group_S),
        ("P", group_P),
        ("A", group_A),
        ("G", group_G),
        ("D", group_D),
        ("H", group_H),
        ("J", group_J),
        ("R", group_R),
        ("W", group_W),
        ("T", group_T),
        ("X", group_X),
        ("V", group_V),
        ("A11Y", group_Y),
        ("PERF", group_PERF),
    ]


def main():
    parser = argparse.ArgumentParser(description="NECTAR E2E stability suite")
    parser.add_argument("--groups", default="", help="只运行指定分组，逗号分隔，如 H,J（默认全部）")
    args = parser.parse_args()
    only = [x.strip().upper() for x in args.groups.split(",") if x.strip()] or None

    runner = Runner(only_groups=only)
    print(f"NECTAR E2E — {now_iso()} | groups={only or 'ALL'}", flush=True)
    try:
        runner.setup_isolated()
        print(f"隔离实例已就绪：{BASE}（计数 {runner.seed_health.get('counts')}）", flush=True)
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        print(f"FATAL: 隔离环境准备失败：{exc}", flush=True)
        runner.stop_isolated()
        runner.start_group("S", "环境准备失败")
        runner.record("S", "隔离实例启动", False, "seed + 启动 8898 成功", str(exc))
        runner.write_results()
        sys.exit(1)

    try:
        with sync_playwright() as pw:
            runner.pw_version = getattr(pw, "_impl_obj", None) and "" or ""
            try:
                import importlib.metadata as md

                runner.pw_version = md.version("playwright")
            except Exception:  # noqa: BLE001
                runner.pw_version = "unknown"
            runner.browser = pw.chromium.launch(headless=True)
            runner.browser_version = runner.browser.version
            print(f"Chromium {runner.browser_version} | Playwright {runner.pw_version}", flush=True)
            runner.run_groups(GROUPS)
            runner.browser.close()
            runner.browser = None
    except Exception as exc:  # noqa: BLE001
        print(f"FATAL: 浏览器运行异常：{exc}", flush=True)
        runner.start_group("Z", "运行器异常")
        runner.record("Z", "E2E 运行器未捕获异常", False, "完整运行", f"{type(exc).__name__}: {exc}", {"traceback": traceback.format_exc()[-1500:]})
        runner.end_group()
    finally:
        try:
            if runner.browser is not None:
                runner.browser.close()
        except Exception:  # noqa: BLE001
            pass
        final_health = runner.final_health()
        runner.captured_final_health = final_health
        runner.stop_isolated()
        res = runner.write_results()
        s = res["summary"]
        print("\n" + "=" * 64, flush=True)
        print(f"汇总：{s['passed']}/{s['total']} PASS，{s['failed']} FAIL（{res['durationSeconds']}s）", flush=True)
        for gid, st in s["groups"].items():
            print(f"  [{gid}] {st['passed']}/{st['total']}  {st['title']}", flush=True)
        print(f"隔离实例结束前健康检查：{final_health.get('body', {}).get('counts') if isinstance(final_health.get('body'), dict) else final_health}", flush=True)
        print(f"结果：{RESULT_JSON}", flush=True)
        print(f"截图：{SHOTS_DIR}（{len(res['screenshots'])} 张）", flush=True)
        if s["failed"]:
            print("\n失败项：", flush=True)
            for f in res["failures"]:
                print(f"  - {f['id']} {f['name']}\n      expected: {f['expected']}\n      actual:   {f['actual']}", flush=True)
        sys.exit(0 if s["failed"] == 0 else 1)


GROUPS = _placeholder_groups()

if __name__ == "__main__":
    main()
