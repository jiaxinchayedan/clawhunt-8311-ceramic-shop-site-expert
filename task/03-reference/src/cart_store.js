/* 素埏店铺 · 购物车
 *
 * 购物车状态、localStorage 持久化，以及抽屉与订单摘要的渲染。
 * 经典脚本，挂在 window.ShopCart 上；依赖 sku_data.js 与 derive.js。
 * 金额一律整数分，只在显示时格式化。
 */
(function (root) {
  'use strict';

  var D = root.ShopDerive;
  var meta = root.SHOP_META || {};
  var prefix = meta.storage_prefix || 'shop';
  var CART_KEY = prefix + '.cart.v1';
  var SEQ_KEY = prefix + '.order_seq.v1';
  var TIERS = root.SHOP_TIERS || [];
  var SHIPPING = meta.shipping_cents || 0;
  var ORDER_PREFIX = meta.order_prefix || 'SU';

  var skuIndex = {};
  (root.SHOP_SKUS || []).forEach(function (sku) { skuIndex[sku.sku] = sku; });

  var fallback = [];      // localStorage 不可用时退回内存副本
  var storageBroken = false;
  var listeners = [];

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function toLine(sku, qty) {
    return {
      sku: sku.sku,
      qty: qty,
      unit_price_cents: sku.unit_price_cents,
      title: sku.title,
      product_id: sku.product_id,
      glaze: sku.glaze,
      size_ml: sku.size_ml,
      stock: sku.stock
    };
  }

  /* 只保留仍然有效的行：规格存在、未售罄、数量是不超过库存的正整数。 */
  function normalize(list) {
    var out = [];
    var seen = {};
    (list || []).forEach(function (item) {
      if (!item || typeof item.sku !== 'string') return;
      var sku = skuIndex[item.sku];
      if (!sku || sku.stock <= 0) return;
      var qty = Math.floor(Number(item.qty));
      if (!(qty >= 1)) return;
      if (Object.prototype.hasOwnProperty.call(seen, item.sku)) {
        out[seen[item.sku]].qty = Math.min(sku.stock, out[seen[item.sku]].qty + qty);
        return;
      }
      seen[item.sku] = out.push(toLine(sku, Math.min(sku.stock, qty))) - 1;
    });
    return out;
  }

  /* 读购物车。localStorage 可用时以存储为准：key 不存在就是空购物车（别的标签页清掉过），
   * 只有 localStorage 本身不可用时才退回内存副本。 */
  function load() {
    if (storageBroken) return normalize(fallback);
    var raw;
    try {
      raw = root.localStorage.getItem(CART_KEY);
    } catch (e) {
      storageBroken = true;
      return normalize(fallback);
    }
    if (raw === null) {
      fallback = [];
      return [];
    }
    var list = [];
    try { list = JSON.parse(raw); } catch (e) { list = []; }
    var lines = normalize(list);
    fallback = lines.slice();
    return lines;
  }

  function persist(lines) {
    fallback = lines.slice();
    var plain = lines.map(function (line) { return { sku: line.sku, qty: line.qty }; });
    try {
      root.localStorage.setItem(CART_KEY, JSON.stringify(plain));
    } catch (e) {
      storageBroken = true;      // 存不进去：之后只能靠内存副本
    }
    refresh();
  }

  function find(lines, sku) {
    var hit = null;
    lines.forEach(function (line) { if (line.sku === sku) hit = line; });
    return hit;
  }

  /* 加购：购物车里已有的同一规格也算进库存上限。 */
  function add(sku, qty) {
    var target = skuIndex[sku];
    var want = Math.floor(Number(qty));
    var lines = load();
    var line = find(lines, sku);
    var have = line ? line.qty : 0;
    if (!target || !(want >= 1)) return { ok: false, reason: 'invalid', added: 0, lineQty: have };
    if (target.stock <= 0) return { ok: false, reason: 'soldout', added: 0, lineQty: have };
    var room = target.stock - have;
    if (room <= 0) return { ok: false, reason: 'stock', added: 0, lineQty: have };
    var added = Math.min(room, want);
    if (line) line.qty += added; else lines.push(toLine(target, added));
    persist(lines);
    return { ok: true, reason: added < want ? 'partial' : '', added: added, lineQty: have + added };
  }

  function setQty(sku, qty) {
    var lines = load();
    var line = find(lines, sku);
    if (!line) return;
    var want = Math.floor(Number(qty));
    if (!(want >= 1)) {
      remove(sku);
      return;
    }
    line.qty = Math.min(line.stock, want);
    persist(lines);
  }

  function remove(sku) {
    var lines = load().filter(function (line) { return line.sku !== sku; });
    persist(lines);
  }

  function clear() {
    persist([]);
  }

  function totals() {
    return D.summarizeCart(load(), TIERS, SHIPPING);
  }

  /* 订单号：序号存在 localStorage 里逐单加一，不取系统时间。 */
  function nextOrderNo() {
    var seq = 0;
    try { seq = Math.floor(Number(root.localStorage.getItem(SEQ_KEY))); } catch (e) { seq = 0; }
    if (!(seq >= 0)) seq = 0;
    var next = seq + 1;
    var digits = String(next);
    while (digits.length < 4) digits = '0' + digits;
    return { number: ORDER_PREFIX + '-' + digits, seq: next };
  }

  function commitOrderNo(seq) {
    try { root.localStorage.setItem(SEQ_KEY, String(seq)); } catch (e) { /* 忽略 */ }
  }

  function stepButton(act, line, text, label) {
    var button = el('button', 'step', text);
    button.type = 'button';
    button.setAttribute('data-act', act);
    button.setAttribute('data-sku', line.sku);
    button.setAttribute('aria-label', label + '：' + line.title + ' ' + line.glaze + ' ' + D.sizeLabel(line.size_ml));
    return button;
  }

  function renderLines(list, lines) {
    var readonly = list.hasAttribute('data-readonly');
    list.textContent = '';
    lines.forEach(function (line) {
      var item = el('li', 'cart-line');
      item.setAttribute('data-sku', line.sku);

      var main = el('div', 'cart-line-main');
      var title = el('p', 'cart-line-title');
      var link = document.createElement('a');
      link.href = 'product.html?id=' + encodeURIComponent(line.product_id);
      link.textContent = line.title;
      title.appendChild(link);
      main.appendChild(title);
      main.appendChild(el('p', 'cart-line-spec',
        line.glaze + ' · ' + D.sizeLabel(line.size_ml) + ' · ' + D.formatCents(line.unit_price_cents)));
      item.appendChild(main);

      if (!readonly) {
        var remove_ = el('button', 'link-btn', '删除');
        remove_.type = 'button';
        remove_.setAttribute('data-act', 'remove');
        remove_.setAttribute('data-sku', line.sku);
        remove_.setAttribute('aria-label', '删除：' + line.title + ' ' + line.glaze + ' ' + D.sizeLabel(line.size_ml));
        item.appendChild(remove_);
      }

      var foot = el('div', 'cart-line-foot');
      if (readonly) {
        foot.appendChild(el('p', 'cart-line-qty', '数量 × ' + line.qty));
      } else {
        var stepper = el('div', 'stepper');
        var dec = stepButton('dec', line, '−', '减少数量');
        dec.disabled = line.qty <= 1;
        var inc = stepButton('inc', line, '+', '增加数量');
        inc.disabled = line.qty >= line.stock;
        stepper.appendChild(dec);
        stepper.appendChild(el('span', 'qty-value', String(line.qty)));
        stepper.appendChild(inc);
        foot.appendChild(stepper);
      }
      foot.appendChild(el('p', 'cart-line-sub', D.formatCents(line.unit_price_cents * line.qty)));
      item.appendChild(foot);
      list.appendChild(item);
    });
  }

  function promoHint(totals) {
    if (!totals.count) return '';
    if (totals.next) return '再买 ' + D.formatCents(totals.next.gap) + ' 可减 ' + D.formatCents(totals.next.discount);
    return '已享最高档满减';
  }

  function renderTotals(box, totals) {
    function put(role, text) {
      var node = box.querySelector('[data-role="' + role + '"]');
      if (node) node.textContent = text;
    }
    put('subtotal', D.formatCents(totals.subtotal));
    put('discount', totals.discount > 0 ? D.formatCents(-totals.discount) : D.formatCents(0));
    put('shipping', D.formatCents(totals.shipping));
    put('total', D.formatCents(totals.total));
    put('promo-hint', promoHint(totals));
  }

  function each(selector, fn) {
    Array.prototype.forEach.call(document.querySelectorAll(selector), fn);
  }

  function refresh() {
    var lines = load();
    var sums = D.summarizeCart(lines, TIERS, SHIPPING);
    var active = document.activeElement;
    var keep = active && active.getAttribute && active.getAttribute('data-act')
      ? { act: active.getAttribute('data-act'), sku: active.getAttribute('data-sku') }
      : null;

    each('[data-cart-lines]', function (list) { renderLines(list, lines); });
    each('[data-cart-empty]', function (node) { node.hidden = lines.length > 0; });
    each('[data-cart-summary]', function (box) { renderTotals(box, sums); });
    each('[data-cart-count]', function (node) { node.textContent = String(sums.count); });
    each('[data-cart-checkout], [data-cart-clear]', function (node) { node.disabled = lines.length === 0; });

    if (keep) {
      var again = document.querySelector('button[data-act="' + keep.act + '"][data-sku="' + keep.sku + '"]');
      if (again && !again.disabled) again.focus();
    }
    listeners.forEach(function (fn) { fn(lines, sums); });
  }

  function mount() {
    var drawer = document.getElementById('drawer');
    var toggle = document.getElementById('cart-toggle');
    var body = document.getElementById('shop-body');

    if (drawer && toggle && body) {
      var close = document.getElementById('drawer-close');
      var setOpen = function (open) {
        drawer.hidden = !open;
        body.classList.toggle('is-open', open);
        toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
      };
      toggle.addEventListener('click', function () { setOpen(drawer.hidden); });
      if (close) {
        close.addEventListener('click', function () { setOpen(false); toggle.focus(); });
      }
      document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && !drawer.hidden) { setOpen(false); toggle.focus(); }
      });
    }

    document.addEventListener('click', function (event) {
      var button = event.target && event.target.closest ? event.target.closest('button[data-act]') : null;
      if (!button) return;
      var sku = button.getAttribute('data-sku');
      var act = button.getAttribute('data-act');
      var line = find(load(), sku);
      if (!line) return;
      if (act === 'inc') setQty(sku, line.qty + 1);
      else if (act === 'dec') setQty(sku, line.qty - 1);
      else if (act === 'remove') remove(sku);
    });

    each('[data-cart-clear]', function (node) {
      node.addEventListener('click', function () { clear(); });
    });
    each('[data-cart-checkout]', function (node) {
      node.addEventListener('click', function () { root.location.href = 'checkout.html'; });
    });

    root.addEventListener('storage', function (event) {
      if (!event.key || event.key === CART_KEY) refresh();
    });

    refresh();
  }

  root.ShopCart = {
    CART_KEY: CART_KEY,
    SEQ_KEY: SEQ_KEY,
    lines: load,
    add: add,
    setQty: setQty,
    remove: remove,
    clear: clear,
    totals: totals,
    nextOrderNo: nextOrderNo,
    commitOrderNo: commitOrderNo,
    refresh: refresh,
    onChange: function (fn) { listeners.push(fn); },
    mount: mount
  };

  mount();
})(window);
