#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""素埏手作陶瓷器具店铺 · 判定脚本

用法：python 04-rubric/check.py

脚本不依赖当前工作目录（路径都由本文件位置推算），也不依赖系统时间。
它自己起一个临时静态站点，用 file:// 与 http:// 各打开三页一次，
再按 04-rubric/rubric.md 的 17 条判据在页面上真实点击、输入并读取。
逐条输出「编号 PASS/FAIL 实测值」；任何一条失败时退出码为 1。
环境缺 Playwright 或 Chromium 时，依赖浏览器的项标成 SKIP，退出码为 2。

依赖：Python 3、Playwright（pip install playwright && playwright install chromium）。
"""
from __future__ import annotations

import csv
import functools
import json
import re
import sys
import threading
import xml.etree.ElementTree as ET
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

TASK = Path(__file__).resolve().parents[1]
BRIEF = TASK / "01-brief" / "需求原文.md"
INPUTS = TASK / "02-inputs"
REF = TASK / "03-reference"
RUBRIC = TASK / "04-rubric" / "rubric.md"
LICENSES = TASK / "05-licenses" / "来源与授权.md"

VIEWPORT = {"width": 1440, "height": 900}
SHIPPING = 1200
CART_KEY = "sushan.cart.v1"
SEQ_KEY = "sushan.order_seq.v1"
CATEGORIES = ["餐具", "茶具", "花器", "摆件"]
KEYWORDS = ["电商店铺", "Visual Coding 网站开发", "专家"]
PALETTE = {
    "页面底色": "#EEF1EC",
    "面板底色": "#F7F9F6",
    "墨色": "#1D2A26",
    "淡墨": "#4F605A",
    "主色": "#2E6B5A",
    "主色悬停": "#225243",
    "禁用底色": "#A9B5AF",
    "细线": "#D3DBD5",
    "商品图底色": "#E3E8E3",
}
CSV_FIELDS = ["sku", "product_id", "title", "category", "glaze", "size_ml", "unit_price_cents", "stock"]

IMG_IDS = (["DY%02d" % i for i in range(1, 13)] + ["CJ%02d" % i for i in range(1, 13)]
           + ["HQ%02d" % i for i in range(1, 9)] + ["BJ%02d" % i for i in range(1, 9)])
REQUIRED_FILES = [
    "01-brief/需求原文.md",
    "02-inputs/shop_skus.csv",
    "02-inputs/promo_tiers.csv",
    "02-inputs/参考图-列表页.svg",
    "03-reference/index.html",
    "03-reference/product.html",
    "03-reference/checkout.html",
    "03-reference/README.md",
    "03-reference/assets/store.css",
    "03-reference/src/sku_data.js",
    "03-reference/src/derive.js",
    "03-reference/src/cart_store.js",
    "04-rubric/rubric.md",
    "04-rubric/check.py",
    "05-licenses/来源与授权.md",
    "tools/build_store.py",
] + ["03-reference/assets/img/%s.svg" % pid for pid in IMG_IDS]

STRUCTURE = ["S%d" % i for i in range(1, 14)]
CRITERIA = ["V1", "V2", "V3", "V4", "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "Q1", "Q2", "Q3", "Q4", "Q5"]
# 执行顺序与输出顺序无关；后执行的判据会用到先执行判据留下的购物车状态。
EXEC_ORDER = ["V4", "V1", "F1", "F2", "F3", "F4", "F5", "F6", "V3", "V2", "F7", "Q1", "Q2", "Q3", "F8", "Q5", "Q4"]
PAGE_NAMES = {"index.html": "列表", "product.html": "详情", "checkout.html": "结算"}
# 依赖浏览器的项：缺 Playwright 或 Chromium 时标 SKIP。
BROWSER_CODES = ["S5", "S7", "S8", "S10"] + CRITERIA

# 八个边界小计与凑出它们的（单价, 数量）组合
BOUNDARY_PLAN = [
    (19900, [(9950, 2)]),
    (19899, [(6633, 3)]),
    (29900, [(9950, 2), (10000, 1)]),
    (29899, [(6633, 3), (10000, 1)]),
    (29901, [(9967, 3)]),
    (49900, [(9950, 2), (10000, 3)]),
    (49901, [(9967, 3), (10000, 2)]),
    (49899, [(6633, 3), (10000, 3)]),
]
PERSIST_TARGET = 49899

VALID_BUYER = {"name": "林知夏", "phone": "13800000000", "address": "浙江省杭州市西湖区素埏路 1 号"}
INVALID_BUYER = {"name": "张3", "phone": "12800000000", "address": "朝阳路 12 号"}
NAME_20 = "林知夏" * 6 + "林知"                   # 20 个字：姓名字段的上限
NAME_21 = "林知夏" * 7                            # 21 个字：超出上限
ADDRESS_NO_KEYWORD = "朝阳路 12 号 3 单元 502 室"   # 超过 10 个字但不含省/市/区/县
CUSTOM_TIERS = [(5000, 300), (15000, 900)]        # F7 用来证明算法读表的另一张满减表
TIER_OVERRIDE_JS = """(() => {
  const custom = [{ threshold_cents: 5000, discount_cents: 300 }, { threshold_cents: 15000, discount_cents: 900 }];
  Object.defineProperty(window, 'SHOP_TIERS', { configurable: true, enumerable: true, get() { return custom; }, set() {} });
})();"""
NOISE_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}
NOISE_DIRS = {"__pycache__", ".idea", ".vscode"}
NOISE_SUFFIXES = (".bak", ".swp", ".tmp", ".pyc")


# ---------------------------------------------------------------- 小工具

def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def rgb(hex_color: str) -> str:
    return "rgb(%d, %d, %d)" % tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def fmt_cents(cents: int) -> str:
    sign = "−" if cents < 0 else ""
    n = abs(cents)
    return "%s¥%d.%02d" % (sign, n // 100, n % 100)


def parse_cents(text: str) -> int:
    m = re.search(r"(−|-)?\s*¥\s*([0-9]+)\.([0-9]{2})", text)
    if not m:
        raise ValueError("金额解析失败：%r" % text)
    value = int(m.group(2)) * 100 + int(m.group(3))
    return -value if m.group(1) else value


def price_label(product: dict) -> str:
    if product["price_min"] == product["price_max"]:
        return fmt_cents(product["price_min"])
    return fmt_cents(product["price_min"]) + " – " + fmt_cents(product["price_max"])


def stock_label(total: int) -> str:
    return "库存 %d 件" % total if total > 0 else "已售罄"


def detail_stock(stock: int) -> str:
    return "%d 件" % stock if stock > 0 else "已售罄"


def is_noise(rel: Path) -> bool:
    """系统或编辑器留下的杂文件；S1 与 S4 共用这份名单。"""
    if any(part in NOISE_DIRS for part in rel.parts[:-1]):
        return True
    name = rel.name
    return (name in NOISE_NAMES or name.startswith("._") or name.startswith("~$")
            or name.endswith(NOISE_SUFFIXES))


class Report:
    def __init__(self) -> None:
        self.rows: dict[str, tuple[str, str]] = {}

    def add(self, code: str, ok: bool, measured: str) -> None:
        self.rows[code] = ("PASS" if ok else "FAIL", str(measured))

    def skip(self, code: str) -> None:
        self.rows[code] = ("SKIP", "环境缺 Playwright")

    def guard(self, code: str, fn, *args) -> None:
        """判据执行中抛异常（页面行为不符导致操作失败）时，记成该条 FAIL。"""
        try:
            ok, measured = fn(*args)
        except Exception as exc:  # noqa: BLE001 - 任何异常都算这一条不通过
            first = str(exc).splitlines()[0] if str(exc) else ""
            ok, measured = False, "异常 %s：%s" % (type(exc).__name__, first[:120])
        self.add(code, ok, measured)

    def render(self) -> list[str]:
        lines = ["素埏手作陶瓷器具店铺 · 判定结果"]
        codes = STRUCTURE + CRITERIA
        for code in STRUCTURE + CRITERIA:
            status, measured = self.rows.get(code, ("FAIL", "未执行"))
            if status == "SKIP":
                lines.append("%s SKIP（环境缺 Playwright）" % code)
            else:
                lines.append("%s %s %s" % (code, status, measured))
        s_ok = sum(1 for c in STRUCTURE if self.rows.get(c, ("", ""))[0] == "PASS")
        c_ok = sum(1 for c in CRITERIA if self.rows.get(c, ("", ""))[0] == "PASS")
        total = len(codes)
        skipped = sum(1 for c in codes if self.rows.get(c, ("", ""))[0] == "SKIP")
        if skipped:
            tail = "未执行 %d 项（环境缺 Playwright）" % skipped
        else:
            tail = "全部通过" if s_ok + c_ok == total else "存在失败项"
        lines.append("汇总：结构断言 %d/%d 通过；判据 %d/%d 通过；合计 %d/%d；%s"
                     % (s_ok, len(STRUCTURE), c_ok, len(CRITERIA), s_ok + c_ok, total, tail))
        return lines

    def exit_code(self) -> int:
        statuses = [self.rows.get(c, ("FAIL", ""))[0] for c in STRUCTURE + CRITERIA]
        if "FAIL" in statuses:
            return 1
        return 2 if "SKIP" in statuses else 0


# ---------------------------------------------------------------- 数据（独立于页面的实现）

class Shop:
    def __init__(self, rows: list[dict], header: list[str], tiers: list[tuple[int, int]]) -> None:
        self.rows = rows
        self.header = header
        self.tiers = tiers
        self.by_sku = {r["sku"]: r for r in rows}
        self.by_price: dict[int, dict] = {}
        for r in rows:
            self.by_price.setdefault(r["unit_price_cents"], r)
        self.products: dict[str, dict] = {}
        for r in rows:
            p = self.products.setdefault(r["product_id"], {
                "product_id": r["product_id"], "title": r["title"], "category": r["category"],
                "skus": [], "glazes": {},
            })
            p["skus"].append(r)
            p["glazes"].setdefault(r["glaze"], []).append(r)
        for p in self.products.values():
            p["price_min"] = min(s["unit_price_cents"] for s in p["skus"])
            p["price_max"] = max(s["unit_price_cents"] for s in p["skus"])
            p["stock_total"] = sum(s["stock"] for s in p["skus"])
            p["glaze_order"] = sorted(p["glazes"], key=lambda g: (min(s["unit_price_cents"] for s in p["glazes"][g]), g))

    def _scope(self, category):
        return [p for p in self.products.values() if category in (None, "全部") or p["category"] == category]

    def glaze_facets(self, category=None) -> list[dict]:
        facets: dict[str, dict] = {}
        for p in self._scope(category):
            for glaze, skus in p["glazes"].items():
                low = min(s["unit_price_cents"] for s in skus)
                facet = facets.setdefault(glaze, {"glaze": glaze, "count": 0, "min": low})
                facet["count"] += 1
                facet["min"] = min(facet["min"], low)
        return sorted(facets.values(), key=lambda f: (f["min"], f["glaze"]))

    def price_bounds(self, category=None) -> tuple[int, int]:
        scope = self._scope(category)
        return min(p["price_min"] for p in scope), max(p["price_max"] for p in scope)

    def filter(self, category=None, glaze=None, cap=None) -> list[dict]:
        out = []
        for p in self._scope(category):
            if glaze not in (None, "全部") and glaze not in p["glazes"]:
                continue
            if cap is not None and p["price_min"] > cap:
                continue
            out.append(p)
        return sorted(out, key=lambda p: (p["price_min"], p["product_id"]))

    def discount(self, subtotal: int) -> int:
        best = None
        for threshold, discount in self.tiers:
            if threshold <= subtotal and (best is None or threshold > best[0]):
                best = (threshold, discount)
        return best[1] if best else 0

    def totals(self, lines: list[tuple[str, int]]) -> dict:
        subtotal = sum(self.by_sku[sku]["unit_price_cents"] * qty for sku, qty in lines)
        discount = self.discount(subtotal) if lines else 0
        shipping = SHIPPING if lines else 0
        return {"subtotal": subtotal, "discount": discount, "shipping": shipping,
                "total": subtotal - discount + shipping}

    def sizes(self, pid: str, glaze: str) -> list[dict]:
        return sorted(self.products[pid]["glazes"][glaze], key=lambda r: r["size_ml"])

    def sold_out_row(self) -> dict:
        for r in self.rows:
            if r["stock"] == 0 and any(s["stock"] > 0 for s in self.products[r["product_id"]]["skus"]):
                return r
        raise ValueError("数据里没有单独的售罄规格")

    def low_stock_row(self) -> dict:
        for r in self.rows:
            if r["stock"] == 2:
                return r
        raise ValueError("数据里没有库存为 2 的规格")

    def sold_out_product(self) -> str:
        for pid in sorted(self.products):
            if all(s["stock"] == 0 for s in self.products[pid]["skus"]):
                return pid
        raise ValueError("数据里没有整件售罄的器物")

    def roomy_row(self) -> dict:
        for r in self.rows:
            if r["stock"] >= 5:
                return r
        raise ValueError("数据里没有库存不少于 5 的规格")

    def buyable_cheapest(self) -> dict:
        """默认选中（起价规格）有库存的第一件器物。"""
        for p in self.filter():
            row = min(p["skus"], key=lambda r: (r["unit_price_cents"], r["sku"]))
            if row["stock"] > 0:
                return row
        raise ValueError("数据里没有可加购的器物")


def load_shop() -> Shop:
    with open(INPUTS / "shop_skus.csv", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        header = list(reader.fieldnames or [])
        rows = []
        for raw in reader:
            rows.append({
                "sku": raw["sku"],
                "product_id": raw["product_id"],
                "title": raw["title"],
                "category": raw["category"],
                "glaze": raw["glaze"],
                "size_ml": int(raw["size_ml"]),
                "unit_price_cents": int(raw["unit_price_cents"]),
                "stock": int(raw["stock"]),
            })
    with open(INPUTS / "promo_tiers.csv", encoding="utf-8", newline="") as f:
        tiers = [(int(r["threshold_cents"]), int(r["discount_cents"])) for r in csv.DictReader(f)]
    return Shop(rows, header, tiers)


def zero_combo(shop: Shop) -> tuple[str, str, int]:
    for category in CATEGORIES:
        low, _high = shop.price_bounds(category)
        for facet in shop.glaze_facets(category):
            if not shop.filter(category, facet["glaze"], low):
                return category, facet["glaze"], low
    raise ValueError("数据里没有能筛出空结果的组合")


def two_glaze_product(shop: Shop):
    for pid in sorted(shop.products):
        p = shop.products[pid]
        if len(p["glaze_order"]) != 2:
            continue
        first, second = p["glaze_order"]
        sizes_second = shop.sizes(pid, second)
        if len(sizes_second) < 2 or min(r["stock"] for r in sizes_second) < 3:
            continue
        first_price = shop.sizes(pid, first)[0]["unit_price_cents"]
        if first_price == sizes_second[0]["unit_price_cents"]:
            continue
        if sizes_second[0]["unit_price_cents"] == sizes_second[1]["unit_price_cents"]:
            continue
        return pid, first, second
    raise ValueError("数据里没有适合验证三读数联动的器物")


# ---------------------------------------------------------------- 静态结构断言

def s1_files():
    missing = [f for f in REQUIRED_FILES if not (TASK / f).is_file()]
    actual = []
    for path in TASK.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(TASK)
        if is_noise(rel):
            continue
        actual.append("/".join(rel.parts))
    extra = sorted(set(actual) - set(REQUIRED_FILES))
    images = sorted(p.name for p in (REF / "assets" / "img").glob("*.svg")) if (REF / "assets" / "img").is_dir() else []
    ok = not missing and not extra and len(images) == 40
    return ok, ("目录与文件清单：必需 %d 项、缺少 %d 项、清单外 %d 项、主图 %d 张"
                % (len(REQUIRED_FILES), len(missing), len(extra), len(images)))


def rubric_sections() -> dict[str, str]:
    sections: dict[str, str] = {}
    for part in re.split(r"^### ", read_text(RUBRIC), flags=re.M)[1:]:
        head, _, rest = part.partition("\n")
        m = re.match(r"([VFQ]\d+)\s", head)
        if m:
            sections[m.group(1)] = re.split(r"^## ", rest, flags=re.M)[0]
    return sections


def s2_requirements():
    brief = read_text(BRIEF)
    rubric = read_text(RUBRIC)
    r_ids = sorted({int(m) for m in re.findall(r"^### R(\d+)\s", brief, re.M)})
    mapping: dict[int, list[str]] = {}
    for m in re.finditer(r"^\|\s*R(\d+)\s*\|[^|]*\|\s*([^|]+?)\s*\|\s*$", rubric, re.M):
        mapping[int(m.group(1))] = re.findall(r"[VFQ]\d+", m.group(2))
    overview: dict[str, str] = {}
    for m in re.finditer(r"^\|\s*([VFQ]\d+)\s*\|\s*[^|]*\|\s*[^|]*\|\s*([^|]+?)\s*\|\s*$", rubric, re.M):
        overview[m.group(1)] = m.group(2).strip()
    headings = re.findall(r"^### ([VFQ]\d+)\s", rubric, re.M)
    mapped = {code for codes in mapping.values() for code in codes}
    general = {code for code, cell in overview.items() if cell == "—"}
    ok = (r_ids == list(range(1, 11)) and sorted(mapping) == list(range(1, 11))
          and all(mapping[r] for r in mapping) and mapped <= set(headings)
          and mapped | general == set(headings) and set(overview) == set(headings) and len(headings) == 17)
    return ok, ("需求原文 R 序号 %d 个；对照表覆盖 R %d 个、判据 %d 个，另有 %d 条通用视觉判据；rubric 判据 %d 条"
                % (len(r_ids), len(mapping), len(mapped), len(general), len(headings)))


def s3_rubric():
    sections = rubric_sections()
    counts = {g: sum(1 for code in sections if code.startswith(g)) for g in "VFQ"}
    labelled = sum(1 for body in sections.values()
                   if all(label in body for label in ("判定办法", "是或否的标准", "对应断言")))
    examples = ("scrollWidth" in sections.get("V1", "") and "两两" in sections.get("V1", "")
                and "19899" in sections.get("F7", "") and "19900" in sections.get("F7", "")
                and "1200" in sections.get("Q1", ""))
    ok = counts == {"V": 4, "F": 8, "Q": 5} and labelled == 17 and examples
    return ok, ("判据分组 视觉 %d、功能 %d、定量 %d；三要素齐全 %d 条；合同点名的三条示例%s"
                % (counts["V"], counts["F"], counts["Q"], labelled, "在" if examples else "缺"))


def s4_licenses():
    doc = read_text(LICENSES)
    files = [p for base in (INPUTS, REF) for p in base.rglob("*")
             if p.is_file() and not is_noise(p.relative_to(TASK))]

    def listed(name: str) -> bool:
        # 整名匹配：文档里只出现「store.css.bak」不算列了 store.css。
        return re.search(r"(?<![0-9A-Za-z_.-])" + re.escape(name) + r"(?![0-9A-Za-z_.-])", doc) is not None

    missing = ["/".join(p.relative_to(TASK).parts) for p in files if not listed(p.name)]
    return not missing, ("02-inputs 与 03-reference 下 %d 个文件，来源与授权未列出 %d 个"
                         % (len(files), len(missing)))


def s5_topic(file_state: dict, http_state: dict):
    brief = read_text(BRIEF)
    m = re.search(r"^## 一、委托缘起与选题\s*$(.*?)^## ", brief, re.M | re.S)
    section = m.group(1) if m else ""
    in_section = all(k in section for k in KEYWORDS)

    def right(title: str, page: str) -> bool:
        return title.startswith(PAGE_NAMES[page] + " · ") and all(k in title for k in KEYWORDS)

    static_titles = {}
    for page in PAGE_NAMES:
        t = re.search(r"<title>(.*?)</title>", read_text(REF / page), re.S)
        static_titles[page] = t.group(1).strip() if t else ""
    static_hits = sum(1 for page, title in static_titles.items() if right(title, page))

    def hits(titles: dict) -> int:
        return sum(1 for name, title in titles.items()
                   if right(title, name + ".html") and title == static_titles[name + ".html"])

    file_hits, http_hits = hits(file_state["titles"]), hits(http_state["titles"])
    ok = in_section and static_hits == 3 and file_hits == 3 and http_hits == 3
    return ok, ("选题段含三处关键词：%s；三页标题带页面名（列表/详情/结算）并含三处关键词：静态 %d/3；file:// %d/3；http:// %d/3"
                % ("是" if in_section else "否", static_hits, file_hits, http_hits))


def s6_no_external():
    problems = []
    scanned = 0
    for path in sorted(REF.rglob("*")):
        if not path.is_file() or path.suffix not in (".html", ".css", ".js"):
            continue
        scanned += 1
        text = read_text(path)
        if re.search(r"https?://", text):
            problems.append(path.name + " 外链")
        if re.search(r"type\s*=\s*[\"']module[\"']", text):
            problems.append(path.name + " 模块脚本")
        if re.search(r"\bfetch\s*\(|XMLHttpRequest|importScripts|@import", text):
            problems.append(path.name + " 运行时加载")
    return not problems, ("扫描 %d 个 html/css/js 文件，外链、模块脚本与运行时加载 %d 处"
                          % (scanned, len(problems)))


def s7_two_channels(file_state: dict, http_state: dict):
    def text(label: str, state: dict) -> str:
        w = state["watch"]
        return "%s console %d、pageerror %d、失败请求 %d、对外请求 %d" % (
            label, w["console"], w["pageerror"], w["failed"], w["external"])

    a, b = file_state["watch"], http_state["watch"]
    smoke = file_state["smoke"]
    kept = smoke["before"] == "1" and smoke["after"] == "1" and smoke["lines"] == 1
    ok = all(a[k] == 0 and b[k] == 0 for k in ("console", "pageerror", "failed", "external"))
    ok = ok and kept
    return ok, "三页各打开一次；%s；%s；file:// 下加购后刷新仍在 %s→%s、抽屉 %d 行" % (
        text("file://", file_state), text("http://", http_state), smoke["before"], smoke["after"], smoke["lines"])


def s8_skus(file_state: dict, http_state: dict):
    a, b = file_state["table"], http_state["table"]
    ok = (a["products"] == 40 and b["products"] == 40 and a["rows"] == 120 and b["rows"] == 120
          and not a["mismatches"] and not b["mismatches"] and not a["extra"] and not b["extra"])
    return ok, ("页面规格与 CSV 逐行逐字段比对：file:// %d 件 %d 行、不符 %d 项、多出 %d 行；"
                "http:// %d 件 %d 行、不符 %d 项、多出 %d 行"
                % (a["products"], a["rows"], len(a["mismatches"]), len(a["extra"]),
                   b["products"], b["rows"], len(b["mismatches"]), len(b["extra"])))


def s9_data(shop: Shop):
    rows = shop.rows
    problems = []
    if shop.header != CSV_FIELDS:
        problems.append("表头")
    if len(rows) != 120:
        problems.append("行数")
    if len(shop.by_sku) != len(rows):
        problems.append("sku 重复")
    if len(shop.products) != 40:
        problems.append("器物数")
    for pid, p in shop.products.items():
        if len(p["skus"]) != 3 or len({s["title"] for s in p["skus"]}) != 1 or len({s["category"] for s in p["skus"]}) != 1:
            problems.append(pid + " 聚合")
    if {r["category"] for r in rows} != set(CATEGORIES):
        problems.append("分类集合")
    if not all(r["size_ml"] > 0 and r["unit_price_cents"] > 0 and r["stock"] >= 0 for r in rows):
        problems.append("数值范围")
    zero = sum(1 for r in rows if r["stock"] == 0)
    whole = sum(1 for p in shop.products.values() if p["stock_total"] == 0)
    low = sum(1 for r in rows if r["stock"] in (1, 2))
    if zero < 2 or whole < 1 or low < 1:
        problems.append("售罄或低库存样本")
    per_category = [len({s["glaze"] for p in shop._scope(c) for s in p["skus"]}) for c in CATEGORIES]
    if min(per_category) < 3:
        problems.append("分类釉色数")
    glaze_categories: dict[str, set] = {}
    glaze_products: dict[str, set] = {}
    for r in rows:
        glaze_categories.setdefault(r["glaze"], set()).add(r["category"])
        glaze_products.setdefault(r["glaze"], set()).add(r["product_id"])
    if sum(1 for s in glaze_categories.values() if len(s) < len(CATEGORIES)) < 2:
        problems.append("只在部分分类出现的釉色")
    if min(len(s) for s in glaze_products.values()) < 2:
        problems.append("釉色器物数")
    prices = [r["unit_price_cents"] for r in rows]
    return not problems, ("规格 %d 行、器物 %d 件、字段%s；单价 %d–%d 分；售罄规格 %d 个、整件售罄 %d 件、"
                          "库存 1–2 的规格 %d 个；各分类釉色数 %s；问题 %d 项"
                          % (len(rows), len(shop.products), "恰好八个" if shop.header == CSV_FIELDS else "不符",
                             min(prices), max(prices), zero, whole, low,
                             "/".join(str(n) for n in per_category), len(problems)))


def s10_tiers(shop: Shop, http_state: dict):
    tiers = shop.tiers
    lowest = bool(tiers) and tiers[0] == (19900, 1000)
    increasing = all(a[0] < b[0] and a[1] < b[1] for a, b in zip(tiers, tiers[1:]))
    brief = read_text(BRIEF)
    in_brief = all(str(v) in brief for v in (19900, 1000, 29900, 2000, 49900, 3500, 1200))
    shipping = http_state["shipping"]
    ok = lowest and increasing and in_brief and shipping == SHIPPING
    return ok, ("满减档 %s；最低档 19900/1000：%s；门槛与减免递增：%s；需求原文写明档位与运费：%s；页面运费 %s 分"
                % ("/".join("%d-%d" % t for t in tiers), "是" if lowest else "否", "是" if increasing else "否",
                   "是" if in_brief else "否", shipping))


def s11_entry():
    pages = ("index.html", "product.html", "checkout.html")
    icons = sum(1 for p in pages if '<link rel="icon" href="data:,">' in read_text(REF / p))
    readme = read_text(REF / "README.md")
    commands = ("双击" in readme and "python -m http.server 4173 --directory 03-reference" in readme
                and "python 04-rubric/check.py" in readme)
    palette = all(v in read_text(BRIEF) for v in PALETTE.values())
    ok = icons == 3 and commands and palette
    return ok, ("favicon data URL %d/3 页；README 含打开与判定指令：%s；需求原文含色板九值：%s"
                % (icons, "是" if commands else "否", "是" if palette else "否"))


def s12_boundaries(shop: Shop):
    problems = []
    for target, parts in BOUNDARY_PLAN:
        got = 0
        for price, qty in parts:
            row = shop.by_price.get(price)
            if row is None or row["stock"] < qty:
                problems.append(target)
                break
            got += price * qty
        else:
            if got != target:
                problems.append(target)
    return not problems, ("八个边界小计的规格组合：可凑出 %d/8，凑不出或库存不足 %d 个"
                          % (len(BOUNDARY_PLAN) - len(set(problems)), len(set(problems))))


def s13_reference_mock(shop: Shop):
    """参考图里出现的每一个金额都按两份 CSV 独立算一遍。"""
    try:
        root = ET.fromstring((INPUTS / "参考图-列表页.svg").read_bytes())
    except ET.ParseError as exc:
        return False, "参考图不是合法的 XML：%s" % exc
    by_id = {el.get("id"): el for el in root.iter() if el.get("id")}

    def text(el_id: str):
        el = by_id.get(el_id)
        return "".join(el.itertext()).strip() if el is not None else None

    def child(group, suffix: str):
        return text((group.get("id") or "") + suffix)

    problems: list[str] = []
    checked = 0

    def expect(label: str, got, want: str) -> None:
        nonlocal checked
        checked += 1
        if got != want:
            problems.append("%s：图上 %r，应为 %r" % (label, got, want))

    cards = [el for el in root.iter() if el.get("data-product-id")]
    for group in cards:
        product = shop.products.get(group.get("data-product-id"))
        if product is None:
            problems.append("参考图卡片 %s 不在 CSV 里" % group.get("data-product-id"))
            continue
        expect("卡片 %s 价格区间" % product["product_id"], child(group, "-price"), price_label(product))
    if len(cards) != 4:
        problems.append("参考图卡片 %d 张，应为 4 张" % len(cards))

    low, high = shop.price_bounds()
    expect("滑块最小值", text("ref-price-min"), fmt_cents(low))
    expect("滑块最大值", text("ref-price-max"), fmt_cents(high))
    expect("滑块当前值", text("ref-price-cap"), fmt_cents(high))

    lines = [el for el in root.iter() if el.get("data-sku")]
    pairs: list[tuple[str, int]] = []
    for group in lines:
        sku = group.get("data-sku")
        row = shop.by_sku.get(sku)
        if row is None:
            problems.append("参考图抽屉里的 %s 不在 CSV 里" % sku)
            continue
        qty_text = child(group, "-qty") or ""
        qty = int(qty_text) if qty_text.isdigit() else 0
        if qty < 1 or qty > row["stock"]:
            problems.append("%s 数量 %r 超出库存" % (sku, qty_text))
        expect("%s 单价" % sku, child(group, "-price"), fmt_cents(row["unit_price_cents"]))
        expect("%s 行小计" % sku, child(group, "-subtotal"), fmt_cents(row["unit_price_cents"] * qty))
        pairs.append((sku, qty))

    if len(pairs) < 2:
        problems.append("参考图抽屉里不足两行")
    else:
        subtotal = sum(shop.by_sku[s]["unit_price_cents"] * q for s, q in pairs)
        discount = shop.discount(subtotal)
        nxt = next((t for t in sorted(shop.tiers) if t[0] > subtotal), None)
        hint = "再买 %s 可减 %s" % (fmt_cents(nxt[0] - subtotal), fmt_cents(nxt[1])) if nxt else "已享最高档满减"
        expect("合计", text("ref-total"), fmt_cents(subtotal))
        expect("满减", text("ref-discount"), fmt_cents(-discount) if discount else fmt_cents(0))
        expect("运费", text("ref-shipping"), fmt_cents(SHIPPING))
        expect("应付", text("ref-payable"), fmt_cents(subtotal - discount + SHIPPING))
        expect("满减提示", text("ref-hint"), hint)
        expect("页头角标", text("ref-badge"), str(sum(q for _s, q in pairs)))
    return not problems, ("参考图金额按两份 CSV 核对 %d 项、不符 %d 项（卡片价格区间 %d、滑块 3、抽屉行 %d、合计/满减/运费/应付/提示/角标 6）"
                          % (checked, len(problems), len(cards), len(lines) * 2))


# ---------------------------------------------------------------- 浏览器部分

class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002 - 覆盖父类签名
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


class LocalServer(ThreadingHTTPServer):
    """临时静态站点。

    Windows 上 SO_REUSEADDR 允许多个进程同时绑上同一个端口，两个判定脚本并排运行时会读到对方的站点；
    这里在 Windows 上关掉它，端口被占用时改用空闲端口。其它平台保留默认设置。
    """

    allow_reuse_address = sys.platform != "win32"
    request_queue_size = 64


def start_server(directory: Path):
    handler = functools.partial(QuietHandler, directory=str(directory))
    server = None
    for port in (4173, 0):
        try:
            server = LocalServer(("127.0.0.1", port), handler)
            break
        except OSError:
            continue
    if server is None:
        raise RuntimeError("无法在本机起静态站点")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, "http://127.0.0.1:%d/" % server.server_address[1]


class Watcher:
    """收集 console error、pageerror、失败请求与对外请求。"""

    def __init__(self, page) -> None:
        self.console = 0
        self.pageerror = 0
        self.failed = 0
        self.external = 0
        page.on("console", lambda m: self._console(m))
        page.on("pageerror", lambda e: self._pageerror())
        page.on("requestfailed", lambda r: self._failed(r))
        page.on("request", lambda r: self._request(r))

    def _console(self, message) -> None:
        if message.type == "error":
            self.console += 1

    def _pageerror(self) -> None:
        self.pageerror += 1

    def _failed(self, request) -> None:
        if "ERR_ABORTED" not in (request.failure or ""):
            self.failed += 1

    def _request(self, request) -> None:
        url = request.url
        if url.startswith(("data:", "blob:", "about:", "file:")):
            return
        if urlparse(url).hostname not in ("127.0.0.1", "localhost"):
            self.external += 1

    def summary(self) -> dict:
        return {"console": self.console, "pageerror": self.pageerror, "failed": self.failed, "external": self.external}


CARD_JS = """els => els.map(e => ({
    id: e.dataset.productId,
    img: e.querySelector('img').complete && e.querySelector('img').naturalWidth > 0,
    cat: e.querySelector('.card-cat').textContent.trim(),
    title: e.querySelector('.card-title').textContent.trim(),
    dots: e.querySelectorAll('.card-glazes .swatch').length,
    names: e.querySelector('.card-glaze-names').textContent.trim(),
    price: e.querySelector('.card-price').textContent.trim(),
    stock: e.querySelector('.card-stock').textContent.trim(),
    overflow: e.querySelector('.card-title').scrollWidth > e.querySelector('.card-title').clientWidth
}))"""

LINE_JS = """els => els.map(e => {
    const qty = e.querySelector('.qty-value') || e.querySelector('.cart-line-qty');
    return {
        sku: e.dataset.sku,
        title: e.querySelector('.cart-line-title').textContent.trim(),
        spec: e.querySelector('.cart-line-spec').textContent.trim(),
        qty: Number((qty ? qty.textContent : '').replace(/[^0-9]/g, '')),
        sub: e.querySelector('.cart-line-sub').textContent.trim()
    };
})"""

SPEC_JS = """els => els.map(e => ({
    sku: e.dataset.sku,
    pid: e.dataset.productId,
    cells: Array.from(e.children).map(c => c.textContent.trim())
}))"""


def read_cards(page) -> list[dict]:
    return page.eval_on_selector_all("#grid .card", CARD_JS)


def read_lines(page, root: str = "#drawer") -> list[dict]:
    return page.eval_on_selector_all(root + " .cart-line", LINE_JS)


def read_totals(page, root: str = "#drawer") -> dict:
    """四行金额读数；满减一行显示成「−¥10.00」，这里换算成正的减免额。"""
    values = {role: parse_cents(page.inner_text('%s [data-role="%s"]' % (root, role)))
              for role in ("subtotal", "discount", "shipping", "total")}
    values["discount"] = -values["discount"]
    return values


def first_row(page) -> tuple[int, int]:
    rects = page.eval_on_selector_all(
        "#grid .card",
        "els => els.map(e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })")
    top0 = rects[0][1]
    row = [r for r in rects if abs(r[1] - top0) < 1.0]
    return len(row), len({round(r[0]) for r in row})


def overlap_pairs(page) -> int:
    data = page.evaluate("""() => {
        const cards = Array.from(document.querySelectorAll('#grid .card')).map(e => e.getBoundingClientRect());
        const d = document.getElementById('drawer').getBoundingClientRect();
        return { cards: cards.map(r => [r.left, r.top, r.right, r.bottom]), drawer: [d.left, d.top, d.right, d.bottom] };
    }""")
    cards, drawer = data["cards"], data["drawer"]

    def hit(a, b):
        return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])

    pairs = 0
    for i, a in enumerate(cards):
        for b in cards[i + 1:]:
            if hit(a, b):
                pairs += 1
        if hit(a, drawer):
            pairs += 1
    return pairs


def overlap_count(page, box_selector: str, others: list[str]) -> int:
    """一个盒子与一组元素里相交的对数。"""
    data = page.evaluate("""([box, others]) => {
        const rect = el => { const r = el.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
        const list = [];
        others.forEach(sel => document.querySelectorAll(sel).forEach(el => list.push(rect(el))));
        return { main: rect(document.querySelector(box)), others: list };
    }""", [box_selector, others])

    def hit(a, b):
        return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])

    return sum(1 for other in data["others"] if hit(data["main"], other))


def sweep_products(page, stem: str, shop: Shop, interactive: bool) -> dict:
    """逐件打开详情页，核对规格表；interactive 时再逐个规格点选并读三个读数。"""
    page.goto(stem + "index.html")
    page.wait_for_selector("#grid .card")
    ids = page.eval_on_selector_all("#grid .card", "els => els.map(e => e.dataset.productId)")
    rows: dict[str, dict] = {}
    readout_bad = []
    readout_checked = 0
    subtotal_ok = 0
    for pid in ids:
        page.goto(stem + "product.html?id=" + pid)
        page.wait_for_selector("#spec-body tr")
        title = page.inner_text("#detail-title").strip()
        category = page.inner_text("#detail-cat").strip()
        for tr in page.eval_on_selector_all("#spec-body tr", SPEC_JS):
            cells = tr["cells"]
            rows[tr["sku"]] = {
                "sku": tr["sku"], "product_id": tr["pid"], "title": title, "category": category,
                "glaze": cells[0], "size_ml": int(re.match(r"([0-9]+) ml", cells[1]).group(1)),
                "unit_price_cents": parse_cents(cells[2]), "stock": int(cells[3]), "status": cells[4],
            }
        if not interactive:
            continue
        for row in shop.products[pid]["skus"]:
            qty = 1 if row["stock"] == 1 else 2
            page.fill("#qty", str(qty))
            page.click('#opt-glaze button[data-glaze="%s"]' % row["glaze"])
            page.click('#opt-size button[data-size="%d"]' % row["size_ml"])
            price = parse_cents(page.inner_text("#read-price"))
            stock_text = page.inner_text("#read-stock").strip()
            sub_text = page.inner_text("#read-subtotal").strip()
            want_sub = fmt_cents(row["unit_price_cents"] * qty) if row["stock"] > 0 else "—"
            readout_checked += 1
            if sub_text == want_sub:
                subtotal_ok += 1
            if price != row["unit_price_cents"] or stock_text != detail_stock(row["stock"]) or sub_text != want_sub:
                readout_bad.append(row["sku"])

    mismatches = []
    for r in shop.rows:
        got = rows.get(r["sku"])
        if got is None:
            mismatches.append(r["sku"] + " 缺失")
            continue
        for key in ("product_id", "title", "category", "glaze", "size_ml", "unit_price_cents", "stock"):
            if got[key] != r[key]:
                mismatches.append("%s.%s" % (r["sku"], key))
        if got["status"] != ("在售" if r["stock"] > 0 else "已售罄"):
            mismatches.append(r["sku"] + ".status")
    return {
        "products": len(ids), "rows": len(rows), "mismatches": mismatches,
        "extra": sorted(set(rows) - set(shop.by_sku)),
        "readout_checked": readout_checked, "readout_bad": readout_bad, "subtotal_ok": subtotal_ok,
    }


def file_pass(browser, shop: Shop) -> dict:
    ctx = browser.new_context(viewport=VIEWPORT, locale="zh-CN", timezone_id="Asia/Shanghai")
    ctx.set_default_timeout(15000)
    page = ctx.new_page()
    watch = Watcher(page)
    index = (REF / "index.html").as_uri()
    stem = index[: -len("index.html")]
    titles = {}
    for name, url in (("index", index), ("product", stem + "product.html?id=CJ01"), ("checkout", stem + "checkout.html")):
        page.goto(url)
        page.wait_for_selector("footer")
        titles[name] = page.title()

    table = sweep_products(page, stem, shop, interactive=False)

    # 行为冒烟：从列表点进一件器物，加购，刷新后购物车仍在
    row = shop.buyable_cheapest()
    page.goto(index)
    page.wait_for_selector("#grid .card")
    page.click('#grid .card[data-product-id="%s"] .card-title a' % row["product_id"])
    page.wait_for_selector("#add-to-cart")
    page.click("#add-to-cart")
    before = page.inner_text("[data-cart-count]")
    page.reload()
    page.wait_for_selector("#add-to-cart")
    after = page.inner_text("[data-cart-count]")
    page.click("#cart-toggle")
    lines = page.locator("#drawer .cart-line").count()
    ctx.close()
    return {"watch": watch.summary(), "titles": titles, "table": table,
            "smoke": {"before": before, "after": after, "lines": lines, "sku": row["sku"]}}


DETAIL_BOXES = ["#spec-table", ".detail-media", ".readout", "#detail-title", "#opt-glaze", "#opt-size", ".qty-row", "#add-to-cart"]
CHECKOUT_BOXES = ["#form-card", "#checkout-form", "#submit-order"]


class Suite:
    def __init__(self, page, ctx, browser, base: str, shop: Shop) -> None:
        self.page = page
        self.ctx = ctx
        self.browser = browser
        self.base = base
        self.shop = shop
        self.boundaries: dict[int, dict] = {}
        self.persist: dict = {}
        self.sweep = None
        self.first_order: dict = {}

    # ---------- 通用动作

    def index(self) -> None:
        self.page.goto(self.base + "index.html")
        self.page.wait_for_selector("#grid .card")

    def product(self, pid: str) -> None:
        self.page.goto(self.base + "product.html?id=" + pid)
        self.page.wait_for_selector("#spec-body tr")

    def select(self, row: dict) -> None:
        self.page.click('#opt-glaze button[data-glaze="%s"]' % row["glaze"])
        self.page.click('#opt-size button[data-size="%d"]' % row["size_ml"])

    def add(self, row: dict, qty: int) -> None:
        self.product(row["product_id"])
        self.select(row)
        self.page.fill("#qty", str(qty))
        self.page.click("#add-to-cart")

    def open_drawer(self) -> None:
        if self.page.is_hidden("#drawer"):
            self.page.click("#cart-toggle")

    def close_drawer(self) -> None:
        if self.page.is_visible("#drawer"):
            self.page.click("#drawer-close")

    def clear_cart(self) -> None:
        self.open_drawer()
        if self.page.locator("#drawer .cart-line").count() > 0:
            self.page.click("#drawer [data-cart-clear]")

    def count(self) -> int:
        return int(self.page.inner_text("[data-cart-count]"))

    def readouts(self) -> tuple[int, str, str]:
        return (parse_cents(self.page.inner_text("#read-price")),
                self.page.inner_text("#read-stock").strip(),
                self.page.inner_text("#read-subtotal").strip())

    def sizes(self) -> list[int]:
        return self.page.eval_on_selector_all("#opt-size button", "els => els.map(e => Number(e.dataset.size))")

    def slider(self) -> tuple[int, int, int]:
        low, high, value = self.page.eval_on_selector("#price-cap", "el => [Number(el.min), Number(el.max), Number(el.value)]")
        return int(low), int(high), int(value)

    def set_cap(self, target: int) -> int:
        """真实操作：先用两次点击量出滑轨上位置与取值的对应关系，点到目标位置，再用方向键微调。"""
        box = self.page.locator("#price-cap").bounding_box()
        low, high, _value = self.slider()
        left, width, y = box["x"], box["width"], box["y"] + box["height"] / 2
        self.page.focus("#price-cap")
        self.page.keyboard.press("Home")
        xa, xb = left + width * 0.25, left + width * 0.75
        self.page.mouse.click(xa, y)
        va = int(self.page.input_value("#price-cap"))
        self.page.mouse.click(xb, y)
        vb = int(self.page.input_value("#price-cap"))
        if vb > va:
            x = xa + (target - va) * (xb - xa) / (vb - va)
            self.page.mouse.click(min(max(x, left + 1), left + width - 1), y)
        for _ in range(800):
            value = int(self.page.input_value("#price-cap"))
            if value == target:
                break
            self.page.keyboard.press("ArrowLeft" if value > target else "ArrowRight")
        return int(self.page.input_value("#price-cap"))

    def overflow(self) -> tuple[int, int]:
        return tuple(self.page.evaluate(
            "() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]"))

    def chips(self) -> list[dict]:
        return self.page.eval_on_selector_all("#filter-glaze .chip", """els => els.map(e => ({
            glaze: e.dataset.glaze,
            name: e.querySelector('.chip-name').textContent.trim(),
            count: e.querySelector('.chip-count').textContent.trim(),
            pressed: e.getAttribute('aria-pressed')
        }))""")

    # ---------- 判据

    def v4(self):
        self.index()
        cards = read_cards(self.page)
        expected = self.shop.filter()
        loaded = sum(1 for c in cards if c["img"])
        overflow = sum(1 for c in cards if c["overflow"])
        matched = 0
        for got, p in zip(cards, expected):
            if (got["id"] == p["product_id"] and got["cat"] == p["category"] and got["title"] == p["title"]
                    and got["dots"] == len(p["glazes"]) and got["names"] == " / ".join(p["glaze_order"])
                    and got["price"] == price_label(p) and got["stock"] == stock_label(p["stock_total"])):
                matched += 1
        ok = len(cards) == 40 and loaded == 40 and matched == 40 and overflow == 0
        return ok, "主图加载 %d/40；卡片六项与数据一致 %d/40；名称溢出 %d 张" % (loaded, matched, overflow)

    def v1(self):
        self.index()
        over = {"列表": self.overflow()}
        closed = first_row(self.page)
        self.open_drawer()
        opened = first_row(self.page)
        pairs = overlap_pairs(self.page)
        self.close_drawer()
        self.product("CJ01")
        over["详情"] = self.overflow()
        self.open_drawer()
        over["详情+抽屉"] = self.overflow()
        detail_pairs = overlap_count(self.page, "#drawer", DETAIL_BOXES)
        self.close_drawer()
        # 结算页要有货才看得到表单：先加一件，量完再清掉
        self.add(self.shop.roomy_row(), 1)
        self.page.goto(self.base + "checkout.html")
        self.page.wait_for_selector("#checkout-form")
        over["结算"] = self.overflow()
        checkout_pairs = overlap_count(self.page, "#summary", CHECKOUT_BOXES)
        self.index()
        self.clear_cart()
        self.close_drawer()
        ok = (all(w <= c for w, c in over.values()) and closed == (4, 4) and opened == (4, 4)
              and pairs == 0 and detail_pairs == 0 and checkout_pairs == 0)
        text = "、".join("%s %d/%d" % (name, w, c) for name, (w, c) in over.items())
        return ok, "%s；首行列数 抽屉关闭 %d、打开 %d；列表页卡片与抽屉相交 %d 对、详情页抽屉与规格表/主图/读数等相交 %d 对、结算页摘要与表单相交 %d 对" % (
            text, closed[1], opened[1], pairs, detail_pairs, checkout_pairs)

    def f1(self):
        self.index()
        tabs = self.page.eval_on_selector_all(
            "#filter-cat .tab",
            "els => els.map(e => e.querySelector('.tab-name').textContent.trim() + ' ' + e.querySelector('.tab-count').textContent.trim())")
        want_tabs = ["全部 %d" % len(self.shop.products)] + \
                    ["%s %d" % (c, len(self.shop.filter(category=c))) for c in CATEGORIES]
        counts = {}
        ok = tabs == want_tabs
        for category in CATEGORIES:
            self.page.click('.tab[data-category="%s"]' % category)
            cards = read_cards(self.page)
            expected = self.shop.filter(category=category)
            ok = ok and [c["id"] for c in cards] == [p["product_id"] for p in expected] \
                and all(c["cat"] == category for c in cards) \
                and self.page.inner_text("#result-count") == "共 %d 件" % len(expected)
            counts[category] = len(cards)
        self.page.click('.tab[data-category="全部"]')
        cards = read_cards(self.page)
        ok = ok and [c["id"] for c in cards] == [p["product_id"] for p in self.shop.filter()]
        counts["全部"] = len(cards)
        return ok, "分类按钮 [%s]；%s；各分类下只出现本分类器物且按起价升序" % (
            "、".join(tabs), "、".join("%s %d 件" % (name, n) for name, n in counts.items()))

    def f2(self):
        self.index()

        def facets(category: str) -> list[tuple[str, str]]:
            self.page.click('.tab[data-category="%s"]' % category)
            got = self.chips()
            want = [("全部釉色", str(len(self.shop.filter(category=category))))] + \
                   [(f["glaze"], str(f["count"])) for f in self.shop.glaze_facets(category)]
            return [(c["name"], c["count"]) for c in got], got, want

        table, _got1, want1 = facets("餐具")
        tea, got2, want2 = facets("茶具")
        glaze = "苔绿"
        self.page.click('.chip[data-glaze="%s"]' % glaze)
        cards = read_cards(self.page)
        expected = self.shop.filter("茶具", glaze)
        after_glaze = (len(cards) == len(expected) and [c["id"] for c in cards] == [p["product_id"] for p in expected]
                       and all(glaze in c["names"].split(" / ") for c in cards))
        self.page.click('.tab[data-category="摆件"]')
        pressed = [c["glaze"] for c in self.chips() if c["pressed"] == "true"]
        reset_ok = pressed == ["全部"] and self.page.locator("#grid .card").count() == len(self.shop.filter("摆件"))

        # 保留分支：切到同样有该釉色的分类，选择要保留
        self.page.click('.tab[data-category="茶具"]')
        self.page.click('.chip[data-glaze="%s"]' % glaze)
        self.page.click('.tab[data-category="餐具"]')
        kept = [c["glaze"] for c in self.chips() if c["pressed"] == "true"]
        kept_cards = read_cards(self.page)
        kept_expected = self.shop.filter("餐具", glaze)
        keep_ok = (kept == [glaze] and [c["id"] for c in kept_cards] == [p["product_id"] for p in kept_expected]
                   and all(glaze in c["names"].split(" / ") for c in kept_cards))
        ok = table == want1 and tea == want2 and table != tea and after_glaze and reset_ok and keep_ok

        def show(pairs):
            return "、".join("%s %s" % (n, c) for n, c in pairs[1:])

        return ok, "餐具釉色选项 [%s]；茶具釉色选项 [%s]；茶具+%s %d 件；切到摆件后选中 %s；切到餐具后选中 %s、%d 件" % (
            show(table), show(tea), glaze, len(cards), "、".join(pressed) or "无",
            "、".join(kept) or "无", len(kept_cards))

    def f3(self):
        self.index()
        self.page.click('.tab[data-category="茶具"]')
        tea = self.slider()
        cap = self.set_cap(6000)
        cards = read_cards(self.page)
        expected = self.shop.filter("茶具", None, 6000)
        cap_label = self.page.inner_text("#price-cap-out")
        highest = max(parse_cents(c["price"].split(" – ")[0]) for c in cards) if cards else 0
        filtered_ok = (cap == 6000 and cap_label == fmt_cents(6000)
                       and [c["id"] for c in cards] == [p["product_id"] for p in expected]
                       and all(parse_cents(c["price"].split(" – ")[0]) <= 6000 for c in cards)
                       and self.page.inner_text("#result-count") == "共 %d 件" % len(expected))

        # 等号边界：上限恰为某件器物的起价时它还在，低 1 分就消失
        edge = max(expected, key=lambda p: p["price_min"])
        edge_price = edge["price_min"]
        unique = sum(1 for p in self.shop.filter("茶具") if p["price_min"] == edge_price) == 1
        cap_eq = self.set_cap(edge_price)
        eq_cards = read_cards(self.page)
        eq_expected = self.shop.filter("茶具", None, edge_price)
        eq_count = self.page.inner_text("#result-count")
        cap_low = self.set_cap(edge_price - 1)
        low_cards = read_cards(self.page)
        low_expected = self.shop.filter("茶具", None, edge_price - 1)
        low_count = self.page.inner_text("#result-count")
        eq_ok = (unique and cap_eq == edge_price and eq_count == "共 %d 件" % len(eq_expected)
                 and [c["id"] for c in eq_cards] == [p["product_id"] for p in eq_expected]
                 and edge["product_id"] in [c["id"] for c in eq_cards])
        low_ok = (cap_low == edge_price - 1 and low_count == "共 %d 件" % len(low_expected)
                  and [c["id"] for c in low_cards] == [p["product_id"] for p in low_expected]
                  and edge["product_id"] not in [c["id"] for c in low_cards])
        self.page.click('.tab[data-category="花器"]')
        vase = self.slider()
        ok = (tea == (self.shop.price_bounds("茶具")[0], self.shop.price_bounds("茶具")[1], self.shop.price_bounds("茶具")[1])
              and vase == (self.shop.price_bounds("花器")[0], self.shop.price_bounds("花器")[1], self.shop.price_bounds("花器")[1])
              and filtered_ok and eq_ok and low_ok)
        return ok, "茶具滑块 %d–%d 值 %d；上限调到 %d 时 %d 件、最高起价 %d 分；上限 %d（%s 的起价）时 %d 件、%d 时 %d 件；花器滑块 %d–%d 值 %d" % (
            tea[0], tea[1], tea[2], cap, len(cards), highest, edge_price, edge["product_id"],
            len(eq_cards), edge_price - 1, len(low_cards), vase[0], vase[1], vase[2])

    def f4(self):
        pid, first, second = two_glaze_product(self.shop)
        sizes_first = self.shop.sizes(pid, first)
        sizes_second = self.shop.sizes(pid, second)
        self.product(pid)
        got_sizes1 = self.sizes()
        r1 = self.readouts()
        self.page.click('#opt-glaze button[data-glaze="%s"]' % second)
        got_sizes2 = self.sizes()
        r2 = self.readouts()
        self.page.click('#opt-size button[data-size="%d"]' % sizes_second[1]["size_ml"])
        r3 = self.readouts()
        self.page.fill("#qty", "3")
        r4 = self.readouts()

        def want(row: dict, qty: int):
            return (row["unit_price_cents"], detail_stock(row["stock"]), fmt_cents(row["unit_price_cents"] * qty))

        ok = (got_sizes1 == [r["size_ml"] for r in sizes_first] and r1 == want(sizes_first[0], 1)
              and got_sizes2 == [r["size_ml"] for r in sizes_second] and r2 == want(sizes_second[0], 1)
              and r2[0] != r1[0] and r3 == want(sizes_second[1], 1) and r3[0] != r2[0]
              and r4 == want(sizes_second[1], 3))
        return ok, "%s %d ml：单价 %d、库存 %s、小计 %s；换 %s 后尺寸选项 [%s]，%d ml：单价 %d、库存 %s、小计 %s；换 %d ml：单价 %d、库存 %s；数量 3 小计 %s" % (
            first, sizes_first[0]["size_ml"], r1[0], r1[1], r1[2], second, "/".join(str(s) for s in got_sizes2),
            sizes_second[0]["size_ml"], r2[0], r2[1], r2[2], sizes_second[1]["size_ml"], r3[0], r3[1], r4[2])

    def f5(self):
        sold = self.shop.sold_out_row()
        self.product(sold["product_id"])
        self.select(sold)
        sold_stock = self.page.inner_text("#read-stock").strip()
        sold_disabled = self.page.is_disabled("#add-to-cart")
        sold_hint = self.page.inner_text("#detail-hint")
        sold_sub = self.page.inner_text("#read-subtotal").strip()
        before = self.count()
        self.page.click("#add-to-cart", force=True)
        after_sold = self.count()

        low = self.shop.low_stock_row()
        self.product(low["product_id"])
        self.select(low)
        self.page.fill("#qty", "3")
        over_disabled = self.page.is_disabled("#add-to-cart")
        over_hint = self.page.inner_text("#detail-hint")
        over_sub = self.page.inner_text("#read-subtotal").strip()
        before_over = self.count()
        self.page.click("#add-to-cart", force=True)
        after_over = self.count()

        invalid = []
        for raw in ("0", "-1", "1.5"):
            self.page.fill("#qty", raw)
            invalid.append((self.page.is_disabled("#add-to-cart"),
                            self.page.inner_text("#detail-hint").strip(),
                            self.page.inner_text("#read-subtotal").strip()))
        self.page.fill("#qty", "2")
        ok_disabled = not self.page.is_disabled("#add-to-cart")
        ok_sub = self.page.inner_text("#read-subtotal").strip()
        self.page.click("#add-to-cart")
        after_add = self.count()

        whole = self.shop.sold_out_product()
        self.product(whole)
        whole_disabled = True
        for row in self.shop.products[whole]["skus"]:
            self.select(row)
            whole_disabled = whole_disabled and self.page.is_disabled("#add-to-cart")

        invalid_ok = all(disabled and "1 以上的整数" in hint and sub == "—" for disabled, hint, sub in invalid)
        ok = (sold_stock == "已售罄" and sold_disabled and "已售罄" in sold_hint and sold_sub == "—" and after_sold == before
              and over_disabled and ("库存只剩 %d 件" % low["stock"]) in over_hint and over_sub == "—"
              and after_over == before_over and invalid_ok
              and ok_disabled and ok_sub == fmt_cents(low["unit_price_cents"] * 2)
              and after_add == before_over + 2 and whole_disabled)
        return ok, "售罄规格：库存读数「%s」、按钮禁用=%s、小计 %s、购物车 %d→%d；数量 3 > 库存 %d：按钮禁用=%s、提示「%s」、小计 %s、购物车 %d→%d；数量 0/−1/1.5：按钮禁用=%s、小计=%s、提示「%s」；数量 2：可加购、小计 %s、购物车 %d 件；整件售罄器物按钮禁用=%s" % (
            sold_stock, "是" if sold_disabled else "否", sold_sub, before, after_sold, low["stock"],
            "是" if over_disabled else "否", over_hint, over_sub, before_over, after_over,
            "是" if invalid_ok else "否", invalid[0][2] if invalid else "—", invalid[0][1] if invalid else "—",
            ok_sub, after_add, "是" if whole_disabled else "否")

    def f6(self):
        self.clear_cart()
        self.close_drawer()
        row = self.shop.roomy_row()
        self.add(row, 1)
        self.open_drawer()
        l1, t1 = read_lines(self.page), read_totals(self.page)
        self.page.click('#drawer .cart-line[data-sku="%s"] button[data-act="inc"]' % row["sku"])
        l2, t2 = read_lines(self.page), read_totals(self.page)
        self.page.reload()
        self.page.wait_for_selector("#detail-title")
        self.open_drawer()
        l3, t3 = read_lines(self.page), read_totals(self.page)
        self.page.click('#drawer .cart-line[data-sku="%s"] button[data-act="remove"]' % row["sku"])
        l4 = read_lines(self.page)
        empty_visible = self.page.is_visible("#drawer [data-cart-empty]")
        self.close_drawer()

        def line_ok(lines, qty):
            return (len(lines) == 1 and lines[0]["sku"] == row["sku"] and lines[0]["title"] == row["title"]
                    and lines[0]["qty"] == qty
                    and lines[0]["spec"] == "%s · %d ml · %s" % (row["glaze"], row["size_ml"], fmt_cents(row["unit_price_cents"]))
                    and parse_cents(lines[0]["sub"]) == row["unit_price_cents"] * qty)

        # 最高档提示：小计到了最高档，提示不能是空的
        top_limit = max(t for t, _d in self.shop.tiers)
        top = next(r for r in self.shop.rows if r["stock"] >= 5 and r["unit_price_cents"] * 5 >= top_limit)
        self.add(top, 5)
        self.open_drawer()
        top_hint = self.page.inner_text('#drawer [data-role="promo-hint"]').strip()
        top_totals = read_totals(self.page)
        self.page.click("#drawer [data-cart-clear]")
        self.close_drawer()

        # 存储里同一规格出现两次：合并成一行、数量相加
        self.page.evaluate(
            "([key, sku]) => localStorage.setItem(key, JSON.stringify([{ sku: sku, qty: 1 }, { sku: sku, qty: 2 }]))",
            [CART_KEY, row["sku"]])
        self.page.reload()
        self.page.wait_for_selector("#detail-title")
        self.open_drawer()
        dup_lines = read_lines(self.page)
        dup_totals = read_totals(self.page)
        self.page.click('#drawer .cart-line[data-sku="%s"] button[data-act="inc"]' % row["sku"])
        dup_after_inc = read_lines(self.page)
        self.page.click('#drawer .cart-line[data-sku="%s"] button[data-act="remove"]' % row["sku"])
        dup_after_remove = read_lines(self.page)
        self.close_drawer()

        # 另一标签页清掉购物车：本页要跟着清空
        self.add(row, 1)
        before_sync = self.count()
        other = self.ctx.new_page()
        other.goto(self.base + "index.html")
        other.wait_for_selector("#grid .card")
        other.evaluate("key => localStorage.removeItem(key)", CART_KEY)
        try:
            self.page.wait_for_function("() => document.querySelector('[data-cart-count]').textContent === '0'")
            synced = True
        except Exception:  # noqa: BLE001 - 没同步就是超时
            synced = False
        other.close()
        self.open_drawer()
        sync_empty = (self.page.locator("#drawer .cart-line").count() == 0
                      and self.page.is_visible("#drawer [data-cart-empty]"))
        self.close_drawer()

        ok = (line_ok(l1, 1) and t1 == self.shop.totals([(row["sku"], 1)])
              and line_ok(l2, 2) and t2 == self.shop.totals([(row["sku"], 2)])
              and l3 == l2 and t3 == t2 and l4 == [] and empty_visible
              and top_hint == "已享最高档满减" and top_totals == self.shop.totals([(top["sku"], 5)])
              and line_ok(dup_lines, 3) and dup_totals == self.shop.totals([(row["sku"], 3)])
              and line_ok(dup_after_inc, 4) and dup_after_remove == []
              and before_sync == 1 and synced and sync_empty)
        return ok, "加购后 %d 行、数量 %d、合计 %d；点 + 后数量 %d、行小计 %s、合计 %d；刷新后 %d 行、数量 %d、合计 %d；删除后 %d 行、空状态%s；最高档提示「%s」；存储重复两条合并为 %d 行、数量 %d，点 + 后 %d、删除后 %d 行；另一标签页清空后本页角标同步=%s、空状态%s" % (
            len(l1), l1[0]["qty"] if l1 else 0, t1["subtotal"], l2[0]["qty"] if l2 else 0,
            l2[0]["sub"] if l2 else "—", t2["subtotal"], len(l3), l3[0]["qty"] if l3 else 0, t3["subtotal"],
            len(l4), "可见" if empty_visible else "不可见", top_hint, len(dup_lines),
            dup_lines[0]["qty"] if dup_lines else 0, len(dup_after_inc), len(dup_after_remove),
            "是" if synced else "否", "可见" if sync_empty else "不可见")

    def v3(self):
        category, glaze, low = zero_combo(self.shop)
        self.index()
        self.page.click('.tab[data-category="%s"]' % category)
        self.page.click('.chip[data-glaze="%s"]' % glaze)
        self.page.focus("#price-cap")
        self.page.keyboard.press("Home")
        cards0 = self.page.locator("#grid .card").count()
        count_text = self.page.inner_text("#result-count")
        empty_visible = self.page.is_visible("#empty-filter")
        reset_label = self.page.inner_text("#empty-reset")
        self.page.click("#empty-reset")
        cards1 = self.page.locator("#grid .card").count()
        empty_hidden_after = self.page.is_hidden("#empty-filter")

        row = self.shop.roomy_row()
        self.add(row, 1)
        self.open_drawer()
        cart_lines = self.page.locator("#drawer .cart-line").count()
        cart_empty_when_filled = self.page.is_visible("#drawer [data-cart-empty]")
        self.page.click("#drawer [data-cart-clear]")
        cart_empty = self.page.is_visible("#drawer [data-cart-empty]")
        checkout_disabled = self.page.is_disabled("#drawer [data-cart-checkout]")
        totals0 = read_totals(self.page)
        self.close_drawer()

        sold = self.shop.sold_out_row()
        self.product(sold["product_id"])
        self.select(sold)
        style = self.page.eval_on_selector(
            "#add-to-cart", "el => { const s = getComputedStyle(el); return [s.backgroundColor, s.cursor]; }")

        ok = (cards0 == 0 and count_text == "共 0 件" and empty_visible and reset_label == "重置筛选" and cards1 == 40
              and empty_hidden_after and cart_lines == 1 and not cart_empty_when_filled
              and cart_empty and checkout_disabled and all(v == 0 for v in totals0.values())
              and style[0] == rgb(PALETTE["禁用底色"]) and style[1] == "not-allowed")
        return ok, "筛选无结果（%s+%s+上限 %d）：卡片 %d、空状态%s；重置后 %d 件、空状态%s；购物车非空 %d 行时空状态%s，清空后空状态%s、去结算%s、四行金额合计 %d；禁用加购按钮 %s / %s" % (
            category, glaze, low, cards0, "可见" if empty_visible else "不可见", cards1,
            "隐藏" if empty_hidden_after else "仍可见", cart_lines,
            "不可见" if not cart_empty_when_filled else "可见",
            "可见" if cart_empty else "不可见", "禁用" if checkout_disabled else "可点", sum(totals0.values()),
            style[0], style[1])

    def v2(self):
        css = read_text(REF / "assets/store.css")
        hexes = {h.upper() for h in re.findall(r"#[0-9A-Fa-f]{6}\b", css)}
        other = len(re.findall(r"#[0-9A-Fa-f]{3}\b", css)) + len(re.findall(r"\b(?:rgba?|hsla?)\s*\(", css))
        palette_ok = hexes == set(PALETTE.values()) and other == 0

        self.product("CJ01")
        self.page.hover("#add-to-cart")
        hover_bg = self.page.eval_on_selector("#add-to-cart", "el => getComputedStyle(el).backgroundColor")

        self.index()
        focused = False
        for _ in range(12):
            self.page.keyboard.press("Tab")
            if self.page.evaluate("() => !!document.activeElement && document.activeElement.classList.contains('tab')"):
                focused = True
                break
        outline = self.page.eval_on_selector(
            ".tab:focus", "el => { const s = getComputedStyle(el); return [s.outlineStyle, s.outlineWidth, s.outlineColor]; }"
        ) if focused else ["none", "0px", "transparent"]
        width = float(outline[1].replace("px", "") or 0)
        ok = (palette_ok and hover_bg == rgb(PALETTE["主色悬停"]) and outline[0] == "solid"
              and width >= 2 and outline[2] == rgb(PALETTE["主色"]))
        return ok, "样式表颜色 %d 个（色板九值%s，其它写法 %d 处）；悬停背景 %s；焦点环 %s %s %s" % (
            len(hexes), "齐" if hexes == set(PALETTE.values()) else "不齐", other, hover_bg,
            outline[0], outline[1], outline[2])

    def build_boundaries(self) -> None:
        """在页面上真实加购、在抽屉里调数量，凑出八个边界小计并读数。"""
        for target, parts in BOUNDARY_PLAN:
            self.clear_cart()
            self.close_drawer()
            for price, _qty in parts:
                self.add(self.shop.by_price[price], 1)
            self.open_drawer()
            for price, qty in parts:
                row = self.shop.by_price[price]
                for _ in range(qty - 1):
                    self.page.click('#drawer .cart-line[data-sku="%s"] button[data-act="inc"]' % row["sku"])
            record = {
                "totals": read_totals(self.page),
                "discount_text": self.page.inner_text('#drawer [data-role="discount"]'),
                "hint": self.page.inner_text('#drawer [data-role="promo-hint"]'),
                "lines": read_lines(self.page),
            }
            if target == PERSIST_TARGET:
                before = {"lines": record["lines"], "totals": record["totals"],
                          "storage": self.page.evaluate("key => localStorage.getItem(key)", CART_KEY)}
                self.page.reload()
                self.page.wait_for_selector("#detail-title")
                self.open_drawer()
                after = {"lines": read_lines(self.page), "totals": read_totals(self.page),
                         "storage": self.page.evaluate("key => localStorage.getItem(key)", CART_KEY)}
                self.persist = {"before": before, "after": after}
            self.boundaries[target] = record
            self.close_drawer()

    def f7(self):
        self.build_boundaries()
        a, b = self.boundaries[19899], self.boundaries[19900]
        edge_ok = (a["totals"]["subtotal"] == 19899 and a["totals"]["discount"] == 0 and a["discount_text"] == "¥0.00"
                   and a["hint"] == "再买 ¥0.01 可减 ¥10.00"
                   and b["totals"]["subtotal"] == 19900 and b["totals"]["discount"] == 1000 and b["discount_text"] == "−¥10.00")

        # 按表计算：只在这一页把页面读取的满减表换成另一张，看抽屉是不是跟着换
        ctx = self.browser.new_context(viewport=VIEWPORT, locale="zh-CN", timezone_id="Asia/Shanghai")
        ctx.set_default_timeout(15000)
        ctx.add_init_script(TIER_OVERRIDE_JS)
        page = ctx.new_page()
        row = self.shop.by_price[6633]
        page.goto(self.base + "product.html?id=" + row["product_id"])
        page.wait_for_selector("#spec-body tr")
        page.click('#opt-glaze button[data-glaze="%s"]' % row["glaze"])
        page.click('#opt-size button[data-size="%d"]' % row["size_ml"])
        page.fill("#qty", "1")
        page.click("#add-to-cart")
        page.click("#cart-toggle")
        one = read_totals(page)
        hint_one = page.inner_text('#drawer [data-role="promo-hint"]').strip()
        for _ in range(2):
            page.click('#drawer .cart-line[data-sku="%s"] button[data-act="inc"]' % row["sku"])
        three = read_totals(page)
        hint_three = page.inner_text('#drawer [data-role="promo-hint"]').strip()
        ctx.close()
        custom = Shop(self.shop.rows, self.shop.header, CUSTOM_TIERS)
        table_ok = (one == custom.totals([(row["sku"], 1)]) and three == custom.totals([(row["sku"], 3)])
                    and one["discount"] == 300 and three["discount"] == 900
                    and hint_one == "再买 ¥83.67 可减 ¥9.00" and hint_three == "已享最高档满减")
        return edge_ok and table_ok, "小计 19899：满减 %s，提示「%s」；小计 19900：满减 %s；换表（5000 减 300、15000 减 900）后：6633→%d、19899→%d，提示「%s」" % (
            a["discount_text"], a["hint"], b["discount_text"], one["discount"], three["discount"], hint_three)

    def q1(self):
        parts = []
        ok = bool(self.boundaries)
        for target in sorted(self.boundaries):
            t = self.boundaries[target]["totals"]
            good = (t["subtotal"] == target and t["shipping"] == SHIPPING
                    and t["discount"] == self.shop.discount(t["subtotal"])
                    and t["total"] == t["subtotal"] - t["discount"] + SHIPPING)
            ok = ok and good
            parts.append("%d−%d+%d=%d" % (t["subtotal"], t["discount"], t["shipping"], t["total"]))
        return ok, "；".join(parts)

    def q2(self):
        parts = []
        ok = bool(self.boundaries)
        for target in sorted(self.boundaries):
            got = self.boundaries[target]["totals"]["discount"]
            want = self.shop.discount(target)
            ok = ok and got == want
            parts.append("%d→%d/%d" % (target, got, want))
        return ok, "小计→实测/表算：" + "、".join(parts)

    def q3(self):
        before, after = self.persist["before"], self.persist["after"]
        lines = [(l["sku"], l["qty"]) for l in before["lines"]]
        stored = json.loads(before["storage"] or "[]")
        stored_pairs = sorted((item["sku"], item["qty"]) for item in stored)
        sum_ok = before["totals"]["subtotal"] == sum(self.shop.by_sku[s]["unit_price_cents"] * q for s, q in lines)
        ok = (len(lines) == 2 and before["lines"] == after["lines"] and before["totals"] == after["totals"]
              and before["storage"] == after["storage"] and sum_ok and stored_pairs == sorted(lines)
              and before["totals"]["subtotal"] == PERSIST_TARGET)
        return ok, "刷新前 %d 行合计 %d，刷新后 %d 行合计 %d；各行之和 %d；localStorage %s" % (
            len(before["lines"]), before["totals"]["subtotal"], len(after["lines"]), after["totals"]["subtotal"],
            sum(self.shop.by_sku[s]["unit_price_cents"] * q for s, q in lines),
            "、".join("%s×%d" % pair for pair in stored_pairs))

    def f8(self):
        self.open_drawer()
        cart_lines = [(l["sku"], l["qty"]) for l in read_lines(self.page)]
        cart_totals = read_totals(self.page)
        self.first_order = {"lines": cart_lines, "total": cart_totals["total"]}
        self.page.click("#drawer [data-cart-checkout]")
        self.page.wait_for_selector("#checkout-form")
        summary_lines = read_lines(self.page, "#summary")
        summary_totals = read_totals(self.page, "#summary")

        def fill(buyer):
            for key, sel in (("name", "#f-name"), ("phone", "#f-phone"), ("address", "#f-address")):
                self.page.fill(sel, buyer[key])

        def errors():
            return [self.page.inner_text(sel).strip() for sel in ("#err-name", "#err-phone", "#err-address")]

        fill(INVALID_BUYER)
        self.page.click("#submit-order")
        first_errors = errors()
        focus = self.page.evaluate("() => document.activeElement.id")
        confirm_hidden = self.page.is_hidden("#order-confirm")

        # 边界输入：每次只改一项，只应在对应的一项报错
        fields = ("name", "phone", "address")
        cases = [
            ("name", {"name": NAME_21}),
            ("name", {"name": "·张三"}),
            ("name", {"name": "张三·"}),
            ("address", {"address": ADDRESS_NO_KEYWORD}),
            ("address", {"address": VALID_BUYER["address"] + "\n3 单元"}),
        ]
        boundary = []
        for field, override in cases:
            buyer = dict(VALID_BUYER)
            buyer.update(override)
            fill(buyer)
            self.page.click("#submit-order")
            wrong = [fields[i] for i, text in enumerate(errors()) if text]
            boundary.append(wrong == [field] and self.page.is_hidden("#order-confirm"))

        buyer = dict(VALID_BUYER)
        buyer["name"] = NAME_20
        fill(buyer)
        self.page.click("#submit-order")
        self.page.wait_for_selector("#order-confirm:not([hidden])")
        number = self.page.inner_text("#confirm-no")
        info = self.page.inner_text("#confirm-info")
        rows = self.page.eval_on_selector_all("#confirm-body tr", "els => els.map(e => e.dataset.sku)")
        total = parse_cents(self.page.inner_text("#confirm-total"))
        cart_after = self.page.evaluate("key => localStorage.getItem(key)", CART_KEY)

        ok = (summary_totals == cart_totals and len(summary_lines) == len(cart_lines)
              and all(first_errors) and focus == "f-name" and confirm_hidden and all(boundary)
              and number == "订单号 SU-0001" and all(v in info for v in buyer.values())
              and sorted(rows) == sorted(sku for sku, _ in cart_lines) and total == cart_totals["total"]
              and cart_after == "[]")
        return ok, "不合规提交：提示 %d 条、焦点 %s、确认区%s；边界输入（姓名 21 字、姓名首间隔号、姓名尾间隔号、地址无省市区县、地址含换行）：%d/5 组只在对应项报错；合规提交（姓名 20 字）：%s、明细 %d 行、应付 %d 分、购物车 %s" % (
            sum(1 for e in first_errors if e), focus, "隐藏" if confirm_hidden else "出现",
            sum(1 for ok_case in boundary if ok_case), number, len(rows), total, cart_after)

    def q5(self):
        first_total = parse_cents(self.page.inner_text("#confirm-total"))
        row = self.shop.buyable_cheapest()
        self.index()
        self.page.click('#grid .card[data-product-id="%s"] .card-title a' % row["product_id"])
        self.page.wait_for_selector("#add-to-cart")
        self.page.click("#add-to-cart")
        self.open_drawer()
        expected = self.shop.totals([(row["sku"], 1)])
        self.page.click("#drawer [data-cart-checkout]")
        self.page.wait_for_selector("#checkout-form")
        for key, value in (("name", "#f-name"), ("phone", "#f-phone"), ("address", "#f-address")):
            self.page.fill(value, VALID_BUYER[key])
        self.page.click("#submit-order")
        self.page.wait_for_selector("#order-confirm:not([hidden])")
        second_no = self.page.inner_text("#confirm-no")
        second_total = parse_cents(self.page.inner_text("#confirm-total"))
        seq = self.page.evaluate("key => localStorage.getItem(key)", SEQ_KEY)
        ok = (first_total == self.first_order["total"]
              and second_no == "订单号 SU-0002" and second_total == expected["total"] and seq == "2")
        return ok, "第一单 %s 应付 %d 分；第二单 %s 应付 %d 分；localStorage 序号 %s" % ("SU-0001", first_total, second_no, second_total, seq)

    def q4(self):
        result = sweep_products(self.page, self.base, shop=self.shop, interactive=True)
        self.sweep = result
        ok = (result["readout_checked"] == 120 and not result["readout_bad"] and result["subtotal_ok"] == 120)
        return ok, "逐个规格点选后读数：单价与库存同 CSV 一致 %d/120；小计正确 %d/120" % (
            result["readout_checked"] - len(result["readout_bad"]), result["subtotal_ok"])


def http_pass(browser, base: str, shop: Shop, rep: Report) -> dict:
    ctx = browser.new_context(viewport=VIEWPORT, locale="zh-CN", timezone_id="Asia/Shanghai")
    ctx.set_default_timeout(15000)
    page = ctx.new_page()
    watch = Watcher(page)
    titles = {}
    for name, url in (("index", "index.html"), ("product", "product.html?id=CJ01"), ("checkout", "checkout.html")):
        page.goto(base + url)
        page.wait_for_selector("footer")
        titles[name] = page.title()
    shipping = page.evaluate("() => window.SHOP_META && window.SHOP_META.shipping_cents")

    suite = Suite(page, ctx, browser, base, shop)
    for code in EXEC_ORDER:
        rep.guard(code, getattr(suite, code.lower()))
    ctx.close()
    return {"watch": watch.summary(), "titles": titles, "shipping": shipping, "table": suite.sweep}


class EnvMissing(Exception):
    """运行环境缺 Playwright 或 Chromium。"""


def run_browser(shop: Shop, rep: Report) -> tuple[dict, dict]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise EnvMissing("环境缺 Playwright：请先运行 pip install playwright，再运行 playwright install chromium。") from exc

    server, base = start_server(REF)
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as exc:  # noqa: BLE001
                if "Executable doesn't exist" in str(exc):
                    raise EnvMissing("环境缺 Chromium：请运行 playwright install chromium。") from exc
                raise
            try:
                file_state = file_pass(browser, shop)
                http_state = http_pass(browser, base, shop, rep)
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
    return file_state, http_state


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    except (AttributeError, ValueError):
        pass

    rep = Report()
    for code, fn in (("S1", s1_files), ("S2", s2_requirements), ("S3", s3_rubric), ("S4", s4_licenses),
                     ("S6", s6_no_external), ("S11", s11_entry)):
        rep.guard(code, fn)
    try:
        shop = load_shop()
    except Exception as exc:  # noqa: BLE001
        shop = None
        for code in ("S9", "S10", "S12", "S13"):
            rep.add(code, False, "异常 %s：%s" % (type(exc).__name__, str(exc)[:120]))
    if shop is not None:
        rep.guard("S9", s9_data, shop)
        rep.guard("S12", s12_boundaries, shop)
        rep.guard("S13", s13_reference_mock, shop)

    try:
        if shop is None:
            raise RuntimeError("数据表无法读取")
        file_state, http_state = run_browser(shop, rep)
    except EnvMissing as exc:
        print(str(exc))
        for code in BROWSER_CODES:
            if code not in rep.rows:
                rep.skip(code)
    except Exception as exc:  # noqa: BLE001
        reason = "异常 %s：%s" % (type(exc).__name__, str(exc).splitlines()[0][:120] if str(exc) else "")
        for code in BROWSER_CODES:
            if code not in rep.rows:
                rep.add(code, False, "未执行：" + reason)
    else:
        rep.guard("S5", s5_topic, file_state, http_state)
        rep.guard("S7", s7_two_channels, file_state, http_state)
        rep.guard("S8", s8_skus, file_state, http_state)
        rep.guard("S10", s10_tiers, shop, http_state)

    sys.stdout.write("\n".join(rep.render()) + "\n")
    return rep.exit_code()


if __name__ == "__main__":
    sys.exit(main())
