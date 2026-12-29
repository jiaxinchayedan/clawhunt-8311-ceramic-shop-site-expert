#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""素埏手作陶瓷器具店铺：生成输入素材与器物主图。

用法（在任意目录下）：python tools/build_store.py

生成：
  02-inputs/shop_skus.csv          120 行规格（40 件器物 × 3 个规格）
  02-inputs/promo_tiers.csv        阶梯满减档位
  03-reference/src/sku_data.js     页面读取的数据（经典脚本，全局变量）
  03-reference/assets/img/*.svg    40 张器物主图

脚本不联网、不读外部文件，所有数值都写在本文件里。
单价上下界、满减档位、运费、各分类用到的釉色，以及凑出金额边界的规格，
都在下面的常量与断言里；改动数据后断言会拦下不合要求的表。
"""
from __future__ import annotations

import csv
from pathlib import Path

TASK = Path(__file__).resolve().parents[1]
INPUTS = TASK / "02-inputs"
REF = TASK / "03-reference"
IMG_DIR = REF / "assets" / "img"

# ---------------------------------------------------------------- 店铺口径

BRAND = "素埏"
TAGLINE = "手作陶瓷器具"
SHIPPING_CENTS = 1200
ORDER_PREFIX = "SU"
STORAGE_PREFIX = "sushan"

# 单价上下界（分）。表里的最小值与最大值必须正好等于这两个数。
PRICE_MIN_CENTS = 1800
PRICE_MAX_CENTS = 42600

CATEGORIES = ["餐具", "茶具", "花器", "摆件"]
SIZES = {
    "餐具": [350, 600, 900],
    "茶具": [120, 220, 350],
    "花器": [800, 1500, 2400],
    "摆件": [150, 300, 500],
}

# 釉色：名称、SKU 里的缩写、主图与釉色点用的颜色、是否带铁斑
GLAZES = {
    "奶白": {"code": "NB", "hex": "#EFE8DA", "speckle": False},
    "苔绿": {"code": "TL", "hex": "#7E9A6B", "speckle": True},
    "雾蓝": {"code": "WL", "hex": "#8FA9BD", "speckle": False},
    "赭石": {"code": "ZS", "hex": "#B5714A", "speckle": True},
    "松烟": {"code": "SY", "hex": "#3A3A3C", "speckle": True},
    "栗壳": {"code": "LK", "hex": "#7A4B33", "speckle": True},
    "藕荷": {"code": "OH", "hex": "#C9A6B0", "speckle": False},
    "姜黄": {"code": "JH", "hex": "#D2A445", "speckle": False},
}
GLAZE_ORDER = list(GLAZES)

# 阶梯满减：门槛（分）、减免（分）。最低一档必须是 19900 / 1000。
TIERS = [(19900, 1000), (29900, 2000), (49900, 3500)]

# 单价 = 基准价 × 容量系数 × 釉色系数（千分比，整数运算后向下取整到分）
SIZE_PERMILLE = {
    "餐具": {350: 700, 600: 1000, 900: 1400},
    "茶具": {120: 680, 220: 1000, 350: 1450},
    "花器": {800: 620, 1500: 1000, 2400: 1550},
    "摆件": {150: 720, 300: 1000, 500: 1420},
}
GLAZE_PERMILLE = {
    "奶白": 940, "赭石": 970, "苔绿": 1000, "雾蓝": 1050,
    "松烟": 1060, "藕荷": 1120, "姜黄": 1030, "栗壳": 1080,
}

# ---------------------------------------------------------------- 器物表

# (商品编号, 名称, 分类, 基准价(分), [(釉色, [容量...]), ...])
# 每件器物恰好 3 个规格；同编号的名称与分类相同。
PRODUCTS = [
    ("DY01", "粗陶折沿钵", "餐具", 5200, [("奶白", [350, 600, 900])]),
    ("DY02", "手绘平盘", "餐具", 4600, [("奶白", [350]), ("苔绿", [600, 900])]),
    ("DY03", "素面高足碗", "餐具", 5800, [("赭石", [350, 600, 900])]),
    ("DY04", "叠烧小碟", "餐具", 4200, [("奶白", [350]), ("赭石", [600]), ("雾蓝", [900])]),
    ("DY05", "陶土焙烤盘", "餐具", 6400, [("雾蓝", [350, 600, 900])]),
    ("DY06", "竹节杯", "餐具", 4800, [("苔绿", [350, 600]), ("松烟", [900])]),
    ("DY07", "带盖炖盅", "餐具", 9400, [("松烟", [350, 600, 900])]),
    ("DY08", "浅釉圆碟", "餐具", 4400, [("奶白", [350, 600]), ("雾蓝", [900])]),
    ("DY09", "蒸饭陶釜", "餐具", 7600, [("赭石", [350, 600]), ("苔绿", [900])]),
    ("DY10", "手捏醋碟", "餐具", 4000, [("奶白", [350]), ("苔绿", [600]), ("松烟", [900])]),
    ("DY11", "长耳烤盘", "餐具", 8200, [("赭石", [350, 600, 900])]),
    ("DY12", "日式小钵", "餐具", 5000, [("苔绿", [350]), ("雾蓝", [600]), ("松烟", [900])]),
    ("CJ01", "柴烧手握杯", "茶具", 7000, [("奶白", [120, 220, 350])]),
    ("CJ02", "薄胎白瓷盏", "茶具", 5400, [("奶白", [120]), ("苔绿", [220, 350])]),
    ("CJ03", "铁胎小壶", "茶具", 9400, [("松烟", [120, 220, 350])]),
    ("CJ04", "直筒分茶器", "茶具", 4800, [("奶白", [120]), ("姜黄", [220]), ("藕荷", [350])]),
    ("CJ05", "柴烧煮水壶", "茶具", 9800, [("苔绿", [120, 220, 350])]),
    ("CJ06", "竹节储茶筒", "茶具", 6200, [("松烟", [120, 220]), ("姜黄", [350])]),
    ("CJ07", "手捏茶海", "茶具", 5600, [("藕荷", [120, 220, 350])]),
    ("CJ08", "折沿茶船", "茶具", 4400, [("奶白", [120, 220]), ("藕荷", [350])]),
    ("CJ09", "小口品茶盏", "茶具", 4200, [("苔绿", [120]), ("姜黄", [220]), ("松烟", [350])]),
    ("CJ10", "锡盖茶仓", "茶具", 8600, [("松烟", [120, 220, 350])]),
    ("CJ11", "带盖茶碗", "茶具", 6000, [("奶白", [120]), ("姜黄", [220, 350])]),
    ("CJ12", "手捏茶洗", "茶具", 3800, [("苔绿", [120]), ("藕荷", [220]), ("姜黄", [350])]),
    ("HQ01", "粗陶小口瓶", "花器", 16800, [("赭石", [800, 1500, 2400])]),
    ("HQ02", "折肩陶瓶", "花器", 22400, [("栗壳", [800, 1500]), ("雾蓝", [2400])]),
    ("HQ03", "长颈花入", "花器", 19600, [("苔绿", [800, 1500, 2400])]),
    ("HQ04", "手捏球形瓶", "花器", 18200, [("赭石", [800]), ("栗壳", [1500]), ("雾蓝", [2400])]),
    ("HQ05", "双耳挂釉瓶", "花器", 26200, [("雾蓝", [800, 1500, 2400])]),
    ("HQ06", "高足花台", "花器", 21000, [("赭石", [800, 1500]), ("苔绿", [2400])]),
    ("HQ07", "素烧筒形瓶", "花器", 25000, [("栗壳", [800, 1500, 2400])]),
    ("HQ08", "葫芦瓶", "花器", 23800, [("苔绿", [800]), ("雾蓝", [1500]), ("赭石", [2400])]),
    ("BJ01", "山形陶镇纸", "摆件", 3400, [("栗壳", [150, 300, 500])]),
    ("BJ02", "素烧小蘑菇", "摆件", 3000, [("藕荷", [150, 300]), ("姜黄", [500])]),
    ("BJ03", "陶土风铃", "摆件", 4200, [("松烟", [150, 300, 500])]),
    ("BJ04", "陶土小陀螺", "摆件", 2800, [("藕荷", [150]), ("姜黄", [300]), ("栗壳", [500])]),
    ("BJ05", "叠石摆件", "摆件", 2600, [("赭石", [150, 300, 500])]),
    ("BJ06", "陶土水滴", "摆件", 3200, [("栗壳", [150, 300]), ("松烟", [500])]),
    ("BJ07", "素面纸镇", "摆件", 3600, [("姜黄", [150, 300, 500])]),
    ("BJ08", "小陶铃", "摆件", 3000, [("藕荷", [150]), ("赭石", [300]), ("松烟", [500])]),
]

# 主图器形
SHAPE_OF = {
    "DY01": "bowl", "DY02": "plate", "DY03": "stembowl", "DY04": "saucer",
    "DY05": "oval", "DY06": "cup", "DY07": "jar", "DY08": "plate",
    "DY09": "pot", "DY10": "saucer", "DY11": "oval", "DY12": "bowl",
    "CJ01": "cup", "CJ02": "bowl", "CJ03": "pot", "CJ04": "cylinder",
    "CJ05": "pot", "CJ06": "cylinder", "CJ07": "jar", "CJ08": "dish",
    "CJ09": "bowl2", "CJ10": "jar", "CJ11": "bowl2", "CJ12": "basin",
    "HQ01": "vase", "HQ02": "vase2", "HQ03": "tallvase", "HQ04": "sphere",
    "HQ05": "twovase", "HQ06": "stembowl", "HQ07": "cylinder", "HQ08": "gourd",
    "BJ01": "stone", "BJ02": "mushroom", "BJ03": "bell", "BJ04": "top",
    "BJ05": "stone", "BJ06": "pot", "BJ07": "bar", "BJ08": "bell",
}

# 单价覆盖：凑金额边界用的规格，以及把上下界钉在 PRICE_MIN / PRICE_MAX 的规格
PRICE_OVERRIDES = {
    ("CJ01", "奶白", 220): 6633,     # ×3 = 19899
    ("CJ05", "苔绿", 220): 9950,     # ×2 = 19900
    ("CJ03", "松烟", 220): 9967,     # ×3 = 29901
    ("DY07", "松烟", 600): 10000,    # 与上面三个凑第二档、第三档的 ±1 分
    ("BJ05", "赭石", 150): PRICE_MIN_CENTS,
    ("HQ05", "雾蓝", 2400): PRICE_MAX_CENTS,
}

# 库存覆盖：售罄、只剩一两件、以及边界规格要有足够库存
STOCK_OVERRIDES = {
    ("CJ07", "藕荷", 120): 0, ("CJ07", "藕荷", 220): 0, ("CJ07", "藕荷", 350): 0,
    ("DY04", "雾蓝", 900): 0, ("HQ08", "苔绿", 800): 0, ("BJ02", "姜黄", 500): 0,
    ("DY06", "松烟", 900): 2, ("CJ02", "苔绿", 350): 1,
    ("HQ02", "栗壳", 800): 2, ("BJ06", "松烟", 500): 1,
    ("CJ01", "奶白", 220): 8, ("CJ05", "苔绿", 220): 6,
    ("CJ03", "松烟", 220): 9, ("DY07", "松烟", 600): 12,
}

# 判定要用的八个边界小计，以及凑出它们的规格与数量
BOUNDARY_BUILDS = {
    19899: [("CJ01-NB-220", 3)],
    19900: [("CJ05-TL-220", 2)],
    29899: [("CJ01-NB-220", 3), ("DY07-SY-600", 1)],
    29900: [("CJ05-TL-220", 2), ("DY07-SY-600", 1)],
    29901: [("CJ03-SY-220", 3)],
    49899: [("CJ01-NB-220", 3), ("DY07-SY-600", 3)],
    49900: [("CJ05-TL-220", 2), ("DY07-SY-600", 3)],
    49901: [("CJ03-SY-220", 3), ("DY07-SY-600", 2)],
}


# ---------------------------------------------------------------- 生成数据

def default_stock(pidx: int, glaze_idx: int, size_idx: int) -> int:
    return 4 + (pidx * 5 + glaze_idx * 3 + size_idx * 2) % 8


def build_rows() -> list[dict]:
    rows: list[dict] = []
    for pidx, (pid, title, category, base, glaze_specs) in enumerate(PRODUCTS):
        for glaze_idx, (glaze, sizes) in enumerate(glaze_specs):
            for size in sizes:
                size_idx = SIZES[category].index(size)
                price = base * SIZE_PERMILLE[category][size] * GLAZE_PERMILLE[glaze] // 1_000_000
                price = PRICE_OVERRIDES.get((pid, glaze, size), price)
                stock = STOCK_OVERRIDES.get((pid, glaze, size), default_stock(pidx, glaze_idx, size_idx))
                rows.append({
                    "sku": "%s-%s-%d" % (pid, GLAZES[glaze]["code"], size),
                    "product_id": pid,
                    "title": title,
                    "category": category,
                    "glaze": glaze,
                    "size_ml": size,
                    "unit_price_cents": price,
                    "stock": stock,
                })
    return rows


def validate(rows: list[dict]) -> None:
    assert len(rows) == 120, "规格行数必须是 120，实际 %d" % len(rows)
    assert len({r["sku"] for r in rows}) == 120, "sku 必须唯一"
    by_product: dict[str, list[dict]] = {}
    for r in rows:
        by_product.setdefault(r["product_id"], []).append(r)
    assert len(by_product) == 40, "器物必须是 40 件"
    for pid, rs in by_product.items():
        assert len(rs) == 3, "%s 必须恰好 3 个规格" % pid
        assert len({r["title"] for r in rs}) == 1 and len({r["category"] for r in rs}) == 1
    assert {r["category"] for r in rows} == set(CATEGORIES)
    prices = [r["unit_price_cents"] for r in rows]
    assert min(prices) == PRICE_MIN_CENTS and max(prices) == PRICE_MAX_CENTS, (min(prices), max(prices))
    assert all(isinstance(p, int) and p > 0 for p in prices)
    assert all(isinstance(r["stock"], int) and r["stock"] >= 0 for r in rows)
    assert all(isinstance(r["size_ml"], int) and r["size_ml"] > 0 for r in rows)
    assert sum(1 for r in rows if r["stock"] == 0) >= 2
    assert any(all(r["stock"] == 0 for r in rs) for rs in by_product.values())
    assert any(r["stock"] in (1, 2) for r in rows)
    # 同一釉色下，容量越大单价不低
    for pid, rs in by_product.items():
        by_glaze: dict[str, list[dict]] = {}
        for r in rs:
            by_glaze.setdefault(r["glaze"], []).append(r)
        for glaze, gs in by_glaze.items():
            gs.sort(key=lambda r: r["size_ml"])
            assert all(a["unit_price_cents"] <= b["unit_price_cents"] for a, b in zip(gs, gs[1:])), (pid, glaze)
    # 釉色分布
    glaze_categories: dict[str, set] = {}
    glaze_products: dict[str, set] = {}
    for r in rows:
        glaze_categories.setdefault(r["glaze"], set()).add(r["category"])
        glaze_products.setdefault(r["glaze"], set()).add(r["product_id"])
    for category in CATEGORIES:
        n = len({r["glaze"] for r in rows if r["category"] == category})
        assert n >= 3, "%s 至少 3 种釉色" % category
    assert sum(1 for s in glaze_categories.values() if len(s) < len(CATEGORIES)) >= 2
    assert all(len(s) >= 2 for s in glaze_products.values())
    # 满减档位
    assert TIERS[0] == (19900, 1000)
    assert all(a[0] < b[0] and a[1] < b[1] for a, b in zip(TIERS, TIERS[1:]))
    # 边界小计能凑出来，库存够用
    stock_of = {r["sku"]: r["stock"] for r in rows}
    price_of = {r["sku"]: r["unit_price_cents"] for r in rows}
    for target, build in BOUNDARY_BUILDS.items():
        assert sum(price_of[s] * q for s, q in build) == target, target
        assert all(stock_of[s] >= q for s, q in build), target


# ---------------------------------------------------------------- 写文件

CSV_FIELDS = ["sku", "product_id", "title", "category", "glaze", "size_ml", "unit_price_cents", "stock"]


def write_csvs(rows: list[dict]) -> None:
    INPUTS.mkdir(parents=True, exist_ok=True)
    with open(INPUTS / "shop_skus.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(CSV_FIELDS)
        for r in rows:
            w.writerow([r[k] for k in CSV_FIELDS])
    with open(INPUTS / "promo_tiers.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["threshold_cents", "discount_cents"])
        for threshold, discount in TIERS:
            w.writerow([threshold, discount])


def js_row(r: dict) -> str:
    return ('  {"sku": "%s", "product_id": "%s", "title": "%s", "category": "%s", "glaze": "%s", '
            '"size_ml": %d, "unit_price_cents": %d, "stock": %d}'
            % (r["sku"], r["product_id"], r["title"], r["category"], r["glaze"],
               r["size_ml"], r["unit_price_cents"], r["stock"]))


def write_js(rows: list[dict]) -> None:
    out = REF / "src" / "sku_data.js"
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = ["/* 由 tools/build_store.py 生成，请勿手改。金额单位：分。 */"]
    lines.append("window.SHOP_META = {")
    lines.append('  "brand": "%s",' % BRAND)
    lines.append('  "tagline": "%s",' % TAGLINE)
    lines.append('  "shipping_cents": %d,' % SHIPPING_CENTS)
    lines.append('  "order_prefix": "%s",' % ORDER_PREFIX)
    lines.append('  "storage_prefix": "%s",' % STORAGE_PREFIX)
    lines.append('  "categories": [%s],' % ", ".join('"%s"' % c for c in CATEGORIES))
    lines.append('  "glazes": [')
    lines.append(",\n".join('    {"name": "%s", "code": "%s", "hex": "%s"}'
                            % (g, GLAZES[g]["code"], GLAZES[g]["hex"]) for g in GLAZE_ORDER))
    lines.append("  ]")
    lines.append("};")
    lines.append("window.SHOP_TIERS = [")
    lines.append(",\n".join('  {"threshold_cents": %d, "discount_cents": %d}' % t for t in TIERS))
    lines.append("];")
    lines.append("window.SHOP_SKUS = [")
    lines.append(",\n".join(js_row(r) for r in rows))
    lines.append("];")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- 主图

