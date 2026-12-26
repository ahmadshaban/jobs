/* ============================================================================
   zadcore.js — runs INSIDE the hidden WebView, on zadrms.com itself.
   Reads the business-day report and resolves our summary object.

   The page has six preset buttons (اليوم, أمس, هذا الأسبوع, الأسبوع الماضي,
   هذا الشهر, الشهر الماضي) and each one applies BOTH dates in a single
   /livewire/update, so a preset never produces an intermediate range. We click
   presets; we never type dates.

   Contract:  window.WWS_READ(range) -> Promise<report>
                range = 'today' | 'yesterday' | 'month' | 'lastmonth'
     report = { ok:true, range, from, to, date, total, gross, discount, qtyTotal,
                cash, visa, delivery, orders, items[], payments[], orderTypes[],
                deliveryApps[], at }
            | { ok:false, error, date?, from?, to?, empty?, login? }

   Nothing is reported as ok:true unless the items table's own tfoot has the
   normal four-row shape; see tfootShape().
   ========================================================================== */
(function () {
  /* ES5 safety net: old WebViews miss a few modern DOM helpers */
  if (!Element.prototype.closest) {
    Element.prototype.closest = function (sel) {
      var n = this;
      while (n && n.nodeType === 1) {
        if (n.matches && n.matches(sel)) return n;
        if (n.msMatchesSelector && n.msMatchesSelector(sel)) return n;
        n = n.parentElement || n.parentNode;
      }
      return null;
    };
  }
  if (!Array.prototype.indexOf) {
    Array.prototype.indexOf = function (v) {
      for (var i = 0; i < this.length; i++) if (this[i] === v) return i;
      return -1;
    };
  }
  if (!Array.prototype.forEach) {
    Array.prototype.forEach = function (fn) { for (var i = 0; i < this.length; i++) fn(this[i], i, this); };
  }
  if (!Array.prototype.map) {
    Array.prototype.map = function (fn) {
      var o = []; for (var i = 0; i < this.length; i++) o.push(fn(this[i], i, this)); return o;
    };
  }
  if (!String.prototype.trim) {
    String.prototype.trim = function () { return this.replace(/^\s+|\s+$/g, ''); };
  }
  'use strict';
  if (window.__WWS_CORE_VERSION === '2.3.0') return;   /* same version already running */
  window.__WWS_PROGRESS = function (st, p) {
    try {
      var o = window.__WWS_OUT || (window.__WWS_OUT = {});
      o.progress = JSON.stringify({ stage: st, done: (p && p.done), total: (p && p.total) });
    } catch (e) { }
  };

  /* ------------------------- selectors and labels ------------------------- */
  var SEL = {
    itemsHeader: 'الصنف',
    itemsColumns: 7,
    itemCellClass: 'pl-10',
    categoryCellClass: 'pl-6',
    totalsRowId: 'sales-column-totals',
    dateFrom: 'input[wire\\:model\\.live="dateFrom"]',
    dateTo: 'input[wire\\:model\\.live="dateTo"]',
    presetHost: '.col-span-2',
    presetBtn: 'button[wire\\:click^="applyPreset"]',
    paymentsMarker: 'آجل صادر',
    orderTypesHead: 'حسب نوع الطلب',
    deliveryAppsHead: 'حسب تطبيق التوصيل'
  };
  var PRESET_INDEX = { today: 0, yesterday: 1, week: 2, month: 4, lastmonth: 5 };
  var T = {
    noDelivery: 'بدون التوصيل',
    deliveryValue: 'قيمة التوصيل',
    grand: 'الإجمالي الكلي',
    cash: 'cash',
    card: 'card',
    openShifts: 'يشمل ورديات مفتوحة',       /* only a wide / partial render says these */
    netDiff: 'يختلف الصافي'
  };
  var MSG = {
    empty: 'مفيش مبيعات مسجلة في اليوم ده',
    noTable: 'مش لاقي تقرير اليوم في صفحة زاد',
    noPresets: 'مش لاقي أزرار التقارير في صفحة زاد',
    mismatch: 'أرقام الصفحة مش متطابقة، مش هعرضها',
    stale: 'الصفحة ماردّتش على تغيير التاريخ، جرّب تاني',
    customFail: 'مش قادر أتأكد من أرقام الفترة دي، جرّب تاني'
  };
  var TOLERANCE = 1;                                   /* EGP */
  var WAIT = { table: 6000, empty: 6000, settle: 2500, quiet: 220, stable: 300, poll: 50, min: 120, fallback: 800 };
  var TODAY_TTL = 10 * 60 * 1000;                      /* re-capture the business day after 10 min */

  /* -------------------------------- helpers ------------------------------- */
  function progress(stage, p) {
    try {
      if (typeof window.__WWS_PROGRESS === 'function') window.__WWS_PROGRESS(stage, p || {});
    } catch (e) { }
  }
  function plausibleToday(iso) {          /* the page lands on the business day */
    var t = ymd(new Date());
    return iso === t || iso === isoAdd(t, -1);
  }
  function txt(el) { return el ? (el.textContent || '').replace(/\s+/g, ' ').trim() : ''; }
  function norm(s) {
    return (s || '').replace(/[\u0640\u064B-\u0652]/g, '').replace(/\s+/g, ' ').trim();
  }
  function toNum(s) {
    if (s === null || s === undefined) return null;
    var t = String(s)
      .replace(/[\u0660-\u0669]/g, function (c) { return String(c.charCodeAt(0) - 0x0660); })
      .replace(/[\u06F0-\u06F9]/g, function (c) { return String(c.charCodeAt(0) - 0x06F0); })
      .replace(/[^\d.\-]/g, '');
    if (t === '' || t === '-' || t === '.') return null;
    var n = parseFloat(t);
    return isNaN(n) ? null : n;
  }
  function lastNum(row) {
    if (!row || !row.cells) return null;
    for (var i = row.cells.length - 1; i >= 0; i--) {
      var n = toNum(txt(row.cells[i]));
      if (n !== null) return n;
    }
    return null;
  }
  function parenCount(s) {
    var m = (s || '').match(/\((\d+)\)/);
    return m ? parseInt(m[1], 10) : null;
  }
  function looksBold(el) {
    if (!el) return false;
    var tag = el.tagName;
    if (tag === 'B' || tag === 'STRONG' || tag === 'TH') return true;
    try {
      var n = parseInt(window.getComputedStyle(el).fontWeight, 10);
      if (!isNaN(n) && n >= 600) return true;
    } catch (e) { }
    return false;
  }
  function hhmm() {
    var d = new Date(), h = d.getHours(), m = d.getMinutes();
    return (h < 10 ? '0' : '') + h + ':' + (m < 10 ? '0' : '') + m;
  }
  function pad(n) { n = String(n); return n.length < 2 ? '0' + n : n; }
  function ymd(d) { return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
  function isoAdd(iso, days) {
    var p = String(iso).split('-');
    var d = new Date(parseInt(p[0], 10), parseInt(p[1], 10) - 1, parseInt(p[2], 10));
    d.setDate(d.getDate() + days);
    return ymd(d);
  }
  function firstOfMonth(iso) {
    var p = String(iso).split('-');
    return p[0] + '-' + p[1] + '-01';
  }
  function prevMonthFirst(iso) {
    var p = String(iso).split('-'), y = parseInt(p[0], 10), m = parseInt(p[1], 10) - 1;
    if (m === 0) { y--; m = 12; }
    return y + '-' + pad(m) + '-01';
  }
  function prevMonthLast(iso) {
    var p = String(iso).split('-'), y = parseInt(p[0], 10), m = parseInt(p[1], 10) - 1;
    if (m === 0) { y--; m = 12; }
    var last = new Date(y, m, 0).getDate();
    return y + '-' + pad(m) + '-' + pad(last);
  }
  function expectedRange(range, d) {
    if (range === 'yesterday') { var y = isoAdd(d, -1); return { from: y, to: y }; }
    if (range === 'week') {                       /* Saturday .. today */
      var p = String(d).split('-');
      var dd = new Date(parseInt(p[0], 10), parseInt(p[1], 10) - 1, parseInt(p[2], 10));
      var off = (dd.getDay() + 1) % 7;
      return { from: isoAdd(d, -off), to: d };
    }
    if (range === 'month') return { from: firstOfMonth(d), to: d };
    if (range === 'lastmonth') { return { from: prevMonthFirst(d), to: prevMonthLast(d) }; }
    return { from: d, to: d };
  }

  var businessToday = null;
  var businessTodayAt = 0;

  /* ------------------------------ the page -------------------------------- */
  function isLoginDoc(doc) {
    if (!doc) return false;
    try {
      if (doc.querySelector('#password')) return true;
      if (doc.querySelector('form[action*="login" i]')) return true;
    } catch (e) { }
    return false;
  }

  function findItemsTable(doc) {
    var tables = doc.querySelectorAll('table');
    for (var i = 0; i < tables.length; i++) {
      var th = tables[i].querySelectorAll('thead th');
      if (th.length === SEL.itemsColumns && norm(txt(th[0])) === SEL.itemsHeader) return tables[i];
    }
    return null;
  }

  function waitFor(fn, ms) {
    return new Promise(function (res) {
      var t0 = Date.now();
      (function tick() {
        var v = null;
        try { v = fn(); } catch (e) { }
        if (v) return res(v);
        if (Date.now() - t0 > ms) return res(null);
        setTimeout(tick, WAIT.poll);
      })();
    });
  }

  /* --------------------------------- parsing ------------------------------ */
  function parseItems(table) {
    var items = [];
    var rows = table.tBodies && table.tBodies.length ? table.tBodies[0].rows : table.rows;
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i], cells = r.cells;
      if (!cells || cells.length < SEL.itemsColumns) continue;
      var c0 = cells[0];
      var cls = (c0.className || '') + '';
      var trcls = (r.className || '') + '';
      var name = txt(c0);
      if (!name) continue;
      var qty = toNum(txt(cells[1]));
      var net = toNum(txt(cells[6]));
      var isItem;
      if (cls.indexOf(SEL.itemCellClass) >= 0) isItem = true;
      else if (cls.indexOf(SEL.categoryCellClass) >= 0) isItem = false;
      else if (/font-bold|font-semibold/.test(trcls)) isItem = false;
      else isItem = (qty !== null && net !== null && !looksBold(c0));
      if (!isItem || qty === null || net === null) continue;
      items.push({ name: name, qty: qty, net: net });
      progress('items', { done: items.length, total: rows.length });
    }
    return items;
  }

  function labelCellText(row) {
    if (!row || !row.cells) return '';
    for (var i = 0; i < row.cells.length; i++) {
      var cs = parseInt(row.cells[i].getAttribute('colspan') || '1', 10);
      if (cs >= 2) return txt(row.cells[i]);
    }
    return txt(row.cells[0]);
  }

  function parseTotals(doc, table) {
    var out = { ref: null, gross: null, discount: null, qty: null,
                grand: null, grandLabel: '', delivery: null, orders: null };
    var scope = table || doc;

    var refRow = scope.querySelector('#' + SEL.totalsRowId);
    if (refRow && refRow.cells && refRow.cells.length >= 7) {
      out.qty = toNum(txt(refRow.cells[1]));
      out.gross = toNum(txt(refRow.cells[2]));
      out.discount = toNum(txt(refRow.cells[3]));
      out.ref = toNum(txt(refRow.cells[6]));
    }

    var rows = scope.querySelectorAll('tfoot tr');
    if (!rows.length) rows = scope.querySelectorAll('tr');
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      if (!r.cells || !r.cells.length) continue;
      var lbl = norm(labelCellText(r));
      if (!lbl) continue;
      if (lbl.indexOf(T.noDelivery) >= 0) continue;
      if (lbl.indexOf(T.deliveryValue) >= 0 && out.delivery === null) {
        out.delivery = lastNum(r);
        continue;
      }
      if (lbl.indexOf(T.grand) >= 0 && out.grand === null) {
        out.grand = lastNum(r);
        out.grandLabel = lbl;
        out.orders = parenCount(lbl);
      }
    }
    return out;
  }

  function paymentsTable(doc) {
    var tables = doc.querySelectorAll('table');
    for (var i = 0; i < tables.length; i++) {
      if ((tables[i].textContent || '').indexOf(SEL.paymentsMarker) >= 0) return tables[i];
    }
    return null;
  }

  function parsePayments(doc) {
    var res = { cash: 0, card: 0, rows: [] };       /* a missing row means zero */
    var tbl = paymentsTable(doc);
    if (!tbl) return res;
    var rows = tbl.querySelectorAll('tr');
    for (var j = 0; j < rows.length; j++) {
      var r = rows[j];
      if (!r.cells || r.cells.length < 2) continue;
      var label = txt(r.cells[0]);
      var low = label.toLowerCase();
      var amount = lastNum(r);
      if (amount === null) continue;
      if (norm(low).indexOf('الإجمالي') === 0) continue;    /* the total row is not a payment method */
      res.rows.push({ label: label, count: parenCount(label), amount: amount });
      if (low.indexOf(T.cash) === 0) res.cash = amount;
      else if (low.indexOf(T.card) === 0) res.card = amount;
    }
    return res;
  }

  /* Order types and delivery apps are div blocks: a heading, then one div per
     row holding exactly two spans, the first with a count in brackets and the
     second an amount. A missing block returns [] and never fails the read. */
  function spanRows(node) {
    var out = [];
    if (!node) return out;
    var kids = node.children || [];
    for (var i = 0; i < kids.length; i++) {
      var d = kids[i];
      if (d.tagName !== 'DIV') continue;
      var spans = [];
      for (var k = 0; k < d.children.length; k++) {
        if (d.children[k].tagName === 'SPAN') spans.push(d.children[k]);
      }
      if (spans.length !== 2) continue;
      var lab = txt(spans[0]);
      var m = lab.match(/\((\d+)\)\s*$/);          /* count is always last: «Dine In (7)» */
      var amount = toNum(txt(spans[1]));
      if (!m || amount === null) continue;
      out.push({ label: lab.slice(0, m.index).trim(), count: parseInt(m[1], 10), amount: amount });
    }
    return out;
  }

  function blockRows(doc, heading) {
    var want = norm(heading);
    var nodes = doc.querySelectorAll('div,span,p,h1,h2,h3,h4,h5,h6');
    var head = null;
    for (var i = 0; i < nodes.length; i++) {
      if (norm(txt(nodes[i])) !== want) continue;      /* the heading carries the text exactly */
      if (!head || txt(nodes[i]).length < txt(head).length) head = nodes[i];
    }
    if (!head) return [];
    var node = head.parentElement;                     /* the rows are the heading's siblings */
    for (var d = 0; d < 3 && node; d++) {
      var rows = spanRows(node);
      if (rows.length) return rows;
      node = node.parentElement;
    }
    return [];
  }

  function inputValue(doc, sel) {
    try {
      var el = doc.querySelector(sel);
      return el ? (el.value || '') : '';
    } catch (e) { return ''; }
  }

  /* The items table's own tfoot has one normal shape: four rows, the first the
     totals row, and none of the wide/partial-render lines. Nothing is reported
     as ok:true unless this shape holds. */
  function tfootShape(table) {
    var tf = table ? table.querySelector('tfoot') : null;
    if (!tf) return 'no tfoot';
    var rows = tf.querySelectorAll('tr');
    if (rows.length !== 4) return 'tfoot has ' + rows.length + ' rows';
    if ((rows[0].id || '') !== SEL.totalsRowId) return 'first tfoot row is not the totals row';
    var t = norm(tf.textContent);
    if (t.indexOf(norm(T.openShifts)) >= 0) return T.openShifts;
    if (t.indexOf(norm(T.netDiff)) >= 0) return T.netDiff;
    return '';
  }

  /* The report prints its own currency mark (£, ج.م …). Read it off the totals
     row so the app never shows a symbol the page did not. */
  function currencyOf(doc) {
    var cell = null;
    try {
      var ref = doc.querySelector('#' + SEL.totalsRowId);
      if (ref && ref.cells && ref.cells.length >= 7) cell = ref.cells[6];
    } catch (e) { }
    var t = cell ? txt(cell) : '';
    var m = t.match(/[\u00A3\u0024\u20AC\u00A5\u20B9]|\u062C\.?\s?\u0645|\u0631\.?\s?\u0633/);
    return m ? m[0] : '';
  }

  function parseDoc(doc, skipShape) {
    var table = findItemsTable(doc);
    if (!table) {
      if (isLoginDoc(doc)) return { ok: false, login: true };
      return { ok: false, error: MSG.noTable, noTable: true };
    }
    var from = inputValue(doc, SEL.dateFrom);
    var to = inputValue(doc, SEL.dateTo);
    var bad = skipShape ? '' : tfootShape(table);
    if (bad) {
      return { ok: false, guardFail: true, why: bad, error: MSG.stale, date: from, from: from, to: to };
    }
    progress('items', { done: 0, total: 0 });
    var items = parseItems(table);
    progress('payments');
    var tot = parseTotals(doc, table);
    var pay = parsePayments(doc);
    progress('orders');

    if (!items.length || (tot.grand === null && tot.ref === null)) {
      return { ok: false, empty: true, error: MSG.empty, date: from, from: from, to: to };
    }

    var sum = 0;
    for (var i = 0; i < items.length; i++) sum += items[i].net;
    if (tot.ref !== null && Math.abs(sum - tot.ref) > TOLERANCE) {
      return {
        ok: false, error: MSG.mismatch + ' (فرق ' + (sum - tot.ref).toFixed(2) + ')',
        date: from, from: from, to: to
      };
    }

    var orderTypes = blockRows(doc, SEL.orderTypesHead);
    var deliveryApps = blockRows(doc, SEL.deliveryAppsHead);
    progress('summary');
    var total = tot.grand !== null ? tot.grand : ((tot.ref || 0) + (tot.delivery || 0));
    return {
      ok: true,
      from: from,
      to: to,
      date: from,
      total: total,
      gross: tot.gross === null ? (tot.ref || 0) : tot.gross,
      discount: tot.discount === null ? 0 : tot.discount,
      qtyTotal: tot.qty === null ? 0 : tot.qty,
      cash: pay.cash,
      visa: pay.card,
      delivery: tot.delivery === null ? 0 : tot.delivery,
      orders: tot.orders,
      currency: currencyOf(doc),
      items: items,
      payments: pay.rows,
      orderTypes: orderTypes,
      deliveryApps: deliveryApps,
      at: hhmm()
    };
  }

  /* --------------------------- waiting on Livewire ------------------------
     Every date change is one POST to /livewire/update. We wrap the page's fetch
     and wait for that response, then a short quiet window. The DOM alone is not
     a signal: the page also polls /online-order-alerts with its own
     /livewire/update every few seconds. */

  function hookLivewire(win) {
    if (!win || typeof win.fetch !== 'function') return null;
    var orig = win.fetch;
    var st = { seen: 0, pending: 0, lastDone: 0, restore: null };
    var wrapped = function (input, init) {
      var url = '';
      try { url = (typeof input === 'string') ? input : ((input && input.url) || ''); } catch (e) { }
      var p = orig.apply(win, arguments);
      if (String(url).indexOf('/livewire/update') >= 0) {
        st.seen++; st.pending++;
        try {
          p.then(function () { }, function () { }).then(function () {
            st.pending--; st.lastDone = Date.now();
          });
        } catch (e) { st.pending--; st.lastDone = Date.now(); }
      }
      return p;
    };
    st.restore = function () {
      try { if (win.fetch === wrapped) win.fetch = orig; } catch (e) { }
    };
    try { win.fetch = wrapped; } catch (e) { return null; }
    return st;
  }

  function awaitLivewire(doc, tracker, seenBefore, cap) {
    var win = doc.defaultView || window;
    var root = doc.body || doc.documentElement;
    var lastMutation = Date.now(), fired = 0, obs = null;
    try {
      obs = new win.MutationObserver(function () { fired++; lastMutation = Date.now(); });
      obs.observe(root, { childList: true, subtree: true, characterData: true });
    } catch (e) { obs = null; }
    var t0 = Date.now();
    return new Promise(function (res) {
      var done = false;
      function finish(v) {
        if (done) return;
        done = true;
        if (obs) { try { obs.disconnect(); } catch (e) { } }
        res(v);
      }
      (function tick() {
        if (done) return;
        var now = Date.now(), age = now - t0;
        var fetched = tracker ? (tracker.seen > seenBefore) : false;
        if (fetched && tracker.pending === 0 && age >= WAIT.min) {
          var sinceResp = now - (tracker.lastDone || now);
          if (sinceResp >= WAIT.quiet) return finish(true);
          if (sinceResp >= WAIT.min && (now - lastMutation) >= WAIT.min) return finish(true);
        } else if (!fetched && fired > 0 && age >= WAIT.fallback &&
                   (now - lastMutation) >= WAIT.stable) {
          return finish(true);
        }
        if (age >= cap) return finish(fetched);
        setTimeout(tick, WAIT.poll);
      })();
    });
  }

  /* ------------------------ the preset buttons ---------------------------- */
  function presetButtons(doc) {
    var from = null;
    try { from = doc.querySelector(SEL.dateFrom); } catch (e) { }
    if (!from || !from.closest) return null;
    var host = null;
    try { host = from.closest(SEL.presetHost); } catch (e) { }
    if (!host) return null;
    var btns = host.querySelectorAll(SEL.presetBtn);
    return btns && btns.length ? btns : null;
  }

  function rangeFromInputs(doc) {
    return { from: inputValue(doc, SEL.dateFrom), to: inputValue(doc, SEL.dateTo) };
  }

  function clickPreset(doc, idx, tracker) {
    var btns = presetButtons(doc);
    if (!btns || !btns[idx]) return Promise.resolve(false);
    var win = doc.defaultView || window;
    var seenBefore = tracker ? tracker.seen : 0;
    try {
      btns[idx].dispatchEvent(new win.MouseEvent('click', {
        bubbles: true, cancelable: true, view: win
      }));
    } catch (e) { return Promise.resolve(false); }
    return awaitLivewire(doc, tracker, seenBefore, WAIT.settle);
  }

  function presetRead(doc, range, tracker) {
    var idx = PRESET_INDEX[range];
    if (idx === undefined) return Promise.resolve({ ok: false, error: MSG.stale, why: 'no such range' });
    if (!presetButtons(doc)) return Promise.resolve({ ok: false, error: MSG.noPresets, why: 'no preset buttons' });
    var exp = businessToday ? expectedRange(range, businessToday) : null;
    var attempt = 0;

    function once() {
      attempt++;
      return clickPreset(doc, idx, tracker).then(function (fired) {
        var shape = tfootShape(findItemsTable(doc));
        var got = rangeFromInputs(doc);
        var inputsOk = !exp || (got.from === exp.from && got.to === exp.to);
        if (fired && !shape && inputsOk) return { ok: true };
        if (attempt < 2) return once();
        return {
          ok: false, error: MSG.stale,
          why: (fired ? (shape || ('inputs ' + got.from + '..' + got.to)) : 'no request'),
          from: got.from, to: got.to
        };
      });
    }
    return once();
  }

  function finish(rep, range, target) {
    rep.range = range;
    if (rep.ok) {
      rep.from = rep.from || target.from;
      rep.to = rep.to || target.to;
    }
    return rep;
  }

  /* ------------------- the custom range (typed dates) ----------------------
     This is the path that produced the wide-range false positive, so each input
     change waits for its OWN /livewire/update response before the next one is
     dispatched, and the result is only accepted when the order count in
     «الإجمالي الكلي (n)» equals the sum of the counts on the payment rows. */

  function isoOk(s) { return /^\d{4}-\d{2}-\d{2}$/.test(s || ''); }

  function dateInputs(doc) {
    var a = null, b = null;
    try { a = doc.querySelector(SEL.dateFrom); } catch (e) { }
    try { b = doc.querySelector(SEL.dateTo); } catch (e) { }
    if (!a || !b) {
      var all = doc.querySelectorAll('input[type=date]');
      if (all.length >= 2) { a = a || all[0]; b = b || all[1]; }
    }
    return { from: a, to: b };
  }

  function changeOne(doc, el, value, tracker) {
    var win = doc.defaultView || window;
    var seenBefore = tracker ? tracker.seen : 0;
    var proto = win.HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, value);
    el.dispatchEvent(new win.Event('input', { bubbles: true }));
    return awaitLivewire(doc, tracker, seenBefore, WAIT.settle);   /* its own response */
  }

  function readPair(doc) {
    var c = dateInputs(doc);
    return { from: c.from ? String(c.from.value || '') : '',
             to: c.to ? String(c.to.value || '') : '' };
  }

  function pairOk(doc, from, to) {
    var p = readPair(doc);
    return p.from === from && p.to === to;
  }

  /* One pass. Livewire swaps an inverted pair instead of rejecting it: setting
     dateFrom past the current dateTo turns 11-30..12-07 into 11-30..12-07 and
     the second dispatch changes nothing. So when the target starts after the
     current end, dateTo moves first and the range is never inverted. */
  function applyPass(doc, from, to, tracker, both) {
    var p0 = readPair(doc);
    var order = (from > p0.to) ? ['to', 'from'] : ['from', 'to'];
    var steps = order.filter(function (which) {
      if (both) return true;
      return (which === 'from' ? p0.from : p0.to) !== (which === 'from' ? from : to);
    });
    var p = Promise.resolve();
    steps.forEach(function (which) {
      p = p.then(function () {
        var c = dateInputs(doc);            /* a re-render may replace the inputs */
        var el = which === 'from' ? c.from : c.to;
        if (!el) return null;
        var want = which === 'from' ? from : to;
        if (!both && el.value === want) return null;
        return changeOne(doc, el, want, tracker);   /* each waits its own response */
      });
    });
    return p.then(function () { return true; }, function () { return true; });
  }

  /* Re-apply until both inputs hold the target pair, at most three passes. */
  function applyDates(doc, from, to, force, tracker, maxPass) {
    var cap = maxPass || 3;
    var tries = 0;
    function loop() {
      tries++;
      if (!force && pairOk(doc, from, to)) return Promise.resolve(true);
      var both = force || tries > 1;
      return applyPass(doc, from, to, tracker, both).then(function () {
        if (pairOk(doc, from, to)) return true;
        if (tries < cap) return loop();
        return false;
      });
    }
    return loop();
  }

  /* Range-agnostic guard: «الإجمالي الكلي (n)» must equal the sum of the counts
     on the payment rows. A wide or half-applied render does not match. */
  function ordersConsistency(doc, table) {
    var tot = parseTotals(doc, table);
    if (tot.orders === null || tot.orders === undefined) return 'no order count';
    var pay = parsePayments(doc);
    var sum = 0, seen = 0;
    for (var i = 0; i < pay.rows.length; i++) {
      var c = pay.rows[i].count;
      if (c === null || c === undefined) continue;
      sum += c; seen++;
    }
    if (!seen) return 'no payment counts';
    if (sum !== tot.orders) return 'orders ' + tot.orders + ' vs payments ' + sum;
    return '';
  }

  window.__WWS_READ_CUSTOM_RAW = function (fromISO, toISO) {
    var from = String(fromISO || '').slice(0, 10);
    var to = String(toISO || '').slice(0, 10) || from;
    if (!isoOk(from) || !isoOk(to)) {
      return Promise.resolve({ ok: false, range: 'custom', error: 'تاريخ غير صحيح', from: from, to: to });
    }
    if (to < from) { var x = from; from = to; to = x; }
    var doc = document;
    progress('page');
    return waitFor(function () {
      if (isLoginDoc(doc)) return doc;
      return findItemsTable(doc) ? doc : null;
    }, WAIT.table).then(function (ready) {
      if (!ready) {
        if (isLoginDoc(doc)) { progress('login'); return { ok: false, login: true, range: 'custom' }; }
        return { ok: false, error: MSG.noTable, noTable: true, range: 'custom' };
      }
      if (isLoginDoc(doc)) { progress('login'); return { ok: false, login: true, range: 'custom' }; }

      progress('range');
      var tracker = hookLivewire(window);

      function readOnce(force, maxPass) {
        return applyDates(doc, from, to, force, tracker, maxPass).then(function () {
          var got = readPair(doc);
          if (got.from !== from || got.to !== to) {      /* swapped or half applied */
            return { ok: false, guardFail: true, why: 'inputs ' + got.from + '..' + got.to,
              error: MSG.customFail, date: from, from: from, to: to };
          }
          return waitFor(function () {       /* wait for the new totals, not just the table */
            var t = findItemsTable(doc);
            if (!t) return null;
            var tt = parseTotals(doc, t);
            if (tt.orders === null || tt.orders === undefined) return null;
            if (tt.orders === 0 && t.querySelectorAll('tbody tr').length > 0) return null;  /* totals not re-rendered yet */
            return doc;
          }, WAIT.empty)                       /* bounded: the date pair already matched */
            .then(function (ok2) {
              if (!ok2) return { ok: false, empty: true, noTable: true, error: MSG.empty,
                date: from, from: from, to: to };   /* pair applied, page shows no report */
              var table = findItemsTable(doc);
              var totE = parseTotals(doc, table);
              if (totE.orders === null || totE.orders === 0) {   /* maybe an empty range */
                if (!parseItems(table).length) {
                  return { ok: false, empty: true, error: MSG.empty,
                    date: from, from: from, to: to };
                }
              }
              var bad = ordersConsistency(doc, table);
              if (bad) {
                return { ok: false, guardFail: true, why: bad, error: MSG.customFail,
                  date: from, from: from, to: to };
              }
              return parseDoc(doc, true);              /* shape rule replaced by the guard above */
            });
        });
      }

      return readOnce(false).then(function (rep) {
        if (!rep || rep.guardFail !== true) return rep;
        return readOnce(true, 1).then(function (again) {  /* one forced pass, then give up */
          if (again && again.guardFail === true) {
            return { ok: false, error: MSG.customFail, why: again.why || '',
              date: from, from: from, to: to };
          }
          return again;
        });
      }).then(function (rep) {
        if (tracker) tracker.restore();
        return finish(rep, 'custom', { from: from, to: to });
      }, function (e) {
        if (tracker) tracker.restore();
        return { ok: false, range: 'custom',
          error: 'تعذر قراءة تقرير زاد: ' + (e && e.message ? e.message : e) };
      });
    }).catch(function (e) {
      return { ok: false, range: 'custom',
        error: 'تعذر قراءة تقرير زاد: ' + (e && e.message ? e.message : e) };
    });
  };


  /* ------------------------- orders page (/orders) ------------------------
     Real Zad structure (verified 2026-12-26): heading «الطلبات (13)», cards
     are <a href="javascript:;"> with NO per-order URL; clicking a card opens
     a Livewire drawer in-page whose items table columns are
     اسم الصنف|الكمية|السعر|المبلغ. Card text e.g.:
     #1493 · 10 د · تناول في المطعم · مدفوع · نقطة البيع · بواسطة Cashier ·
     26/12 01:07 AM · £60.00 · 1 صنف
     Strategy: load /orders in a hidden same-origin iframe (real Livewire),
     parse cards, click each card, parse the drawer, close it. Fallback:
     fetch /orders HTML and parse cards from it (items then unavailable
     unless a real /orders/<id> link exists). Best-effort: failure here
     never fails the business-day report. */
  function absUrl(href) {
    try { return new URL(href, location.origin).href; }
    catch (e) { return href || ''; }
  }
  function fetchDoc(url) {
    return fetch(url, { credentials: 'same-origin', headers: { 'Accept': 'text/html' } })
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.text();
      })
      .then(function (html) {
        return new DOMParser().parseFromString(html, 'text/html');
      });
  }

  function spacedText(el) {
    if (!el) return '';
    var parts = [];
    (function walk(n) {
      if (n.nodeType === 3) { var v = n.nodeValue.replace(/[٠-٩]/g,function(c){return '٠١٢٣٤٥٦٧٨٩'.indexOf(c);}).replace(/\s+/g, ' ').trim(); if (v) parts.push(v); return; }
      for (var i = 0; i < n.childNodes.length; i++) walk(n.childNodes[i]);
    })(el);
    return parts.join(' ');
  }
  function wireAttr(el, names) {
    var nodes = [el];
    if (el && el.querySelectorAll) {
      var inner = el.querySelectorAll('*');
      for (var i = 0; i < inner.length && i < 60; i++) nodes.push(inner[i]);
    }
    for (var j = 0; j < nodes.length; j++) {
      for (var k = 0; k < names.length; k++) {
        var v = nodes[j].getAttribute && nodes[j].getAttribute(names[k]);
        if (v) return v;
      }
    }
    return '';
  }
  function orderFromCard(card) {
    var t = spacedText(card);
    var numM = t.match(/#\s*(\d+)/);
    if (!numM) return null;
    var itemsM = t.match(/(\d+)\s*(?:صنف|أصناف|اصناف|items?)/i);
    var dateM = t.match(/(\d{1,2}\/\d{1,2}(?:\/\d{2,4})?\s+\d{1,2}:\d{2}\s*[AP]M)/i);
    var timeM = dateM || t.match(/\b(\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?)\b/i);
    var elapsedM = t.match(/(\d+)\s*د(?![\u0600-\u06FF])/) ||
                   t.match(/((?:منذ|قبل)\s*[^\d]*\d+\s*\S+|\d+\s*(?:دقيقة|دقائق|ساعة|ساعات|min|mins|hour|hours)\s*(?:ago)?)/i);
    var elapsed = '';
    if (elapsedM) elapsed = /^\d+$/.test(elapsedM[1]) ? (elapsedM[1] + ' د') : elapsedM[1].trim();
    var type = '';
    if (/تناول في المطعم|داخل المطعم|dine[\s-]?in|صالة/i.test(t)) type = 'dine in';
    else if (/توصيل|delivery/i.test(t)) type = 'delivery';
    else if (/سفري|تيك|takeaway|take[\s-]?away/i.test(t)) type = 'takeaway';
    var source = /نقطة البيع/.test(t) ? 'نقطة البيع' : '';
    var cashierM = t.match(/بواسطة\s+([^\s·]+)/);
    var total = null;
    var curM = t.match(/([\d,]+(?:\.\d+)?)\s*(?:ج\.?م|جنيه|EGP|£)/i) ||
               t.match(/(?:ج\.?م|جنيه|EGP|£)\s*([\d,]+(?:\.\d+)?)/i);
    if (curM) total = toNum(curM[1]);
    if (total === null) {
      var nums = t.match(/\d[\d,]*(?:\.\d+)?/g) || [];
      for (var i = nums.length - 1; i >= 0; i--) {
        var n = toNum(nums[i]);
        if (n === null) continue;
        if (String(n) === numM[1]) continue;
        if (itemsM && String(n) === itemsM[1]) continue;
        if (timeM && timeM[1].indexOf(nums[i]) >= 0) continue;
        if (elapsedM && String(n) === String(elapsedM[1])) continue;
        total = n; break;
      }
    }
    var href = '';
    var a = (card.tagName === 'A') ? card : (card.querySelector ? card.querySelector('a[href]') : null);
    var rawHref = a ? (a.getAttribute('href') || '') : '';
    if (/\/orders\/\d+/.test(rawHref)) href = absUrl(rawHref);   /* javascript:; => no URL */
    return {
      number: numM[1],
      href: href,
      wireClick: wireAttr(card, ['wire:click', 'wire:click.prevent', 'x-on:click', '@click']),
      itemsCount: itemsM ? parseInt(itemsM[1], 10) : null,
      type: type,
      total: total,
      time: timeM ? timeM[1] : '',
      elapsed: elapsed,
      source: source,
      cashier: cashierM ? cashierM[1] : '',
      paid: /paid|مدفوع/i.test(t) && !/unpaid|غير مدفوع/i.test(t),
      items: [],
      note: ''
    };
  }
  function isOrderCardText(t) {
    return t.length >= 8 && t.length <= 900 && /#\s*\d+/.test(t) &&
           /(?:صنف|أصناف|اصناف|items?|£|جنيه|مدفوع|تناول|توصيل|dine|delivery)/i.test(t);
  }
  function parseOrdersDoc(doc) {
    var headM = spacedText(doc.body || doc).match(/الطلبات\s*\((\d+)\)|Orders\s*\((\d+)\)/i);
    var count = headM ? parseInt(headM[1] || headM[2], 10) : null;
    var cands = [];
    var els = doc.querySelectorAll('a, [wire\\:click], li, div, tr');
    for (var i = 0; i < els.length; i++) {
      var t = spacedText(els[i]);
      if (!isOrderCardText(t)) continue;
      cands.push({ el: els[i], len: t.length });
    }
    /* innermost first: shortest text that still holds the whole card;
       require a money/total or type marker so header fragments lose */
    cands.sort(function (a, b) { return a.len - b.len; });
    var byNum = {}, order = [];
    cands.forEach(function (c) {
      var o = orderFromCard(c.el);
      if (!o) return;
      var rich = (o.total !== null) || o.type || o.time;
      if (!rich) return;
      if (!byNum[o.number]) { byNum[o.number] = o; order.push(o); }
    });
    order.sort(function (a, b) { return parseInt(b.number, 10) - parseInt(a.number, 10); });
    return { count: count !== null ? count : order.length, orders: order };
  }
  function detailTable(doc) {
    var tables = doc.querySelectorAll('table');
    for (var i = 0; i < tables.length; i++) {
      var h = spacedText(tables[i].querySelector('thead') || tables[i]);
      if (h.indexOf('اسم الصنف') >= 0) return tables[i];
    }
    return null;
  }
  function parseOrderDetailDoc(doc) {
    var items = [], seen = {};
    function add(name, qty, price, amount) {
      name = norm(name || '');
      if (!name || name.length < 2) return;
      if (/^(اسم الصنف|الصنف|الإجمالي|المجموع|total|subtotal|الضريبة|tax|التوصيل|delivery|الخصم|discount)/i.test(name)) return;
      var k = name + '|' + qty + '|' + amount;
      if (seen[k]) return;
      seen[k] = 1;
      items.push({ name: name, qty: qty || 1, price: price, amount: amount });
    }
    var tbl = detailTable(doc);
    var tables = tbl ? [tbl] : doc.querySelectorAll('table');
    for (var ti = 0; ti < tables.length; ti++) {
      var table = tables[ti];
      /* map columns from header: اسم الصنف|الكمية|السعر|المبلغ */
      var col = { name: 0, qty: 1, price: 2, amount: 3 }, mapped = false;
      var ths = table.querySelectorAll('thead th, thead td');
      for (var h = 0; h < ths.length; h++) {
        var ht = norm(txt(ths[h]));
        if (ht.indexOf('اسم الصنف') >= 0 || ht === 'الصنف') { col.name = h; mapped = true; }
        else if (ht.indexOf('الكمية') >= 0) col.qty = h;
        else if (ht.indexOf('السعر') >= 0) col.price = h;
        else if (ht.indexOf('المبلغ') >= 0) col.amount = h;
      }
      var rows = table.querySelectorAll('tbody tr');
      if (!rows.length) rows = table.querySelectorAll('tr');
      for (var i = 0; i < rows.length; i++) {
        var cells = rows[i].cells;
        if (!cells || cells.length < 2) continue;
        if (mapped && cells.length > col.amount) {
          var nm = txt(cells[col.name]);
          if (nm && norm(nm).indexOf('اسم الصنف') < 0) {
            add(nm, toNum(txt(cells[col.qty])), toNum(txt(cells[col.price])),
                toNum(txt(cells[col.amount])));
            continue;
          }
        }
        var name = '', qty = null, amount = null;
        for (var c = 0; c < cells.length; c++) {
          var ct = txt(cells[c]);
          var qm = ct.match(/^[×xX]\s*(\d+(?:\.\d+)?)$/) || ct.match(/^(\d+(?:\.\d+)?)\s*[×xX]$/);
          if (qm && qty === null) { qty = toNum(qm[1]); continue; }
          var n = toNum(ct);
          var isNumOnly = /^[\d,.\s]+(?:ج\.?م|جنيه|EGP|£)?$/i.test(ct) ||
                          /^(?:ج\.?م|جنيه|EGP|£)\s*[\d,.\s]+$/i.test(ct);
          if (isNumOnly && n !== null) {
            if (qty === null && n <= 999 && cells.length > 2 && c < cells.length - 1) qty = n;
            else amount = n;
            continue;
          }
          if (!name && ct && !/^(الصنف|item|الكمية|qty|السعر|price|المبلغ|amount)$/i.test(ct)) name = ct;
        }
        if (name && (qty !== null || amount !== null)) add(name, qty, null, amount);
      }
      if (items.length) break;
    }
    if (!items.length) {
      var lis = doc.querySelectorAll('li,div');
      for (var j = 0; j < lis.length; j++) {
        var lt = spacedText(lis[j]);
        if (lt.length < 4 || lt.length > 160) continue;
        var m = lt.match(/^(.+?)\s*[×xX]\s*(\d+(?:\.\d+)?)(?:\s*[-—:]\s*([\d,]+(?:\.\d+)?))?$/);
        if (m) add(m[1], toNum(m[2]), null, m[3] ? toNum(m[3]) : null);
      }
    }
    return items;
  }
  window.WWS_PARSE_ORDERS = parseOrdersDoc;
  window.WWS_PARSE_ORDER_DETAIL = parseOrderDetailDoc;
  window.WWS_ORDER_DETAIL = function (href) {
    if (!href) return Promise.resolve({ ok: false, error: 'مفيش رابط للأوردر', items: [] });
    return fetchDoc(absUrl(href)).then(function (doc) {
      if (isLoginDoc(doc)) return { ok: false, login: true, items: [] };
      return { ok: true, items: parseOrderDetailDoc(doc) };
    }).catch(function (e) {
      return { ok: false, error: String(e && e.message ? e.message : e), items: [] };
    });
  };

  /* ---- hidden iframe: real Livewire page, click cards, read drawer ---- */
  function findCardEl(doc, number) {
    var els = doc.querySelectorAll('a, [wire\\:click], li, div');
    var best = null, bestLen = 1e9;
    for (var i = 0; i < els.length; i++) {
      var t = spacedText(els[i]);
      if (!isOrderCardText(t)) continue;
      var m = t.match(/#\s*(\d+)/);
      if (!m || m[1] !== String(number)) continue;
      if (t.length < bestLen) { best = els[i]; bestLen = t.length; }
    }
    return best;
  }
  function closeDrawer(win, doc) {
    try {
      doc.dispatchEvent(new win.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    } catch (e) { }
    var btns = doc.querySelectorAll('button, a');
    for (var i = 0; i < btns.length; i++) {
      var b = btns[i];
      var label = (b.getAttribute('aria-label') || '') + ' ' + txt(b);
      var wc = b.getAttribute('wire:click') || '';
      if (/close|إغلاق|اغلاق/i.test(label) || /close/i.test(wc) || txt(b) === '×') {
        try { b.click(); } catch (e) { }
        return;
      }
    }
  }
  function readOrdersViaIframe(withItems, budgetMs) {
    var deadline = Date.now() + (budgetMs || (withItems ? 18000 : 12000));
    return new Promise(function (resolve) {
      var frame = document.createElement('iframe');
      frame.style.cssText = 'position:fixed;width:2px;height:2px;opacity:0;pointer-events:none;left:-10px;top:-10px';
      frame.src = '/orders';
      var settled = false;
      function cleanup(v) {
        if (settled) return;
        settled = true;
        try { frame.remove(); } catch (e) { }
        resolve(v);
      }
      setTimeout(function () { cleanup(null); }, Math.max(1000, deadline - Date.now()));
      frame.onload = function () {
        var win, doc;
        try { win = frame.contentWindow; doc = frame.contentDocument; }
        catch (e) { return cleanup(null); }
        waitFor(function () {
          if (isLoginDoc(doc)) return 'login';
          var p = parseOrdersDoc(doc);
          return p.orders.length ? p : null;
        }, Math.min(10000, Math.max(1000, deadline - Date.now()))).then(function (parsed) {
          if (!parsed || parsed === 'login') return cleanup(null);
          if (!withItems) return cleanup(parsed);
          var list = parsed.orders.slice(0, 40);
          var idx = 0;
          (function next() {
            if (idx >= list.length || Date.now() > deadline - 800) return cleanup(parsed);
            var o = list[idx++];
            var card = findCardEl(doc, o.number);
            if (!card) { o.note = 'كارت الأوردر مش ظاهر في صفحة الطلبات'; return next(); }
            try { card.click(); } catch (e) {
              try {
                card.dispatchEvent(new win.MouseEvent('click', { bubbles: true, cancelable: true, view: win }));
              } catch (e2) { }
            }
            waitFor(function () {
              var tbl = detailTable(doc);
              if (!tbl) return null;
              var items = parseOrderDetailDoc(doc);
              return items.length ? items : null;
            }, Math.min(2800, Math.max(600, deadline - Date.now()))).then(function (items) {
              if (items && items.length) o.items = items;
              else o.note = 'أصناف الأوردر ما ظهرتش في درج زاد';
              closeDrawer(win, doc);
              setTimeout(next, 250);
            });
          })();
        });
      };
      (document.body || document.documentElement).appendChild(frame);
    });
  }
  window.WWS_READ_ORDERS = function (withItems) {
    progress('orders');
    var t0 = Date.now(), dbg = [];
    function done(count, orders, via) {
      var withIt = orders.filter(function (o) { return o.items && o.items.length; }).length;
      dbg.push(via + ' cards=' + orders.length + ' items=' + withIt +
               ' ms=' + (Date.now() - t0) + ' core=' + (window.__WWS_CORE_VERSION || '?'));
      return { ok: true, count: count, orders: orders, via: via, debug: dbg.join(' | ') };
    }
    /* 1) FAST PATH: fetch /orders HTML and parse cards. The list must reach
       the UI even if item drawers are slow/blocked in the WebView. */
    return fetchDoc('/orders').then(function (doc) {
      if (isLoginDoc(doc)) return { ok: false, login: true, count: 0, orders: [], debug: 'fetch=login' };
      var p = parseOrdersDoc(doc);
      dbg.push('fetch count=' + p.count + ' cards=' + p.orders.length);
      if (p.orders.length) {
        if (!withItems) return done(p.count, p.orders, 'fetch');
        /* 2) items via iframe, hard time-box; merge whatever arrived */
        return readOrdersViaIframe(true, 16000).then(function (ip) {
          if (ip && ip.orders.length) {
            var byNum = {};
            ip.orders.forEach(function (o) { byNum[o.number] = o; });
            p.orders.forEach(function (o) {
              var m = byNum[o.number];
              if (m && m.items.length) { o.items = m.items; o.note = ''; }
              else if (!o.items.length) o.note = (m && m.note) || 'أصناف الأوردر ما اتقرتش من درج زاد';
            });
            return done(p.count, p.orders, 'fetch+iframe');
          }
          dbg.push('iframe=empty');
          p.orders.forEach(function (o) {
            if (!o.items.length) o.note = 'الأصناف ما اتقرتش، لكن الأوردر نفسه ظاهر فوق';
          });
          return done(p.count, p.orders, 'fetch');
        });
      }
      /* 3) fetch HTML had no cards (Livewire-rendered): iframe for the list */
      return readOrdersViaIframe(withItems, withItems ? 20000 : 12000).then(function (ip) {
        if (ip && ip.orders.length) return done(ip.count, ip.orders, 'iframe');
        dbg.push('iframe=empty');
        return { ok: true, count: p.count, orders: [], via: 'none', debug: dbg.join(' | ') };
      });
    }).catch(function (e) {
      dbg.push('fetchErr=' + (e && e.message ? e.message : e));
      return readOrdersViaIframe(withItems, 16000).then(function (ip) {
        if (ip && ip.orders.length) return done(ip.count, ip.orders, 'iframe');
        return { ok: false, error: String(e && e.message ? e.message : e),
                 count: 0, orders: [], debug: dbg.join(' | ') };
      });
    });
  };
  function attachOrders(rep) {
    if (!rep || !rep.ok) return Promise.resolve(rep);
    /* never let orders block the report past ~24s */
    var raced = Promise.race([
      window.WWS_READ_ORDERS(true),
      new Promise(function (res) {
        setTimeout(function () { res({ ok: false, error: 'orders-timeout', orders: [], debug: 'timeout24s' }); }, 24000);
      })
    ]);
    return raced.then(function (o) {
      if (o && o.ok) {
        rep.orderList = o.orders;
        rep.ordersPageCount = o.count;
        rep.ordersVia = o.via || '';
        rep.ordersDebug = o.debug || '';
      } else if (o) {
        rep.orderList = [];
        rep.ordersError = o.error || (o.login ? 'login' : 'unknown');
        rep.ordersDebug = o.debug || rep.ordersError;
      }
      return rep;
    }, function () { return rep; });
  }

  /* ------------------------------- public --------------------------------- */
  window.__WWS_READ_RAW = function (range) {
    range = range || 'today';
    if (PRESET_INDEX[range] === undefined) range = 'today';
    var doc = document;
    progress('page');
    return waitFor(function () {
      if (isLoginDoc(doc)) return doc;
      return findItemsTable(doc) ? doc : null;
    }, WAIT.table).then(function (ready) {
      if (!ready) {
        if (isLoginDoc(doc)) { progress('login'); return { ok: false, login: true, range: range }; }
        return { ok: false, error: MSG.noTable, noTable: true, range: range };
      }
      if (isLoginDoc(doc)) { progress('login'); return { ok: false, login: true, range: range }; }

      var tracker = hookLivewire(window);
      var captured = false;
      var stale = !businessToday || (Date.now() - businessTodayAt) > TODAY_TTL;
      if (stale) {                        /* the page lands on the business day: no click needed */
        var here = rangeFromInputs(doc);
        if (here.from && here.from === here.to && plausibleToday(here.from)) {
          businessToday = here.from;
          businessTodayAt = Date.now();
          captured = true;
          stale = false;
        }
      }

      progress('range');
      var first;
      if (!stale) {
        first = Promise.resolve({ ok: true });
      } else {
        /* today comes from the page: click اليوم and read the inputs afterwards */
        first = presetRead(doc, 'today', tracker).then(function (r) {
          var got = rangeFromInputs(doc);
          if (r.ok && got.from) { businessToday = got.from; businessTodayAt = Date.now(); captured = true; }
          return r;
        });
      }
      return first.then(function (r) {
        if (!r.ok) return r;
        if (range === 'today' && captured) return { ok: true };
        return presetRead(doc, range, tracker);
      }).then(function (r) {
        if (tracker) tracker.restore();
        if (!r.ok) {
          var tgt = businessToday ? expectedRange(range, businessToday) : { from: '', to: '' };
          return { ok: false, range: range, error: r.error || MSG.stale, why: r.why || '',
            date: tgt.from, from: tgt.from, to: tgt.to };
        }
        var rep = parseDoc(doc);
        var target = businessToday ? expectedRange(range, businessToday) : { from: '', to: '' };
        if (target.from && (rep.from !== target.from || rep.to !== target.to)) {
          return { ok: false, range: range, error: MSG.stale,
            why: 'inputs ' + rep.from + '..' + rep.to + ' want ' + target.from + '..' + target.to,
            date: target.from, from: target.from, to: target.to };
        }
        return finish(rep, range, target);
      }, function (e) {
        if (tracker) tracker.restore();
        return { ok: false, range: range,
          error: 'تعذر قراءة تقرير زاد: ' + (e && e.message ? e.message : e) };
      });
    }).catch(function (e) {
      return { ok: false, range: range,
        error: 'تعذر قراءة تقرير زاد: ' + (e && e.message ? e.message : e) };
    });
  };



  /* ---------------- remote self-update (no APK reinstall) ----------------
     On first read, try to fetch a newer zadcore.js from Ahmed's GitHub Pages
     (CORS-open). If it loads, it replaces WWS_READ* and this read delegates
     to it. Any failure/timeout silently keeps the bundled version. */
  var REMOTE_BASE = 'https://raw.githubusercontent.com/ahmadshaban/jobs/main/wawshy/';
  var remoteTried = null;
  function tryRemoteCore() {
    if (window.__WWS_REMOTE_LOADED) return Promise.resolve(false);
    if (remoteTried) return remoteTried;
    remoteTried = new Promise(function (res) {
      var done = false;
      function fin(v) { if (!done) { done = true; res(v); } }
      setTimeout(function () { fin(false); }, 3000);
      try {
        fetch(REMOTE_BASE + 'zadcore.js?t=' + Date.now(), { cache: 'no-store' })
          .then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); })
          .then(function (code) {
            if (!code || code.indexOf('__WWS_CORE_VERSION') < 0) return fin(false);
            var before = window.__WWS_CORE_VERSION;
            window.__WWS_REMOTE_LOADED = 1;
            (0, eval)(code);
            fin(window.__WWS_CORE_VERSION !== before);
          }).catch(function () { fin(false); });
      } catch (e) { fin(false); }
    });
    return remoteTried;
  }
  window.WWS_REMOTE_BASE = REMOTE_BASE;

  var localRead = function (range) {
    return window.__WWS_READ_RAW(range).then(attachOrders);
  };
  var localReadCustom = function (fromISO, toISO) {
    return window.__WWS_READ_CUSTOM_RAW(fromISO, toISO).then(attachOrders);
  };
  window.WWS_READ = function (range) {
    var self = window.WWS_READ;
    return tryRemoteCore().then(function (updated) {
      if (updated && window.WWS_READ !== self) return window.WWS_READ(range);
      return localRead(range);
    });
  };
  window.WWS_READ_CUSTOM = function (fromISO, toISO) {
    var self = window.WWS_READ_CUSTOM;
    return tryRemoteCore().then(function (updated) {
      if (updated && window.WWS_READ_CUSTOM !== self) return window.WWS_READ_CUSTOM(fromISO, toISO);
      return localReadCustom(fromISO, toISO);
    });
  };

  /* used by the login flow to know where we are */
  window.WWS_STATE = function () {
    return { login: isLoginDoc(document), table: !!findItemsTable(document),
             today: businessToday, url: location.href };
  };
  window.__WWS_CORE_VERSION = '2.4.0';
  window.__WWS_CORE_LOADED = 1;
})();
