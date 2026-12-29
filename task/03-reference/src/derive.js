/* 素埏店铺 · 数据派生层
 *
 * 只做纯计算，不碰 DOM、不碰 localStorage：
 *   - 把 120 行规格按器物聚合，派生价格区间、库存合计与售罄标记；
 *   - 按釉色分组计数，并按单价从低到高排序；
 *   - 三筛选（分类、釉色、价格上限）的筛选规则；
 *   - 购物车的满减与应付金额。
 * 经典脚本，挂在 window.ShopDerive 上；依赖 sku_data.js。
 */
(function (root) {
  'use strict';

  var meta = root.SHOP_META || {};
  var CATEGORY_ORDER = meta.categories || ['餐具', '茶具', '花器', '摆件'];
  var GLAZE_HEX = {};
  (meta.glazes || []).forEach(function (g) { GLAZE_HEX[g.name] = g.hex; });

  function bySize(a, b) { return a.size_ml - b.size_ml; }
  function byText(a, b) { return a < b ? -1 : (a > b ? 1 : 0); }

  /* 整数分格式化成「¥66.33」；负数用「−¥10.00」。 */
  function formatCents(cents) {
    var n = Math.round(Number(cents) || 0);
    var sign = n < 0 ? '−' : '';
    n = Math.abs(n);
    var yuan = Math.floor(n / 100);
    var fen = n % 100;
    return sign + '¥' + yuan + (fen < 10 ? '.0' : '.') + fen;
  }

  function sizeLabel(ml) { return ml + ' ml'; }

  function stockLabel(stock) { return stock > 0 ? '库存 ' + stock + ' 件' : '已售罄'; }

  function priceLabel(product) {
    if (product.priceMin === product.priceMax) return formatCents(product.priceMin);
    return formatCents(product.priceMin) + ' – ' + formatCents(product.priceMax);
  }

  function glazeHex(name) { return GLAZE_HEX[name] || ''; }

  /* 规格行 → 器物数组。数组按起价从低到高排，同价按商品编号。 */
  function buildCatalog(rows) {
    var map = {};
    var order = [];
    (rows || []).forEach(function (row) {
      var product = map[row.product_id];
      if (!product) {
        product = map[row.product_id] = {
          product_id: row.product_id,
          title: row.title,
          category: row.category,
          image: 'assets/img/' + row.product_id + '.svg',
          skus: [],
          glazes: [],
          priceMin: Infinity,
          priceMax: -Infinity,
          stockTotal: 0,
          soldOut: false
        };
        order.push(product);
      }
      product.skus.push(row);
      product.priceMin = Math.min(product.priceMin, row.unit_price_cents);
      product.priceMax = Math.max(product.priceMax, row.unit_price_cents);
      product.stockTotal += row.stock;
    });

    order.forEach(function (product) {
      var byGlaze = {};
      product.skus.forEach(function (sku) {
        var group = byGlaze[sku.glaze];
        if (!group) {
          group = byGlaze[sku.glaze] = { name: sku.glaze, sizes: [], minPrice: Infinity };
          product.glazes.push(group);
        }
        group.sizes.push(sku);
        group.minPrice = Math.min(group.minPrice, sku.unit_price_cents);
      });
      product.glazes.forEach(function (group) { group.sizes.sort(bySize); });
      product.glazes.sort(function (a, b) { return a.minPrice - b.minPrice || byText(a.name, b.name); });
      product.skus.sort(function (a, b) {
        return byText(a.glaze, b.glaze) || a.size_ml - b.size_ml;
      });
      product.soldOut = product.stockTotal === 0;
    });

    order.sort(function (a, b) { return a.priceMin - b.priceMin || byText(a.product_id, b.product_id); });
    return order;
  }

  /* 当前分类下的器物（「全部」时是全部）。 */
  function scopeProducts(products, category) {
    if (!category || category === '全部') return products.slice();
    return products.filter(function (p) { return p.category === category; });
  }

  /* 分类选项：全部 + 四个分类，各带器物件数。 */
  function categoryFacets(products) {
    var counts = {};
    products.forEach(function (p) { counts[p.category] = (counts[p.category] || 0) + 1; });
    var facets = [{ category: '全部', count: products.length }];
    CATEGORY_ORDER.forEach(function (category) {
      if (counts[category]) facets.push({ category: category, count: counts[category] });
    });
    return facets;
  }

  /* 釉色选项：按釉色分组计数，按该釉色下的最低单价从低到高排。 */
  function glazeFacets(products) {
    var map = {};
    products.forEach(function (p) {
      p.glazes.forEach(function (g) {
        var facet = map[g.name];
        if (!facet) facet = map[g.name] = { glaze: g.name, count: 0, minPrice: Infinity };
        facet.count += 1;
        facet.minPrice = Math.min(facet.minPrice, g.minPrice);
      });
    });
    return Object.keys(map).map(function (name) { return map[name]; })
      .sort(function (a, b) { return a.minPrice - b.minPrice || byText(a.glaze, b.glaze); });
  }

  /* 单价范围：给价格上限滑块用。 */
  function priceBounds(products) {
    var min = Infinity;
    var max = -Infinity;
    products.forEach(function (p) {
      min = Math.min(min, p.priceMin);
      max = Math.max(max, p.priceMax);
    });
    if (min === Infinity) return { min: 0, max: 0 };
    return { min: min, max: max };
  }

  /* 三筛选：分类、釉色、价格上限（按器物起价 ≤ 上限）。 */
  function filterProducts(products, filter) {
    var category = filter && filter.category;
    var glaze = filter && filter.glaze;
    var cap = filter ? filter.cap : null;
    return products.filter(function (p) {
      if (category && category !== '全部' && p.category !== category) return false;
      if (glaze && glaze !== '全部' && !p.glazes.some(function (g) { return g.name === glaze; })) return false;
      if (typeof cap === 'number' && p.priceMin > cap) return false;
      return true;
    });
  }

  function findSku(product, glaze, size) {
    var found = null;
    if (!product) return null;
    product.skus.forEach(function (sku) {
      if (sku.glaze === glaze && sku.size_ml === size) found = sku;
    });
    return found;
  }

  /* 满减：取满足「门槛 ≤ 小计」的最大一档；都不满足为 0。 */
  function pickDiscount(subtotal, tiers) {
    var best = null;
    (tiers || []).forEach(function (tier) {
      if (tier.threshold_cents <= subtotal && (!best || tier.threshold_cents > best.threshold_cents)) best = tier;
    });
    return best ? best.discount_cents : 0;
  }

  /* 下一档：还差多少分、到时能减多少。已是最高档时返回 null。 */
  function nextTier(subtotal, tiers) {
    var next = null;
    (tiers || []).forEach(function (tier) {
      if (tier.threshold_cents > subtotal && (!next || tier.threshold_cents < next.threshold_cents)) next = tier;
    });
    return next ? { gap: next.threshold_cents - subtotal, discount: next.discount_cents } : null;
  }

  /* 购物车金额：应付 = 小计 − 满减 + 运费；空购物车运费为 0。 */
  function summarizeCart(lines, tiers, shippingCents) {
    var subtotal = 0;
    var count = 0;
    (lines || []).forEach(function (line) {
      subtotal += line.unit_price_cents * line.qty;
      count += line.qty;
    });
    var discount = count ? pickDiscount(subtotal, tiers) : 0;
    var shipping = count ? shippingCents : 0;
    return {
      subtotal: subtotal,
      discount: discount,
      shipping: shipping,
      total: subtotal - discount + shipping,
      count: count,
      next: count ? nextTier(subtotal, tiers) : null
    };
  }

  root.ShopDerive = {
    formatCents: formatCents,
    sizeLabel: sizeLabel,
    stockLabel: stockLabel,
    priceLabel: priceLabel,
    glazeHex: glazeHex,
    buildCatalog: buildCatalog,
    scopeProducts: scopeProducts,
    categoryFacets: categoryFacets,
    glazeFacets: glazeFacets,
    priceBounds: priceBounds,
    filterProducts: filterProducts,
    findSku: findSku,
    pickDiscount: pickDiscount,
    nextTier: nextTier,
    summarizeCart: summarizeCart
  };
})(window);