CANVAS = 480
CX = 240
BASE_Y = 404
IMG_BG = "#E3E8E3"
CLAY = "#B8A48E"

# 器形：半宽、高度、轮廓 [(自上而下的位置 0–1, 半宽比例 0–1)]、附件
SHAPES = {
    "bowl": (150, 118, [(0, 1.0), (0.14, 0.98), (0.36, 0.86), (0.62, 0.6), (0.84, 0.38), (0.94, 0.32), (1.0, 0.32)], ()),
    "bowl2": (112, 122, [(0, 1.0), (0.12, 0.98), (0.4, 0.8), (0.7, 0.5), (0.9, 0.34), (1.0, 0.32)], ()),
    "basin": (164, 98, [(0, 1.0), (0.15, 0.98), (0.5, 0.9), (0.8, 0.72), (1.0, 0.62)], ()),
    "plate": (186, 56, [(0, 1.0), (0.22, 0.97), (0.5, 0.8), (0.78, 0.52), (0.92, 0.44), (1.0, 0.44)], ()),
    "saucer": (140, 40, [(0, 1.0), (0.25, 0.96), (0.55, 0.78), (0.85, 0.5), (1.0, 0.46)], ()),
    "dish": (178, 76, [(0, 1.0), (0.2, 0.98), (0.5, 0.86), (0.8, 0.6), (0.93, 0.5), (1.0, 0.5)], ()),
    "oval": (190, 52, [(0, 0.94), (0.3, 0.98), (0.7, 0.92), (0.92, 0.72), (1.0, 0.68)], ("ears2",)),
    "cup": (76, 128, [(0, 0.8), (0.14, 0.82), (0.5, 0.76), (0.84, 0.62), (1.0, 0.58)], ("handle",)),
    "jar": (118, 168, [(0, 0.6), (0.06, 0.68), (0.2, 0.92), (0.5, 1.0), (0.8, 0.86), (0.95, 0.6), (1.0, 0.58)], ()),
    "pot": (122, 148, [(0, 0.5), (0.08, 0.62), (0.2, 0.9), (0.5, 1.0), (0.8, 0.88), (0.95, 0.62), (1.0, 0.6)], ("spout", "handle")),
    "cylinder": (84, 188, [(0, 0.72), (0.1, 0.74), (0.5, 0.76), (0.9, 0.72), (1.0, 0.7)], ()),
    "vase": (104, 258, [(0, 0.3), (0.1, 0.26), (0.25, 0.4), (0.45, 0.92), (0.65, 1.0), (0.85, 0.62), (1.0, 0.5)], ()),
    "vase2": (110, 228, [(0, 0.34), (0.08, 0.32), (0.2, 0.3), (0.3, 0.95), (0.42, 1.0), (0.7, 0.8), (0.92, 0.55), (1.0, 0.5)], ()),
    "tallvase": (90, 300, [(0, 0.22), (0.25, 0.2), (0.4, 0.3), (0.55, 0.9), (0.75, 1.0), (0.9, 0.7), (1.0, 0.55)], ()),
    "sphere": (134, 188, [(0, 0.28), (0.1, 0.26), (0.18, 0.3), (0.3, 0.75), (0.5, 1.0), (0.7, 0.8), (0.9, 0.45), (1.0, 0.4)], ()),
    "twovase": (100, 250, [(0, 0.32), (0.1, 0.28), (0.25, 0.4), (0.45, 0.92), (0.65, 1.0), (0.85, 0.62), (1.0, 0.5)], ("ears",)),
    "stembowl": (140, 150, [(0, 1.0), (0.15, 0.95), (0.4, 0.6), (0.55, 0.3), (0.62, 0.22), (0.85, 0.3), (1.0, 0.42)], ()),
    "gourd": (104, 228, [(0, 0.2), (0.1, 0.22), (0.22, 0.5), (0.36, 0.52), (0.46, 0.38), (0.6, 0.8), (0.8, 1.0), (0.94, 0.8), (1.0, 0.5)], ()),
    "bell": (96, 140, [(0, 0.2), (0.08, 0.3), (0.2, 0.55), (0.55, 0.72), (0.85, 0.92), (0.95, 1.0), (1.0, 1.0)], ("loop",)),
    "top": (86, 122, [(0, 0.15), (0.15, 0.3), (0.4, 0.95), (0.55, 1.0), (0.7, 0.6), (0.9, 0.2), (1.0, 0.1)], ()),
    "bar": (160, 46, [(0, 0.86), (0.15, 0.98), (0.85, 1.0), (1.0, 0.9)], ()),
}

