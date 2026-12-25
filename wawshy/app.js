/* app.js — the visible app: our own screens, our own numbers.
   The page never talks to Zad and there is no JavaScript bridge: every command
   is pushed into window.__CMD, the native side polls that queue with
   evaluateJavascript, and it answers by calling WWS_ON_* here. */
(function () {
  'use strict';

  /* commands the native side picks up by polling; no addJavascriptInterface */
  function cmd(name, a, b) {
    var q = window.__CMD || (window.__CMD = []);
    q.push({ c: name, a: a === undefined ? null : a, b: b === undefined ? null : b });
    return true;
  }
  var A = {
    request: function (r) { return cmd('request', r); },
    requestCustom: function (f, t) { return cmd('requestCustom', f, t); },
    login: function (e, p) { return cmd('login', e, p); },
    logout: function () { return cmd('logout'); },
    reveal: function () { return cmd('reveal'); },
    hide: function () { return cmd('hide'); },
    diag: function () { return cmd('diag'); },
    testRead: function () { return cmd('testRead'); },
    snap: function () { return cmd('snap'); },
    diagInfo: function () { return cmd('diagInfo'); }
  };
  var MONTHS = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو',
                'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر'];
  var S = { range: 'today', tab: 'summary', data: null, busy: false, from: null, to: null,
            progBuilt: false, t0: 0, tick: null };
  var STEPS = [
    { k: 'login', t: 'الدخول' },
    { k: 'page', t: 'تحميل صفحة التقرير' },
    { k: 'range', t: 'ضبط الفترة' },
    { k: 'items', t: 'الأصناف' },
    { k: 'payments', t: 'المدفوعات' },
    { k: 'orders', t: 'الطلبات' },
    { k: 'summary', t: 'تجهيز الملخص' }
  ];
  var CUR = 'جنيه';                      /* the branch reads Egyptian pounds; a full word, so no bidi flip */
  var PAY_LABEL = { 'card': 'فيزا', 'cash': 'كاش' };
  var TYPE_LABEL = { 'dine in': 'تناول في المطعم', 'delivery': 'توصيل', 'takeaway': 'سفري' };

  function $(id) { return document.getElementById(id); }
  function fmt(n) {
    if (n === null || n === undefined || isNaN(n)) return '—';
    try { return Number(n).toLocaleString('en-US', { maximumFractionDigits: 2 }); }
    catch (e) { return String(n); }
  }
  function money(n) { return fmt(n) + ' ' + CUR; }
  function payLabel(s) {
    var k = String(s || '').trim().toLowerCase();
    return PAY_LABEL[k] || s;
  }
  function typeLabel(s) {
    var k = String(s || '').trim().toLowerCase();
    return TYPE_LABEL[k] || s;
  }
  /* every amount carries its currency inline, small and dimmed */
  function amt(node, n) {
    if (!node) return node;
    node.innerHTML = '';
    node.setAttribute('dir', 'rtl');
    var v = el('span', 'num', fmt(n));
    v.setAttribute('dir', 'ltr');
    node.appendChild(v);
    node.appendChild(el('span', 'cur', CUR));
    return node;
  }
  function parts(iso) {
    var m = String(iso || '').match(/^(\d{4})-(\d{2})-(\d{2})$/);
    if (!m) return null;
    return { y: parseInt(m[1], 10), mo: parseInt(m[2], 10) - 1, d: parseInt(m[3], 10) };
  }
  function dm(iso) {
    var p = parts(iso);
    return p ? (p.d + ' ' + MONTHS[p.mo]) : String(iso || '');
  }
  function dayLine(from, to) {
    if (!from) return '—';
    if (to && to !== from) return 'من ' + dm(from) + ' لـ ' + dm(to);
    var p = parts(from);
    if (!p) return '—';
    var s = 'يوم ' + p.d + ' ' + MONTHS[p.mo] + ' ' + p.y;
    if (new Date().getHours() < 4) {
      var nx = new Date(p.y, p.mo, p.d + 1);
      s += ' (ليلة ' + nx.getDate() +
        (nx.getMonth() !== p.mo ? ' ' + MONTHS[nx.getMonth()] : '') + ')';
    }
    return s;
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = text;
    return e;
  }

  /* ------------------------------- overlays -------------------------------- */
  function showLoading(msg) {
    S.progBuilt = false;
    var c = $('state-card');
    c.innerHTML = '';
    c.appendChild(el('div', 'sp'));
    var m = el('div', 'msg', msg || 'بيقرأ من زاد…');
    c.appendChild(m);
    $('state').classList.remove('hidden');
    S.t0 = Date.now();
    S.hint = '';
    if (S.tick) clearTimeout(S.tick);
    (function tick() {
      if ($('state').classList.contains('hidden') || S.progBuilt) return;
      var dt = Date.now() - S.t0, secs = Math.floor(dt / 1000);
      var base = S.hint || (dt > 6000 ? 'النت بطيء شوية… لسه بيجيب الأرقام'
        : (dt > 2500 ? 'بيجيب الأرقام من زاد…' : 'بيقرأ من زاد…'));
      m.textContent = base + ' (' + secs + ' ث)';
      S.tick = setTimeout(tick, 900);
    })();
  }

  /* the read reports where it got to; this draws it */
  function showProgress(stage, done, total) {
    var idx = -1, i;
    for (i = 0; i < STEPS.length; i++) if (STEPS[i].k === stage) idx = i;
    if (idx < 0) return;
    var c = $('state-card');
    if (!S.progBuilt) {
      if (S.tick) { clearTimeout(S.tick); S.tick = null; }
      c.innerHTML = '';
      c.appendChild(el('div', 'prog-head', 'بجيب أرقام اليوم من زاد'));
      var list = el('div', 'prog-list');
      list.id = 'prog-list';
      for (var j = 0; j < STEPS.length; j++) {
        var row = el('div', 'prog-row');
        row.setAttribute('data-k', STEPS[j].k);
        row.appendChild(el('span', 'prog-mark', ''));
        row.appendChild(el('span', 'prog-t', STEPS[j].t));
        row.appendChild(el('span', 'prog-count', ''));
        list.appendChild(row);
      }
      var hint = el('div', 'prog-hint', '');
      hint.id = 'prog-hint';
      c.appendChild(list);
      c.appendChild(hint);
      S.progBuilt = true;
      $('state').classList.remove('hidden');
    }
    var rows = document.querySelectorAll('#prog-list .prog-row');
    for (var k = 0; k < rows.length; k++) {
      var rk = rows[k].getAttribute('data-k'), ri = -1;
      for (var m = 0; m < STEPS.length; m++) if (STEPS[m].k === rk) ri = m;
      rows[k].className = 'prog-row' + (ri < idx ? ' done' : (ri === idx ? ' now' : ''));
      rows[k].querySelector('.prog-mark').textContent =
        ri < idx ? '✓' : (ri === idx ? '•' : '');
    }
    var cur = document.querySelector('#prog-list .prog-row.now .prog-count');
    if (cur) cur.textContent = (total && total > 0) ? ('سحبت ' + done + ' من ' + total) : '';
  }

  window.WWS_ON_PROGRESS = function (payload) {
    var d = payload;
    if (typeof payload === 'string') {
      try { d = JSON.parse(payload); } catch (e) { return; }
    }
    if (!d || !d.stage) return;
    showProgress(d.stage, d.done, d.total);
  };

  window.WWS_ON_HINT = function (payload) {
    var d = payload;
    if (typeof payload === 'string') {
      try { d = JSON.parse(payload); } catch (e) { return; }
    }
    if (!d || !d.text) return;
    S.hint = d.text;
    var ph = document.querySelector('#prog-hint');
    if (ph) ph.textContent = d.text;
    var m = document.querySelector('#state-card .msg');
    if (m && !S.progBuilt) m.textContent = d.text + ' (' + Math.floor((Date.now() - S.t0) / 1000) + ' ث)';
  };

  function showError(msg, mode) {
    var c = $('state-card');
    c.innerHTML = '';
    c.appendChild(el('div', 'err-title', 'مش عارف أقرأ الأرقام'));
    c.appendChild(el('div', 'msg', msg || 'حصلت مشكلة'));
    var b = el('button', 'btn-primary', 'جرّب تاني');
    b.addEventListener('click', function () { hideState(); request(); });
    c.appendChild(b);
    if (mode === 'challenge' || mode === 'open') {
      var r = el('button', 'btn-ghost', mode === 'challenge' ? 'افتح شاشة التحقق' : 'افتح الصفحة');
      r.addEventListener('click', function () {
        hideState();
        if (A && A.reveal) A.reveal();
      });
      c.appendChild(r);
    } else {
      var g = el('button', 'btn-ghost', 'تغيير بيانات الدخول');
      g.addEventListener('click', function () {
        hideState();
        if (A && A.logout) A.logout();
        showLogin('');
      });
      c.appendChild(g);
    }
    $('state').classList.remove('hidden');
  }
  function hideState() { $('state').classList.add('hidden'); }

  function showLogin(errText) {
    hideState();
    $('login').classList.remove('hidden');
    $('login-err').textContent = errText || '';
    var b = $('do-login');
    b.textContent = 'دخول';
    b.disabled = false;
    try { $('email').focus(); } catch (e) { }
  }
  function hideLogin() { $('login').classList.add('hidden'); }

  /* -------------------------------- rendering ------------------------------ */
  function renderSummary(d) {
    amt($('s-total'), d.total);
    $('s-orders').textContent = (d.orders === null || d.orders === undefined)
      ? '' : (d.orders + ' أوردر');
    amt($('s-cash'), d.cash);
    amt($('s-visa'), d.visa);
    amt($('s-delivery'), d.delivery);

    var items = (d.items || []).slice().sort(function (a, b) { return b.net - a.net; });
    var box = $('s-top');
    box.innerHTML = '';
    box.appendChild(el('div', 'ti-h', 'أكبر الأصناف'));
    if (!items.length) {
      box.appendChild(el('div', 'ti-row', 'مفيش أصناف'));
    } else {
      for (var i = 0; i < Math.min(3, items.length); i++) {
        var r = el('div', 'ti-row');
        r.appendChild(el('span', null, items[i].name));
        var bb = el('b');
        amt(bb, items[i].net);
        r.appendChild(bb);
        box.appendChild(r);
      }
    }
    var foot = [];
    if (d.discount) foot.push('الخصم ' + money(d.discount));
    if (d.qtyTotal) foot.push('عدد الوحدات ' + fmt(d.qtyTotal));
    if (d.gross && d.discount) foot.push('قبل الخصم ' + money(d.gross));
    $('s-foot').textContent = foot.join(' · ');
  }

  function renderItems(d) {
    var items = (d.items || []).slice().sort(function (a, b) { return b.net - a.net; });
    var box = $('i-rows');
    box.innerHTML = '';
    if (!items.length) {
      box.appendChild(el('div', 'row', 'مفيش أصناف'));
    } else {
      for (var i = 0; i < items.length; i++) {
        var r = el('div', 'row');
        r.appendChild(el('div', 'c-name', items[i].name));
        r.appendChild(el('div', 'c-qty', fmt(items[i].qty)));
        var ca = el('div', 'c-amt');
        amt(ca, items[i].net);
        r.appendChild(ca);
        box.appendChild(r);
      }
    }
    var sum = 0;
    for (var k = 0; k < items.length; k++) sum += items[k].net;
    var t = $('i-total');
    t.innerHTML = '';
    t.appendChild(el('span', null, 'الإجمالي' + (d.qtyTotal ? ' (' + fmt(d.qtyTotal) + ' وحدة)' : '')));
    var tv = el('span');
    amt(tv, sum);
    t.appendChild(tv);
  }

  function renderPayments(d) {
    var box = $('p-rows');
    box.innerHTML = '';
    var rows = d.payments || [];
    if (!rows.length) {
      box.appendChild(el('div', 'row', 'مفيش بيانات دفع'));
    } else {
      for (var i = 0; i < rows.length; i++) {
        var r = el('div', 'p-row');
        var lbl = String(rows[i].label || '');
        var hasCount = (rows[i].count !== null && rows[i].count !== undefined);
        if (hasCount) lbl = lbl.replace(/\s*\(\d+\)\s*$/, '');
        r.appendChild(el('div', 'p-name', payLabel(lbl)));
        if (hasCount) {
          r.appendChild(el('div', 'p-count', String(rows[i].count)));
        }
        var pa = el('div', 'p-amt');
        amt(pa, rows[i].amount);
        r.appendChild(pa);
        box.appendChild(r);
      }
    }
    var t = $('p-total');
    t.innerHTML = '';
    var a = el('div', 'list-total');
    a.appendChild(el('span', null, 'قيمة التوصيل'));
    a.appendChild(amt(el('span'), d.delivery));
    var b = el('div', 'list-total');
    b.appendChild(el('span', null, 'الإجمالي الكلي'));
    b.appendChild(amt(el('span'), d.total));
    t.appendChild(a);
    t.appendChild(b);
  }

  function renderGroup(wrapId, rows, map) {
    var wrap = $(wrapId);
    wrap.innerHTML = '';
    if (!rows || !rows.length) {
      wrap.appendChild(el('div', 'mini-empty', 'مفيش بيانات'));
      return;
    }
    var box = el('div', 'list');
    for (var i = 0; i < rows.length; i++) {
      var r = el('div', 'p-row');
      r.appendChild(el('div', 'p-name', map ? map(rows[i].label) : rows[i].label));
      r.appendChild(el('div', 'p-count', String(rows[i].count)));
      var ga = el('div', 'p-amt');
      amt(ga, rows[i].amount);
      r.appendChild(ga);
      box.appendChild(r);
    }
    wrap.appendChild(box);
  }

  function render(d) {
    S.data = d;
    $('empty-card').classList.add('hidden');
    $('day').textContent = dayLine(d.from, d.to);
    renderSummary(d);
    renderItems(d);
    renderPayments(d);
    renderGroup('o-types-wrap', d.orderTypes, typeLabel);
    renderGroup('o-apps-wrap', d.deliveryApps);
    showTab(S.tab);
  }

  function showEmpty(d) {
    S.data = null;
    ['v-summary', 'v-items', 'v-payments', 'v-orders'].forEach(function (id) {
      $(id).classList.add('hidden');
    });
    $('empty-card').classList.remove('hidden');
    var why = $('empty-why');
    if (why && d) {
      var parts = [];
      parts.push('زاد رجّع ' + ((d.orders === null || d.orders === undefined) ? '—' : d.orders)
        + ' أوردر و' + fmt(d.total || 0) + ' جنيه');
      if (d.from) parts.push('للفترة ' + d.from + (d.to && d.to !== d.from ? ' → ' + d.to : ''));
      parts.push('القراية ' + (d.src === 'webview' ? 'من صفحة زاد' : 'مباشرة'));
      why.textContent = parts.join(' · ');
    } else if (why) {
      why.textContent = '';
    }
  }

  function showTab(tab) {
    S.tab = tab;
    var tabs = document.querySelectorAll('.tab');
    for (var i = 0; i < tabs.length; i++) {
      tabs[i].classList.toggle('on', tabs[i].getAttribute('data-tab') === tab);
    }
    var map = { summary: 'v-summary', items: 'v-items', payments: 'v-payments', orders: 'v-orders' };
    if (!S.data) return;                     /* the empty card owns the area */
    $('empty-card').classList.add('hidden');
    for (var k in map) {
      if (map.hasOwnProperty(k)) $(map[k]).classList.toggle('hidden', k !== tab);
    }
    $('views').scrollTop = 0;
  }

  function setRange(range) {
    S.range = range;
    var chips = document.querySelectorAll('.chip');
    for (var i = 0; i < chips.length; i++) {
      chips[i].classList.toggle('on', chips[i].getAttribute('data-range') === range);
    }
  }

  /* ------------------------------- the bridge ------------------------------ */
  function request() {
    showLoading();
    try {
      if (S.range === 'custom') {
        if (!A || !A.requestCustom) { showError('التطبيق مش جاهز، اقفل البرنامج وافتحه تاني'); return; }
        A.requestCustom(S.from, S.to);
        return;
      }
      if (!A || !A.request) { showError('التطبيق مش جاهز، اقفل البرنامج وافتحه تاني'); return; }
      A.request(S.range);
    } catch (e) { showError('حصلت مشكلة في القراءة'); }
  }

  /* ---------------------------- the custom sheet --------------------------- */
  function isoToday() {
    var d = new Date();
    return d.getFullYear() + '-' + p2(d.getMonth() + 1) + '-' + p2(d.getDate());
  }
  function p2(n) { return (n < 10 ? '0' : '') + n; }
  function openSheet() {
    var base = (S.data && S.data.from) ? S.data.from : isoToday();
    $('d-from').value = S.from || base;
    $('d-to').value = S.to || base;
    $('range-err').textContent = '';
    $('sheet').classList.remove('hidden');
  }
  function closeSheet() { $('sheet').classList.add('hidden'); }

  
  window.WWS_RENDER_ORDERS = function (d) {
    var c = $('o-count'), l = $('o-list');
    if (!c || !l) return;
    var list = (d && d.orderList) || [];
    var count = (d && d.ordersPageCount != null) ? d.ordersPageCount
      : ((d && d.orders != null) ? d.orders : list.length);
    c.textContent = 'الطلبات: ' + count + ' أوردر';
    l.innerHTML = '';
    if (!list.length) {
      var empty = el('div', 'order-card',
        'عدد الأوردرات ظاهر فوق، لكن قائمة الأوردرات لسه ما اتقرتش من صفحة طلبات زاد. جرّب تحديث.' +
        ((d && (d.ordersDebug || d.ordersError)) ? ' [' + (d.ordersDebug || d.ordersError) + ']' : ''));
      l.appendChild(empty);
      return;
    }
    if (d && d.ordersDebug) l.appendChild(el('div', 'order-meta', d.ordersDebug));
    list.forEach(function (o) {
      var card = el('div', 'order-card');
      var head = el('div', 'order-head');
      head.appendChild(el('b', null, 'أوردر #' + (o.number || o.id || '')));
      var meta = [];
      if (o.itemsCount != null) meta.push(o.itemsCount + ' صنف');
      if (o.type) meta.push(typeLabel(o.type));
      if (o.elapsed) meta.push('من ' + o.elapsed);
      if (o.time) meta.push(o.time);
      if (o.source) meta.push(o.source);
      if (o.cashier) meta.push('بواسطة ' + o.cashier);
      if (o.paid) meta.push('مدفوع');
      head.appendChild(el('span', 'order-meta', meta.join(' · ')));
      if (o.total != null) {
        var tot = el('span', 'order-total');
        amt(tot, o.total);
        head.appendChild(tot);
      }
      card.appendChild(head);
      var box = el('div', 'order-items');
      var items = o.items || [];
      if (items.length) {
        items.forEach(function (x) {
          var r = el('div', 'order-item');
          r.appendChild(el('span', null, x.name + ' × ' + (x.qty || 1) + (x.price != null ? ' (' + fmt(x.price) + ')' : '')));
          if (x.amount != null) {
            var a = el('span');
            amt(a, x.amount);
            r.appendChild(a);
          }
          box.appendChild(r);
        });
      } else {
        box.appendChild(el('div', null,
          o.note || 'أصناف الأوردر ده ما اتقرتش من زاد.'));
      }
      card.appendChild(box);
      card.addEventListener('click', function () { card.classList.toggle('open'); });
      l.appendChild(card);
    });
  };

  window.WWS_ON_DATA = function (payload) {
    var d = payload;
    if (typeof payload === 'string') {
      try { d = JSON.parse(payload); } catch (e) { d = null; }
    }
    if (!d) { showError('رد غير مفهوم من زاد'); return; }
    hideState();
    if (d.challenge) { showError(d.error || 'زاد طالب تحقق، اعمله في الشاشة اللي فتحت', 'challenge'); return; }
    if (d.openPage) { showError(d.error || 'الصفحة ماردّتش، شوفها بنفسك', 'open'); return; }
    if (d.login) { showLogin('محتاج تسجيل دخول'); return; }
    /* an empty report is still a valid answer: it must never be drawn as zeros */
    if (d.empty) { $('day').textContent = dayLine(d.from, d.to); showEmpty(d); return; }
    if (d.ok) { render(d); window.WWS_RENDER_ORDERS(d); return; }
    showError(d.error || 'مش عارف أقرأ الأرقام');
  };

  window.WWS_ON_LOGINSTEP = function (payload) {
    var d = payload;
    if (typeof payload === 'string') { try { d = JSON.parse(payload); } catch (e) { d = null; } }
    if (!d || !d.text) return;
    var el = $('login-step');
    if (el) el.textContent = d.text;
  };

  window.WWS_ON_LOGIN = function (payload) {
    var d = payload;
    if (typeof payload === 'string') {
      try { d = JSON.parse(payload); } catch (e) { d = null; }
    }
    if (d && d.ok) {
      hideLogin();
      request();
      return;
    }
    var msg = (d && d.error) ? d.error : 'الدخول مش نافع، راجع الإيميل وكلمة السر';
    showLogin(msg);
    if (d && d.reveal && A && A.reveal) A.reveal();
  };

  window.WWS_ON_STATE = function (payload) {
    var d = payload;
    if (typeof payload === 'string') {
      try { d = JSON.parse(payload); } catch (e) { d = null; }
    }
    if (!d) return;
    if (typeof d.reveal === 'boolean') return;         /* reveal / back from the reveal screen */
    if (d.challenge) { showLogin('زاد طالب حاجة زيادة، ساعدني أدخل'); return; }
    /* no saved login: try the live session first. If it is dead the read comes
       back with login:true and the login card appears with its message. */
    request();
  };

  /* -------------------------------- wiring -------------------------------- */
  document.addEventListener('click', function (e) {
    var t = e.target;
    if (!t || !t.getAttribute) return;
    var r = t.getAttribute('data-range');
    if (r) {
      if (r === 'custom') { openSheet(); return; }
      if (r === S.range && S.data) { request(); return; }   /* tap the active range to refresh */
      setRange(r);
      request();
      return;
    }
    var tb = t.getAttribute('data-tab');
    if (tb) { showTab(tb); }
  });

  $('do-login').addEventListener('click', function () {
    var email = ($('email').value || '').trim();
    var pass = $('password').value || '';
    if (!email || !pass) { $('login-err').textContent = 'اكتب الإيميل وكلمة السر'; return; }
    if (!A || !A.login) { $('login-err').textContent = 'التطبيق مش جاهز'; return; }
    $('login-err').textContent = '';
    $('login-step').textContent = '';
    $('do-login').textContent = 'بيدخل…';
    $('do-login').disabled = true;
    try { A.login(email, pass); } catch (e) { showLogin('حصلت مشكلة في الدخول'); }
  });

  $('help').addEventListener('click', function () {
    if (A && A.reveal) A.reveal();
  });

  $('do-range').addEventListener('click', function () {
    var f = $('d-from').value, t = $('d-to').value;
    if (!f || !t) { $('range-err').textContent = 'اختار التاريخين'; return; }
    if (t < f) { var x = f; f = t; t = x; }
    S.from = f; S.to = t;
    setRange('custom');
    closeSheet();
    request();
  });
  $('cancel-range').addEventListener('click', closeSheet);

  /* ------------------------ hidden diagnostics (long-press) ---------------- */
  function diagPanel() {
    var p = $('diag');
    if (p) return p;
    p = el('div', 'diag hidden');
    p.id = 'diag';
    document.body.appendChild(p);
    return p;
  }
  function openDiag() {
    var p = diagPanel();
    p.innerHTML = '';
    var head = el('div', 'diag-head', 'تشخيص');
    var body = el('div', 'diag-body', 'بيقرا…');
    var bRef = el('button', 'btn-ghost', 'تحديث');
    var bTest = el('button', 'btn-ghost', 'جرّب القراية دلوقتي');
    var bSnap = el('button', 'btn-primary', 'صوّر الصفحة المخفية');
    var out = el('pre', 'diag-out', '');
    var img = el('div', 'diag-img', '');
    var bClose = el('button', 'btn-ghost', 'قفل');
    bRef.addEventListener('click', function () { body.textContent = 'بيقرا…'; if (A && A.diag) A.diag(); });
    bTest.addEventListener('click', function () { out.textContent = 'بيبعت…'; if (A && A.testRead) A.testRead(); else out.textContent = 'مش متاح'; });
    bSnap.addEventListener('click', function () { img.textContent = 'بيصوّر…'; if (A && A.snap) A.snap(); });
    bClose.addEventListener('click', function () { p.classList.add('hidden'); });
    p.appendChild(head);
    p.appendChild(body);
    p.appendChild(bRef);
    p.appendChild(bTest);
    p.appendChild(out);
    p.appendChild(bSnap);
    p.appendChild(img);
    p.appendChild(bClose);
    p.classList.remove('hidden');
    if (A && A.diag) A.diag();
  }
  function parse(x) { if (!x) return null; if (typeof x === 'object') return x; try { return JSON.parse(x); } catch (e) { return null; } }

  window.WWS_ON_DIAG = function (payload) {
    var d = payload;
    if (typeof payload === 'string') { try { d = JSON.parse(payload); } catch (e) { d = null; } }
    S.diag = d;
    var p = diagPanel();
    var body = p.querySelector('.diag-body');
    if (!body) return;
    if (!d) { body.textContent = 'مفيش رد من الصفحة المخفية'; return; }
    if (d.error) { body.textContent = d.error; return; }
    var info = S.info || null;
    if (!info) { cmd('diagInfo'); }
    var f = d.feat || {};
    var rows = [
      ['الرابط', d.url || '—'],
      ['العنوان', d.title || '—'],
      ['الحالة', d.ready || '—'],
      ['خانات دخول', d.login ? 'أيوه' : 'لأ'],
      ['جداول', String(d.tables)],
      ['iframes', String(d.iframes)],
      ['تحقق/كابتشا', d.challenge ? 'أيوه' : 'لأ'],
      ['UA', d.ua || '—']
    ];
    if (info) {
      rows.push(['ويب فيو', (info.wvPackage || '?') + ' ' + (info.wvVersion || '?')]);
      rows.push(['أندرويد', (info.android || '?') + ' (API ' + info.sdk + ') ' + (info.model || '')]);
      var v = parse(info.view);
      if (v) {
        rows.push(['الويب فيو المخفي',
          (v.attached ? 'متضاف' : 'مش متضاف') + ' / ' + (v.shown ? 'ظاهر' : 'مش ظاهر') +
          ' / ' + v.w + '×' + v.h + ' / alpha ' + v.alpha + ' / ' + (v.ready ? 'الصفحة جاهزة' : 'لسه بتحمل')]);
        rows.push(['رابط الصفحة المخفية', v.url || '—']);
      }
      var e = parse(info.err);
      if (e) rows.push(['آخر خطأ صفحة', (e.kind || '') + ' ' + (e.code || '') + ' ' + (e.desc || '') + ' — ' + (e.url || '')]);
      var nt = parse(info.net);
      if (nt) {
        rows.push(['الشبكة لزاد', nt.ok ? ('وصل (' + nt.status + ' في ' + nt.ms + ' مللي، ' + nt.bytes + ' بايت)')
                                       : ('مش واصل: ' + (nt.error || nt.status))]);
      }
    }
    rows.push(['دعم ?. / arrow / template / async',
      [f.opt, f.arrow, f.tpl, f.async].map(function (x) { return x ? '✓' : '✗'; }).join(' ')]);
    body.textContent = rows.map(function (r) { return r[0] + ': ' + r[1]; }).join('\n');
    var hb = p.querySelector('.diag-http');
    if (!hb) { hb = el('pre', 'diag-out diag-http'); p.appendChild(hb); }
    hb.textContent = 'طلبات HTTP:\n' + ((S.http && S.http.length) ? S.http.join('\n') : '—');
  };
  window.WWS_ON_DIAGINFO = function (payload) {
    var d = payload;
    if (typeof payload === 'string') { try { d = JSON.parse(payload); } catch (e) { d = null; } }
    if (!d) return;
    S.info = d;
    if (S.diag) window.WWS_ON_DIAG(S.diag);
  };
  window.WWS_ON_HTTP = function (payload) {
    var d = payload;
    if (typeof payload === 'string') { try { d = JSON.parse(payload); } catch (e) { d = null; } }
    S.http = (d && d.lines) ? d.lines : [];
    var p = diagPanel();
    var box = p.querySelector('.diag-http');
    if (!box) { box = el('pre', 'diag-out diag-http'); p.appendChild(box); }
    box.textContent = 'طلبات HTTP:\n' + (S.http.length ? S.http.join('\n') : '—');
  };
  window.WWS_ON_DIAGTEST = function (payload) {
    var d = payload;
    if (typeof payload === 'string') { try { d = JSON.parse(payload); } catch (e) { d = null; } }
    var p = diagPanel();
    var out = p.querySelector('.diag-out');
    if (!out) return;
    out.textContent = (d && d.text) ? d.text : 'مفيش رد';
  };
  window.WWS_ON_SNAP = function (payload) {
    var d = payload;
    if (typeof payload === 'string') { try { d = JSON.parse(payload); } catch (e) { d = null; } }
    var p = diagPanel();
    var img = p.querySelector('.diag-img');
    if (!img) return;
    img.innerHTML = '';
    if (!d || !d.data) { img.textContent = (d && d.error) ? d.error : 'مفيش صورة'; return; }
    var im = document.createElement('img');
    im.className = 'diag-shot';
    im.src = d.data;
    img.appendChild(im);
  };
  (function () {
    var d = $('day'), t = null;
    function start() { if (t) return; t = setTimeout(function () { t = null; openDiag(); }, 800); }
    function stop() { if (t) { clearTimeout(t); t = null; } }
    if (!d) return;
    d.addEventListener('touchstart', start, { passive: true });
    d.addEventListener('touchend', stop);
    d.addEventListener('touchmove', stop);
    d.addEventListener('mousedown', start);
    d.addEventListener('mouseup', stop);
    d.addEventListener('mouseleave', stop);
  })();

  /* ------------------------------- start up ------------------------------- */
  function boot() {
    setRange('today');
    showTab('summary');
    cmd('status');                                   /* the answer comes back as WWS_ON_STATE */
  }

  boot();
})();
