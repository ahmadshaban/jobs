/* شارات «جديد» و«تم التعديل» + ترتيب القايمة.
   بتتحسب وقت فتح الصفحة بتاريخ جهاز الزائر (بتوقيت القاهرة)،
   فمش محتاجة نشرة جديدة عشان الشارة تتحدّث أو تتشال بعد الأسبوع. */
(function () {
  var WEEK = 7, MS = 86400000;

  function pad(n) { n = String(n); return n.length < 2 ? '0' + n : n; }

  function todayCairo() {
    try {
      return new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Cairo', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
    } catch (e) {
      var d = new Date();
      return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
    }
  }

  function dayNum(s) {
    if (!s) return null;
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(s));
    if (!m) return null;
    return Math.round(Date.UTC(+m[1], +m[2] - 1, +m[3]) / MS);
  }

  var today = dayNum(todayCairo());

  function stateOf(el) {
    var a = dayNum(el.getAttribute('data-added'));
    var e = dayNum(el.getAttribute('data-edited'));
    var isNew = (a !== null && today !== null && today - a >= -1 && today - a < WEEK);
    var isEdited = (!isNew && e !== null && today !== null && today - e >= -1 && today - e < WEEK);
    return { isNew: isNew, isEdited: isEdited, added: a, edited: e };
  }

  function badgeSlot(el) {
    var slot = el.querySelector('.badge-slot');
    if (slot) return { box: slot, prepend: true };
    var box = el.querySelector('.tags');
    if (!box) {
      box = document.createElement('div');
      box.className = 'tags';
      var hint = el.querySelector('.apply-hint');
      if (hint && hint.parentNode === el) el.insertBefore(box, hint);
      else el.appendChild(box);
    }
    return { box: box, prepend: false };
  }

  function paint(el) {
    var s = stateOf(el);
    var want = s.isNew ? 'new' : (s.isEdited ? 'edited' : null);
    var hasNew = !!el.querySelector('.tag.new');
    var hasEd = !!el.querySelector('.tag.edited');
    if (want === 'new' && hasNew && !hasEd) return s;
    if (want === 'edited' && hasEd && !hasNew) return s;
    if (!want && !hasNew && !hasEd) return s;
    var olds = el.querySelectorAll('.tag.new, .tag.edited');
    for (var oi = 0; oi < olds.length; oi++) olds[oi].remove();
    if (want) {
      var slot = badgeSlot(el);
      var c = document.createElement('span');
      c.className = 'tag ' + want;
      c.textContent = (want === 'new') ? '✨ جديد' : '✏️ تم التعديل';
      if (slot.prepend) slot.box.insertBefore(c, slot.box.firstChild);
      else slot.box.appendChild(c);
    }
    return s;
  }

  function groupOf(el, s) {
    if (s.isNew) return 0;
    if (s.isEdited) return 1;
    if (el.classList.contains('done')) return 3;
    return 2;
  }

  function sortLists() {
    var lists = document.querySelectorAll('.jobs');
    for (var i = 0; i < lists.length; i++) {
      var list = lists[i], cards = [];
      for (var k = 0; k < list.children.length; k++) {
        if (list.children[k].classList.contains('job')) cards.push(list.children[k]);
      }
      if (cards.length < 2) continue;
      var rows = cards.map(function (el, idx) {
        var s = stateOf(el);
        return { el: el, idx: idx, s: s, g: groupOf(el, s) };
      });
      rows.sort(function (x, y) {
        if (x.g !== y.g) return x.g - y.g;
        if (x.g === 0) return (y.s.added || 0) - (x.s.added || 0) || x.idx - y.idx;
        if (x.g === 1) return (y.s.edited || 0) - (x.s.edited || 0) || x.idx - y.idx;
        return x.idx - y.idx;
      });
      for (var j = 0; j < rows.length; j++) list.appendChild(rows[j].el);
    }
  }

  function run() {
    var nodes = document.querySelectorAll('[data-added],[data-edited]');
    for (var i = 0; i < nodes.length; i++) paint(nodes[i]);
    sortLists();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', run);
  else run();
})();