# 带盖的器物：碗身之后画一个盖子，盖住口沿
LID_PRODUCTS = {"DY07", "CJ10", "CJ11"}


def num(v: float) -> str:
    s = "%.1f" % v
    return s[:-2] if s.endswith(".0") else s


def mix(color: str, other: str, t: float) -> str:
    a = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(other[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02X%02X%02X" % tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def lighten(color: str, t: float) -> str:
    return mix(color, "#FFFFFF", t)


def darken(color: str, t: float) -> str:
    return mix(color, "#000000", t)


def smooth(pts: list[tuple[float, float]]) -> list[str]:
    """过各点的平滑曲线（Catmull-Rom 转三次贝塞尔）。"""
    out = []
    n = len(pts)
    for i in range(n - 1):
        p0 = pts[max(i - 1, 0)]
        p1 = pts[i]
        p2 = pts[i + 1]
        p3 = pts[min(i + 2, n - 1)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        out.append("C %s %s %s %s %s %s" % (num(c1[0]), num(c1[1]), num(c2[0]), num(c2[1]), num(p2[0]), num(p2[1])))
    return out


def open_path(pts: list[tuple[float, float]]) -> str:
    return "M %s %s " % (num(pts[0][0]), num(pts[0][1])) + " ".join(smooth(pts))


def closed_path(pts: list[tuple[float, float]]) -> str:
    left = [(2 * CX - x, y) for x, y in reversed(pts)]
    return " ".join(
        ["M %s %s" % (num(pts[0][0]), num(pts[0][1]))]
        + smooth(pts)
        + ["L %s %s" % (num(left[0][0]), num(left[0][1]))]
        + smooth(left)
        + ["Z"]
    )


class Lcg:
    """固定种子的线性同余发生器，保证每次生成的主图完全一样。"""

    def __init__(self, seed: int) -> None:
        self.s = seed % 2147483647 or 1

    def below(self, n: int) -> int:
        self.s = (self.s * 48271) % 2147483647
        return self.s % n


def render_svg(pid: str, glaze: str, shape: str, seed: int) -> str:
    base = GLAZES[glaze]["hex"]
    light = lighten(base, 0.24)
    dark = darken(base, 0.22)
    outline = darken(base, 0.42)
    rim = darken(base, 0.18)
    behind: list[str] = []
    body: list[str] = []
    top_y = BASE_Y

    if shape in SHAPES:
        half, height, prof, extras = SHAPES[shape]
        top_y = BASE_Y - height
        pts = [(CX + w * half, top_y + t * height) for t, w in prof]
        d = closed_path(pts)
        if "handle" in extras:
            x1 = CX + prof[1][1] * half * 0.92
            y1 = top_y + 0.2 * height
            y2 = top_y + 0.8 * height
            x2 = CX + prof[-2][1] * half * 0.9
            behind.append('<path d="M %s %s C %s %s %s %s %s %s" fill="none" stroke="%s" stroke-width="14" stroke-linecap="round"/>'
                          % (num(x1), num(y1), num(x1 + 56), num(y1), num(x2 + 56), num(y2), num(x2), num(y2), darken(base, 0.12)))
        if "spout" in extras:
            behind.append('<path d="M %s %s L %s %s L %s %s L %s %s Z" fill="%s" stroke="%s" stroke-width="2" stroke-linejoin="round"/>'
                          % (num(CX - 0.82 * half), num(top_y + 0.46 * height),
                             num(CX - 1.5 * half), num(top_y + 0.1 * height),
                             num(CX - 1.36 * half), num(top_y + 0.06 * height),
                             num(CX - 0.7 * half), num(top_y + 0.3 * height), darken(base, 0.08), outline))
        if "ears" in extras:
            for sign in (-1, 1):
                x1 = CX + sign * 0.34 * half
                behind.append('<path d="M %s %s C %s %s %s %s %s %s" fill="none" stroke="%s" stroke-width="10" stroke-linecap="round"/>'
                              % (num(x1), num(top_y + 0.2 * height),
                                 num(CX + sign * 0.78 * half), num(top_y + 0.17 * height),
                                 num(CX + sign * 0.78 * half), num(top_y + 0.36 * height),
                                 num(CX + sign * 0.4 * half), num(top_y + 0.36 * height), darken(base, 0.12)))
        if "ears2" in extras:
            for sign in (-1, 1):
                behind.append('<path d="M %s %s C %s %s %s %s %s %s" fill="none" stroke="%s" stroke-width="9" stroke-linecap="round"/>'
                              % (num(CX + sign * 0.9 * half), num(top_y + 0.3 * height),
                                 num(CX + sign * 1.2 * half), num(top_y + 0.1 * height),
                                 num(CX + sign * 1.2 * half), num(top_y + 0.78 * height),
                                 num(CX + sign * 0.88 * half), num(top_y + 0.72 * height), darken(base, 0.12)))
        if "loop" in extras:
            behind.append('<circle cx="%s" cy="%s" r="10" fill="none" stroke="%s" stroke-width="6"/>'
                          % (num(CX), num(top_y - 6), darken(base, 0.15)))
        body.append('<path d="%s" fill="url(#g)" stroke="%s" stroke-width="2" stroke-linejoin="round"/>' % (d, outline))
        rim_rx = prof[0][1] * half
        if pid in LID_PRODUCTS:
            lid_w = rim_rx * 0.92
            lid_h = max(12.0, height * 0.13)
            x1, x2, y = CX - lid_w, CX + lid_w, top_y + 2
            body.append('<path d="M %s %s C %s %s %s %s %s %s Z" fill="url(#g)" stroke="%s" stroke-width="2" stroke-linejoin="round"/>'
                        % (num(x1), num(y), num(x1), num(y - lid_h * 1.33), num(x2), num(y - lid_h * 1.33),
                           num(x2), num(y), outline))
            body.append('<ellipse cx="%s" cy="%s" rx="11" ry="7" fill="%s" stroke="%s" stroke-width="2"/>'
                        % (num(CX), num(y - lid_h + 1), darken(base, 0.1), outline))
        else:
            body.append('<ellipse cx="%s" cy="%s" rx="%s" ry="%s" fill="%s" stroke="%s" stroke-width="2"/>'
                        % (num(CX), num(top_y), num(rim_rx), num(max(5.0, rim_rx * 0.17)), rim, outline))
        hl = [(CX - w * half * 0.6, top_y + t * height) for t, w in prof if 0.1 <= t <= 0.82]
        if len(hl) >= 2:
            body.append('<path d="%s" fill="none" stroke="#FFFFFF" stroke-opacity="0.32" stroke-width="7" stroke-linecap="round"/>'
                        % open_path(hl))
        clip = '<path d="%s"/>' % d
        foot_w = prof[-1][1] * half
        foot = '<rect x="%s" y="%s" width="%s" height="9" rx="3" fill="%s"/>' % (
            num(CX - foot_w), num(BASE_Y - 3), num(foot_w * 2), CLAY)
        shadow_rx = max(foot_w * 1.7, 64)
    elif shape == "stone":
        top_y = BASE_Y - 214
        parts = [(118, 44, BASE_Y - 44), (86, 36, BASE_Y - 122), (58, 30, BASE_Y - 184)]
        for rx, ry, cy in parts:
            body.append('<ellipse cx="%s" cy="%s" rx="%s" ry="%s" fill="url(#g)" stroke="%s" stroke-width="2"/>'
                        % (num(CX), num(cy), num(rx), num(ry), outline))
        body.append('<ellipse cx="%s" cy="%s" rx="9" ry="20" fill="#FFFFFF" fill-opacity="0.28"/>' % (num(CX - 44), num(BASE_Y - 190)))
        body.append('<ellipse cx="%s" cy="%s" rx="10" ry="22" fill="#FFFFFF" fill-opacity="0.26"/>' % (num(CX - 62), num(BASE_Y - 128)))
        body.append('<ellipse cx="%s" cy="%s" rx="12" ry="24" fill="#FFFFFF" fill-opacity="0.24"/>' % (num(CX - 84), num(BASE_Y - 50)))
        clip = "".join('<ellipse cx="%s" cy="%s" rx="%s" ry="%s"/>' % (num(CX), num(cy), num(rx), num(ry)) for rx, ry, cy in parts)
        foot = ""
        shadow_rx = 150
    elif shape == "mushroom":
        top_y = BASE_Y - 236
        stem = '<rect x="%s" y="%s" width="72" height="130" rx="22" fill="%s" stroke="%s" stroke-width="2"/>' % (
            num(CX - 36), num(BASE_Y - 130), lighten(base, 0.35), outline)
        cap_d = ("M %s %s C %s %s %s %s %s %s C %s %s %s %s %s %s Z"
                 % (num(CX - 116), num(BASE_Y - 118), num(CX - 116), num(BASE_Y - 196), num(CX - 52), num(BASE_Y - 236),
                    num(CX), num(BASE_Y - 236), num(CX + 52), num(BASE_Y - 236), num(CX + 116), num(BASE_Y - 196),
                    num(CX + 116), num(BASE_Y - 118)))
        cap = '<path d="%s" fill="url(#g)" stroke="%s" stroke-width="2" stroke-linejoin="round"/>' % (cap_d, outline)
        spots = "".join('<ellipse cx="%s" cy="%s" rx="%s" ry="%s" fill="%s" fill-opacity="0.75"/>'
                        % (num(CX + dx), num(BASE_Y + dy), num(rx), num(ry), lighten(base, 0.4))
                        for dx, dy, rx, ry in [(-48, -168, 16, 10), (30, -196, 13, 8), (64, -146, 11, 7)])
        body = [stem, cap, spots]
        clip = '<path d="%s"/>' % cap_d
        foot = ""
        shadow_rx = 96
    else:
        raise ValueError(shape)

    speckles = ""
    if GLAZES[glaze]["speckle"]:
        rng = Lcg(seed * 7919 + 13)
        dots = []
        for _ in range(16 + rng.below(10)):
            x = CX - 190 + rng.below(381)
            y = int(top_y) + rng.below(int(BASE_Y - top_y) + 1)
            r = 1.5 + rng.below(4) / 2
            dots.append('<circle cx="%s" cy="%s" r="%s" fill="%s" fill-opacity="%s"/>'
                        % (num(x), num(y), num(r), darken(base, 0.5), num(0.22 + rng.below(20) / 100)))
        speckles = '<g clip-path="url(#c)">%s</g>' % "".join(dots)

    return "\n".join([
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d">' % (CANVAS, CANVAS, CANVAS, CANVAS),
        '  <defs>',
        '    <linearGradient id="g" x1="0" y1="0" x2="1" y2="0">',
        '      <stop offset="0" stop-color="%s"/>' % light,
        '      <stop offset="0.42" stop-color="%s"/>' % base,
        '      <stop offset="1" stop-color="%s"/>' % dark,
        '    </linearGradient>',
        '    <clipPath id="c">%s</clipPath>' % clip,
        '  </defs>',
        '  <rect width="%d" height="%d" fill="%s"/>' % (CANVAS, CANVAS, IMG_BG),
        '  <circle cx="%s" cy="%s" r="196" fill="#FFFFFF" fill-opacity="0.45"/>' % (num(CX), num(236)),
        '  <ellipse cx="%s" cy="%s" rx="%s" ry="10" fill="#1D2A26" fill-opacity="0.1"/>' % (num(CX), num(BASE_Y + 6), num(shadow_rx)),
        "  " + "".join(behind),
        "  " + "".join(body),
        "  " + foot,
        "  " + speckles,
        '</svg>',
        '',
    ])


def write_images(rows: list[dict]) -> None:
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    first_glaze = {}
    for r in rows:
        first_glaze.setdefault(r["product_id"], r["glaze"])
    for idx, (pid, _title, _cat, _base, _specs) in enumerate(PRODUCTS):
        svg = render_svg(pid, first_glaze[pid], SHAPE_OF[pid], idx + 1)
        (IMG_DIR / ("%s.svg" % pid)).write_text(svg, encoding="utf-8", newline="\n")


def main() -> None:
    rows = build_rows()
    validate(rows)
    write_csvs(rows)
    write_js(rows)
    write_images(rows)
    prices = [r["unit_price_cents"] for r in rows]
    per_category = {c: len({r["product_id"] for r in rows if r["category"] == c}) for c in CATEGORIES}
    print("规格 %d 行，器物 %d 件" % (len(rows), len({r["product_id"] for r in rows})))
    print("单价 %d–%d 分" % (min(prices), max(prices)))
    print("各分类器物数 %s" % per_category)
    print("已写入 %s、%s、%s 与 %s" % (INPUTS / "shop_skus.csv", INPUTS / "promo_tiers.csv",
                                     REF / "src" / "sku_data.js", IMG_DIR))


if __name__ == "__main__":
    main()
