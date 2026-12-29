# 素埏手作陶瓷器具店铺 · 参考成品

零构建、零外链的静态站点：三页（列表、详情、结算）加一个购物车抽屉。
不接账号、支付通道和真实订单，没有后端；数据是 `src/sku_data.js` 里的 120 行规格。

## 打开

在 `task/` 目录下，任选一种：

- 双击 `03-reference/index.html`（`file://` 直接打开）。
- 起一个静态站点：`python -m http.server 4173 --directory 03-reference`，然后访问 `http://127.0.0.1:4173/`。

两种方式都不需要联网，也不需要安装任何依赖。

## 判定

```
python 04-rubric/check.py
```

脚本自己起一个临时静态站点，用 `file://` 与 `http://` 各打开三页一次（`file://` 下另做 120 规格比对与加购后刷新仍在的冒烟），17 条判据在静态站点下逐条操作页面并输出 `编号 PASS/FAIL 实测值`；任何一条失败时退出码非 0。
需要 Python 3 与 Playwright（`pip install playwright` 后 `playwright install chromium`）。脚本不依赖当前工作目录，在 `task/` 下、仓库根目录或 `git clone` 的副本里都能跑。

## 目录

```
index.html            列表页：分类、釉色、价格上限三筛选联动 + 购物车抽屉
product.html          详情页：?id=<商品编号>，选釉色、尺寸、数量
checkout.html         结算页：三项校验 + 订单确认
assets/store.css      全站样式（九个色板取值，一个强调色）
assets/img/*.svg      40 张器物主图（由 tools/build_store.py 生成）
src/sku_data.js       数据：SHOP_META、SHOP_TIERS、SHOP_SKUS（由 tools/build_store.py 生成）
src/derive.js         派生层：按器物聚合规格、价格区间、库存合计、售罄标记、釉色分组计数、满减与应付
src/cart_store.js     购物车：状态、localStorage 持久化、抽屉与订单摘要渲染
```

三个脚本都是经典脚本，用全局变量传数据，所以 `file://` 下也能跑；页面里没有 `fetch`、没有 ES module、没有第三方库。

## 数据口径

- 金额在代码里一律是整数「分」，只在显示时格式化成「¥66.33」。
- 满减取满足「门槛 ≤ 小计」的最大一档，档位来自 `02-inputs/promo_tiers.csv`（19900 减 1000、29900 减 2000、49900 减 3500）；一档都不满足时为 0。
- 应付金额 = 小计 − 满减 + 运费，运费固定 1200 分，购物车为空时为 0。
- 售罄用 `stock = 0` 表示，价格不会写成 0。
- 购物车存在 `localStorage` 的 `sushan.cart.v1`；订单号序号存在 `sushan.order_seq.v1`，逐单加一，不取系统时间。

## 重新生成素材

```
python tools/build_store.py
```

脚本会重新写出 `02-inputs/shop_skus.csv`、`02-inputs/promo_tiers.csv`、`src/sku_data.js` 和 40 张主图，结果是确定的（不联网、不读外部文件、不依赖时间）。

## 已知边界

- 桌面 1440 宽为主，不做手机端；窗口宽度不超过 1180 像素时网格退到三列。
- 没有搜索、收藏、评价、登录。
- 提交订单只是演示：订单号与确认信息留在当前页面，刷新后不会保留订单记录。
