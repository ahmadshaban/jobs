/* تبويب «الأكثر تقديمًا» في لوحة الأدمن.
   بيقرا الوظايف من نفس شيت الوظايف (api: list) وبيحوّل الشارة لكل مصنع لوحده.
   الحالة بتتحفظ في عمود «الحالة» — نفس المصدر اللي البناء بيقرا منه،
   والحفظ من اللوحة بيطلب تحديث الموقع تلقائيًا (onSheetEdit في السكربت). */
(function () {
  'use strict';
  var FLAG = 'الأكثر تقديمًا';
  var STYLE_ID = 'featAdminStyle';

  var css = ''
    + '.feat-wrap{max-width:760px;margin:0 auto;padding:0 12px 90px}'
    + '.feat-head{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:6px 0 4px}'
    + '.feat-head h1{font-size:19px;font-weight:900;margin:0}'
    + '.feat-badge{background:#F7F2E4;color:#6E5B22;border:1px solid #E4D8B6;border-radius:999px;padding:3px 9px;font-size:10.5px;font-weight:900}'
    + '.feat-note{color:#5b6c80;font-size:12.5px;line-height:1.7;margin:4px 0 12px}'
    + '.feat-count{background:#EAF1FB;color:#17376a;border:1px solid #a7bedf;border-radius:10px;padding:8px 12px;font-size:13px;font-weight:800;margin-bottom:10px;display:inline-block}'
    + '.feat-search{width:100%;padding:11px 12px;border:1px solid #cbd4e0;border-radius:12px;font:inherit;margin-bottom:12px;background:#fff}'
    + '.feat-list{display:flex;flex-direction:column;gap:8px}'
    + '.feat-row{display:flex;align-items:center;gap:10px;background:#fff;border:1px solid #e3e8ef;border-radius:14px;padding:11px 12px;box-shadow:0 1px 2px rgba(16,38,70,.05)}'
    + '.feat-row.on{border-color:#E4D8B6;background:#FFFDF7}'
    + '.feat-txt{flex:1;min-width:0}'
    + '.feat-name{font-size:14px;font-weight:900;color:#102646;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}'
    + '.feat-meta{font-size:11.5px;color:#5b6c80;margin-top:3px}'
    + '.feat-sw{position:relative;width:52px;height:30px;flex:0 0 auto;border-radius:999px;border:1px solid #cbd4e0;background:#eceff2;cursor:pointer;transition:.18s}'
    + '.feat-sw[aria-checked="true"]{background:#1E7A34;border-color:#1E7A34}'
    + '.feat-sw i{position:absolute;top:3px;right:3px;width:22px;height:22px;border-radius:50%;background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.25);transition:.18s}'
    + '.feat-sw[aria-checked="true"] i{right:27px}'
    + '.feat-sw[disabled]{opacity:.55;cursor:progress}'
    + '.feat-msg{position:fixed;bottom:14px;right:12px;left:12px;max-width:520px;margin:0 auto;background:#102646;color:#fff;border-radius:12px;padding:11px 14px;font-size:13px;font-weight:800;box-shadow:0 8px 24px rgba(16,38,70,.3);opacity:0;pointer-events:none;transition:.2s;z-index:60}'
    + '.feat-msg.show{opacity:1}'
    + '.feat-msg.err{background:#B3261E}'
    + '.feat-empty{color:#5b6c80;font-size:13px;padding:14px 0}';

  function addStyle() {
    if (document.getElementById(STYLE_ID)) return;
    var s = document.createElement('style');
    s.id = STYLE_ID;
    s.textContent = css;
    document.head.appendChild(s);
  }

  function h(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c];
    });
  }

  function hasFlag(v) { return String(v || '').indexOf(FLAG) >= 0; }
  function withoutFlag(v) {
    return String(v || '').replace(new RegExp('\\s*' + FLAG + '\\s*', 'g'), ' ').replace(/\s*·\s*·\s*/g, ' · ').replace(/^\s*·\s*|\s*·\s*$/g, '').replace(/\s{2,}/g, ' ').trim();
  }
  function withFlag(v) {
    var base = withoutFlag(v);
    return base ? base + ' · ' + FLAG : FLAG;
  }

  var state = { headers: [], rows: [], q: '' };

  function panelHTML() {
    return '<div class="feat-wrap">'
      + '<div class="feat-head"><h1>الأكثر تقديمًا</h1><span class="feat-badge">★ شارة الكارت</span></div>'
      + '<p class="feat-note">شغّل الشارة على أي مصنع: بتظهر فوق كارت الوظيفة، والمصنع بيتقدّم أول قايمة منطقته. الحفظ بيحصل في شيت الوظايف على طول، والموقع بيتحدّث في دقيقة تقريبًا.</p>'
      + '<div class="feat-count" id="featCount">—</div>'
      + '<input class="feat-search" id="featSearch" type="search" placeholder="دوّر على مصنع أو منطقة" autocomplete="off">'
      + '<div class="feat-list" id="featList"><p class="feat-empty">جاري التحميل...</p></div>'
      + '<div class="feat-msg" id="featMsg"></div>'
      + '</div>';
  }

  function msg(text, err) {
    var el = document.getElementById('featMsg');
    if (!el) return;
    el.textContent = text;
    el.classList.toggle('err', !!err);
    el.classList.add('show');
    clearTimeout(msg._t);
    msg._t = setTimeout(function () { el.classList.remove('show'); }, 4200);
  }

  function idx(name) { return state.headers.indexOf(name); }
  function cell(row, name) { var i = idx(name); return i < 0 ? '' : String(row.values[i] || ''); }

  function render() {
    var list = document.getElementById('featList');
    if (!list) return;
    var q = state.q.trim();
    var items = state.rows.filter(function (r) {
      var f = cell(r, 'المصنع');
      if (!f) return false;
      if (!q) return true;
      return (f + ' ' + cell(r, 'المنطقة')).indexOf(q) >= 0;
    });
    var onCount = state.rows.filter(function (r) { return hasFlag(cell(r, 'الحالة')); }).length;
    document.getElementById('featCount').textContent = 'الشارة مفعّلة على ' + onCount + ' مصنع من ' + state.rows.filter(function (r) { return cell(r, 'المصنع'); }).length;
    if (!items.length) { list.innerHTML = '<p class="feat-empty">مفيش نتايج مطابقة.</p>'; return; }
    list.innerHTML = items.map(function (r) {
      var on = hasFlag(cell(r, 'الحالة'));
      var extra = withoutFlag(cell(r, 'الحالة'));
      return '<div class="feat-row' + (on ? ' on' : '') + '" data-row="' + r.row + '">'
        + '<div class="feat-txt"><div class="feat-name">' + h(cell(r, 'المصنع')) + '</div>'
        + '<div class="feat-meta">' + h(cell(r, 'المنطقة')) + (extra ? ' · ' + h(extra) : '') + '</div></div>'
        + '<button type="button" class="feat-sw" role="switch" aria-checked="' + (on ? 'true' : 'false') + '" aria-label="' + h(cell(r, 'المصنع')) + '"><i></i></button>'
        + '</div>';
    }).join('');
  }

  async function load() {
    try {
      var r = await window.api('list');
      if (!r || !r.ok) throw new Error((r && r.error) || 'تعذر تحميل الوظايف');
      state.headers = r.headers || [];
      state.rows = (r.rows || []).filter(function (x) { return cell(x, 'المصنع'); });
      render();
    } catch (e) {
      var list = document.getElementById('featList');
      if (list) list.innerHTML = '<p class="feat-empty">' + h(e.message || 'تعذر التحميل') + '</p>';
    }
  }

  async function toggle(rowNum, btn) {
    var row = state.rows.filter(function (x) { return x.row === rowNum; })[0];
    if (!row) return;
    var cur = cell(row, 'الحالة');
    var on = hasFlag(cur);
    var next = on ? withoutFlag(cur) : withFlag(cur);
    btn.disabled = true;
    try {
      var r = await window.api('update', { row: rowNum, data: { 'الحالة': next } });
      if (!r || !r.ok) throw new Error((r && r.error) || 'تعذر الحفظ');
      var i = idx('الحالة');
      if (i >= 0) row.values[i] = next;
      render();
      msg(on ? 'الشارة اتشالت — الموقع بيتحدّث في دقيقة' : 'الشارة اتفعّلت — الموقع بيتحدّث في دقيقة');
    } catch (e) {
      msg(e.message || 'تعذر الحفظ', true);
    } finally {
      btn.disabled = false;
    }
  }

  function mount() {
    if (document.getElementById('featuredPanel')) return;
    addStyle();
    var app = document.getElementById('app');
    if (!app) return;
    var sec = document.createElement('section');
    sec.id = 'featuredPanel';
    sec.className = 'dash-page hidden';
    sec.innerHTML = panelHTML();
    app.appendChild(sec);

    var nav = document.querySelector('.admin-tabs');
    if (nav) {
      var b = document.createElement('button');
      b.type = 'button';
      b.dataset.section = 'featured';
      b.textContent = 'الأكثر تقديمًا';
      b.addEventListener('click', function (ev) {
        ev.preventDefault();
        ev.stopPropagation();
        window.featuredAdminOpen();
      }, true);
      nav.appendChild(b);
    }

    sec.addEventListener('click', function (e) {
      var sw = e.target.closest('.feat-sw');
      if (!sw) return;
      var rowEl = sw.closest('[data-row]');
      if (rowEl) toggle(Number(rowEl.getAttribute('data-row')), sw);
    });
    sec.addEventListener('input', function (e) {
      if (e.target.id === 'featSearch') { state.q = e.target.value; render(); }
    });
    window.featuredAdminOpen = function () {
      document.querySelectorAll('#app > section').forEach(function (p) { p.classList.toggle('hidden', p.id !== 'featuredPanel'); });
      document.querySelectorAll('.admin-tabs button').forEach(function (x) { x.classList.toggle('active', x.dataset.section === 'featured'); });
      var fab = document.getElementById('fab'); if (fab) fab.classList.add('hidden');
      window.scrollTo(0, 0);
      load();
    };
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();
