# -*- coding: utf-8 -*-
"""مولّد موقع بوابة الوظائف: صفحات ثابتة SEO من الشيت مباشرة.
يشتغل محلي وعلى GitHub Actions. مفيش أي جافاسكريبت لجلب البيانات في الصفحات."""
import datetime, html, json, os, re, shutil, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from data import (SHEET_ID, PHONE, SITE_BASE, SITE_NAME, SITE_NAME_CC,
                  fetch_csv, load_jobs, visible_jobs, sort_jobs, group_by_city,
                  city_name, city_slug, job_id, is_done, is_urgent, is_new, is_edited, is_daily,
                  parse_day,
                  parse_shifts, parse_contacts, pays, pay_score, hours_only, num_of,
                  is_makka_office)

OUT = os.environ.get("OUT_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "site"))
BUILD_STAMP = datetime.datetime.utcnow().strftime("%Y%m%d%H%M%S")
TODAY = datetime.date.today()
SHOW_APPLY_FORM = False  # لو عايز الزرار يفتح الفورم بدل ما تكون ظاهرة: خليها False
APPLY_FLOW_PAGE = True  # "قدّم دلوقتي" يفتح صفحة فورم مستقلة
STATS_URL = "https://script.google.com/macros/s/AKfycbwr_pFD5PMl-cSyBS6vFf-Pa_Mr8pc_zxHUxPfHHjAWtkwME0iIEBPwvvm0cOjn_f4f/exec"


# Dashboard settings are public website copy only, never passwords or applicant data.
DASH_API="https://script.google.com/macros/s/AKfycbzwMRST469OBo-ym0Ccn-Ot84jGrL0KEM9SZcnfe-tip2U6-1gyryjnYxdNNsiwbLEyng/exec"
DASH_CONFIG={}
def load_dashboard_config():
    global DASH_CONFIG, PHONE, SITE_NAME, SITE_NAME_CC
    import urllib.request
    with urllib.request.urlopen(DASH_API+"?action=getConfig",timeout=40) as response:
        result=json.load(response)
    if not result.get('ok') or not isinstance(result.get('config'),dict):
        raise RuntimeError('Dashboard configuration unavailable; refusing to publish stale settings')
    DASH_CONFIG=result['config'];PHONE=DASH_CONFIG['whatsapp'];SITE_NAME=DASH_CONFIG['site_name'];SITE_NAME_CC=DASH_CONFIG['cc_site_name']

def transport_notice(j):
    return DASH_CONFIG.get('transport_notice','▸ لو مكانك خارج {area}، المواصلات لحد نقطة التجمع جوه {area} على حسابك الشخصي، ومن نقطة التجمع عربيات المصنع بتاخدك.').replace('{area}',city_of(j))

def transport_kind(j):
    """Only a positive external-transport statement suppresses the warning."""
    def norm(v):
        return re.sub(r"[\u064B-\u065F\u0670ـ]", "", str(v or "")).replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه")
    def absent(t):
        return bool(re.search(r"(?:غير|مش|موش)\s*(?:متوفر|متاح|موجود)|لا\s*(?:يوجد|توجد|يتوفر|تتوفر)|بدون|مفيش|لا يوجد|علي حسابك|على حسابك", t)) or t.strip() in ["لا", "غير متوفر", "غير متاح", "لا يوجد"]
    internal=False
    for key in ["المواصلات", "ملاحظات", "العنوان", "تفاصيل المرتب"]:
        for clause in re.split(r"[\n،؛.!]", norm(j.get(key))):
            if not clause or absent(clause):
                continue
            transport=(key=="المواصلات" or "مواصلات" in clause)
            if transport and "خارجي" in clause:
                return "external"
            if transport and re.search(r"داخلي|من السكن|داخل مدينه|الحي 12",clause):
                internal=True
    return "internal" if internal else "none"

def transport_form_notice(j):
    kind=transport_kind(j)
    if kind=="external":
        return ""
    internal='المواصلات المتاحة داخلية فقط. ' if kind=="internal" else ''
    return '<aside class="transport-before-submit" role="note"><h2>مهم قبل التقديم: المواصلات</h2><p>'+esc(internal+transport_notice(j))+'</p></aside>'

def form_facts_line(j):
    """سطر مختصر للسكن والمواصلات فوق زرار التقديم — عشان المعلومة تفضل واضحة من غير ما تزقّ الزرار تحت الشاشة."""
    bits = []
    k = transport_kind(j)
    if k == "internal":
        bits.append("🚌 مواصلات داخلية فقط")
    elif k == "none":
        bits.append("🚌 من غير مواصلات")
    h = str(j.get("السكن") or "")
    if "متوفر" in h or "متاح" in h:
        bits.append("🏠 سكن متوفر")
    elif h.strip() and "غير" in h:
        bits.append("🏠 من غير سكن")
    return '<p class="form-facts">' + " · ".join(bits) + '</p>' if bits else ""

def configured(text):
    pairs={"📍 اختار منطقتك":"home_heading","💬 اسأل على الواتساب":"question_label","قدّم دلوقتي":"apply_label","اشتغلي أونلاين من موبايلك":"cc_heading","مسوّقة في فريق التوظيف":"cc_job_title","🚌 مهم قبل التقديم":"transport_title"}
    for old,key in pairs.items():text=text.replace(old,esc(DASH_CONFIG.get(key,old)))
    return text

def esc(s): return html.escape(str(s or ""), quote=True)

def public_notes(value):
    return " · ".join(
        part.strip() for part in re.split(r"[\n·]+", str(value or ""))
        if part.strip() and not re.search(r"makka", part, re.IGNORECASE)
    )

def office_mark(j):
    """علامة المكتب الداخلية: حرف M صغير في آخر الكارت، من غير أي اسم مكتب."""
    if not is_makka_office(j):
        return ""
    return '<span class="office-mark" aria-hidden="true">M</span>'

def office_mark_html(j, extra=""):
    """حرف M آخر حاجة جوه الكارت — تحت كل حاجة (طلب أحمد 2026-12-27)."""
    svg = office_mark(j)
    return f'<div class="card-mark{extra}">{svg}</div>' if svg else ""

# شعار المكتب في آخر صفحة الوظيفة (طلب أحمد 2027-01-02): شعار بس، من غير كابشن
# ومن غير لينك، لصفحات وظايف المكتب ده بس. المفتاح (المنطقة، المصنع).
# لإضافة مكتب تاني: حط ملف الشعار في مجلد site/ وزوّد سطور وظايفه هنا.
OFFICE_SIGNATURES = {
    ("السادات", "مصنع الشيبسي"): "office-mark-makkah.png",
    ("السادات", "مصنع البسكوت"): "office-mark-makkah.png",
    ("السادات", "مصنع الصلصة"): "office-mark-makkah.png",
    ("السادات", "مصنع البلاستيك"): "office-mark-makkah.png",
    ("السادات", "مصنع الفراولة"): "office-mark-makkah.png",
}

def office_signature_html(j, prefix):
    """شعار المكتب آخر صفحة الوظيفة: تحت بيانات مسؤول التواصل وفوق سطر الفوتر —
    صغير وعلى شمال عمود المحتوى وآخر حاجة في الصفحة، توقيع هادي مش بانر."""
    logo = OFFICE_SIGNATURES.get((city_base(j), str(j.get("المصنع") or "").strip()))
    if not logo:
        return ""
    return ('<div class="wrap"><div class="office-signature" style="text-align:left;padding-left:6px;margin:10px 0 0">'
            '<img src="' + prefix + logo + '" alt="Makkah" width="44" height="29" '
            'style="width:44px;height:auto;display:inline-block" loading="lazy" decoding="async">'
            '</div></div>')

def city_base(j):
    c = city_name(j)
    import data
    for pat, slug, canon in data.CITY_SLUGS:
        if re.search(pat, c):
            return canon
    return c

AREA_SLUG = {}

def city_of(j):
    c = city_name(j)
    import data
    for pat, slug, canon in data.CITY_SLUGS:
        if re.search(pat, c):
            c = canon
            break
    if "قبض يومي" in str(j.get("المنطقة") or ""):
        c = c + " - قبض يومي"
    return c

def age_range(j):
    """يستخرج حدود السن من النص الحر في الشيت (زي: من18ل50 / 16_45). None لو مفيش حدود."""
    t = str(j.get("السن") or "")
    nums = [int(x) for x in re.findall(r"\d+", t)]
    nums = [n for n in nums if 10 <= n <= 80]
    if len(nums) >= 2:
        lo, hi = nums[0], nums[1]
        if lo < hi:
            return lo, hi
    return None

def form_limits_text(j):
    """نص حدود الوظيفة للفورم (الفئة + السن) من بيانات الشيت الحقيقية؛ '' لو مفيش أي حد."""
    parts = []
    cat = (j.get("الفئة") or "").strip()
    if cat:
        parts.append(f"{cat} فقط")
    ar = age_range(j)
    if ar:
        parts.append(f"من {ar[0]} لـ {ar[1]} سنة")
    return " • ".join(parts)

def salary_line(j):
    p = pays(j)
    if p: return " | ".join(f"{t}: {v}" for t, v in p)
    return j.get("المرتب") or ""

_AR_DIGITS = "٠١٢٣٤٥٦٧٨٩"
_NUM_RE = re.compile(r"\d[\d.,]*")
_UNIT_RE = re.compile(r"\s*(?:ج\s*\.?\s*م\s*\.?|جنيه)\b")

def fmt_sal(s):
    """وحّد شكل المرتب: '10,000 ج' — أرقام إنجليزية + فاصلة آلاف + 'ج'.
    القيمة والمعنى زي ما هما؛ بس الشكل بيتوحّد. الوصف اللي بعد المرتب
    ('بالحافز'، 'يوميًا'، 'ع 30 يوم'...) بيفضل زي ما هو."""
    s = str(s or "").strip()
    if not s:
        return s
    s = s.replace(" في الشهر", "")
    s = "".join(str(_AR_DIGITS.index(c)) if c in _AR_DIGITS else c for c in s)
    def fmt_num(m):
        raw = m.group(0).replace(",", "").replace(".", "")
        try:
            return f"{int(raw):,}"
        except ValueError:
            return m.group(0)
    s = _NUM_RE.sub(fmt_num, s)
    s = _UNIT_RE.sub(" ج", s)
    m = re.search(r"\d[\d,]*", s)
    if m and "ج" not in s:
        s = s[:m.end()] + " ج " + s[m.end():]
    return re.sub(r"\s+", " ", s).strip()

_DAILY_AMOUNT_RE = re.compile(r"اليومية\s*([0-9\u0660-\u0669][0-9\u0660-\u0669.,]*)")
_SALARY_BREAKDOWN_RE = re.compile(
    r"\(\s*([0-9٠-٩][0-9٠-٩.,]*)\s*\+\s*([0-9٠-٩][0-9٠-٩.,]*)\s*\)"
)

def fmt_hero_sal(value):
    """Format the stated total from a parenthesized salary breakdown for the detail hero."""
    s = str(value or "")
    breakdown = _SALARY_BREAKDOWN_RE.search(s)
    if not breakdown:
        return fmt_sal(s)

    def amount(raw):
        digits = "".join(str(_AR_DIGITS.index(c)) if c in _AR_DIGITS else c for c in raw)
        return int(digits.replace(",", "").replace(".", ""))

    total = amount(breakdown.group(1)) + amount(breakdown.group(2))
    normalized = "".join(str(_AR_DIGITS.index(c)) if c in _AR_DIGITS else c for c in s)
    stated_total = re.match(r"\s*[0-9][0-9.,]*", normalized)
    if stated_total:
        normalized = normalized[:stated_total.start()] + str(total) + normalized[stated_total.end():]
    else:
        normalized = str(total) + " " + normalized
    return fmt_sal(normalized)

def best_salary_num(j):
    n = pay_score(j)
    return int(n) if n else 0

_DAY_WORD_RE = re.compile(r"يومي|يومية|اليومية")

def salary_schema(j):
    """(قيمة، وحدة) لقيمة baseSalary في الـschema. القيمة لازم تطابق الوحدة:
    الوظيفة اللي قبضها يومي بتطلع أجرها اليومي الحقيقي بـDAY، والشهرية بتطلع
    الشهري بـMONTH. pay_score بتحوّل اليومي لشهري عشان الترتيب بس، ومينفعش
    الرقم ده يطلع في الـschema على إنه أجر يومي.
    مفيش رقم مطابق للوحدة => (0, "") وبنسيب baseSalary برّه بدل ما نبعت رقم غلط."""
    cands = []
    for s in [j.get("المرتب", ""), j.get("مرتب 30 يوم", ""), j.get("مرتب 26 يوم", "")]:
        n = num_of(s)
        if n:
            cands.append((n, bool(_DAY_WORD_RE.search(str(s)))))
    for sh in parse_shifts(j.get("الورديات") or ""):
        for s in (sh["p30"], sh["p26"]):
            n = num_of(s)
            if n:
                cands.append((n, bool(_DAY_WORD_RE.search(str(s)))))
    if is_daily(j):
        day = [n for n, isday in cands if isday]
        return (int(day[0]), "DAY") if day else (0, "")
    month = [n for n, isday in cands if not isday]
    return (int(max(month)), "MONTH") if month else (0, "")

def iso_day(value):
    d = parse_day(value)
    return d.isoformat() if d else ""

def tags_html(j):
    """شارات الكارت. دي نسخة البناء (fallback لو الجافاسكريبت مقفول) —
    badges.js بيعيد حسابها بتاريخ يوم فتح الصفحة ويظبط الترتيب."""
    t = []
    if is_daily(j): t.append('<span class="tag daily">💵 قبض يومي</span>')
    if is_urgent(j): t.append('<span class="tag hot">🔥 الأكثر تقديمًا</span>')
    return '<div class="tags">' + "".join(t) + '</div>' if t else ""

def corner_html(j):
    """شارة «جديد» / «تم التعديل» في ركن الكارت فوق خالص (أول سطر مع اسم المصنع)."""
    if is_new(j, TODAY):
        return '<span class="tag new">✨ جديد</span>'
    if is_edited(j, TODAY):
        return '<span class="tag edited">✏️ تم التعديل</span>'
    return ""

def benefit_chips(j):
    """شيبس المزايا على كارت الوظيفة — بس من بيانات الشيت الحقيقية لكل مصنع.
    سكن: يظهر بس لو قيمة (السكن) إيجابية (مش 'بدون سكن' / 'غير متوفر').
    مواصلات: يظهر بس لو فيه قيمة في (المواصلات) — كل القيم الحالية مواصلات
    داخلية من السكن للمصنع، فالاسم 'مواصلات داخلية'.
    وجبة: تظهر بس لو قيمة (وجبة) إيجابية (مش 'غير متوفر').
    التأمينات: متعمد مش بتظهر — 39 من 42 وظيفة مفيهاش أي بيانات تأمين في
    الشيت، والـ 3 اللي فيهم مكتوب 'من تالت شهر' / 'بعد 3 شهور' (يعني تأمين
    مؤجل مش ميزة حالية)، فمفيش شريحة تأمين حقيقية نقدر نعرضها."""
    chips = []
    house = (j.get("السكن") or "").strip()
    if house and not re.search(r"بدون|غير متوفر|غير متاح", house):
        chips.append('<span class="bchip">🏠 سكن</span>')
    trans = (j.get("المواصلات") or "").strip()
    if trans and not re.search(r"لا يوجد|بدون|غير متوفر|غير متاح", trans):
        chips.append('<span class="bchip">🚌 مواصلات داخلية</span>')
    meal = (j.get("وجبة") or "").strip()
    if meal and not re.search(r"غير متوفر", meal):
        chips.append('<span class="bchip">🍽️ وجبة</span>')
    return '<div class="benefits">' + "".join(chips) + '</div>' if chips else ""

def wa_apply_link(j, shifts_line=None):
    """لينك واتساب جاهز برسالة فيها بيانات الوظيفة (الفورم يكمّل الاسم والسن والرقم)."""
    lines = ["السلام عليكم، عايز أقدم على الوظيفة دي:",
             "📍 *المكان:* " + j.get("المنطقة", ""),
             "🏭 *المصنع:* " + jtitle(j)]
    sal = salary_line(j).replace(" في الشهر", "")
    if sal: lines.append("💰 *المرتب:* " + sal)
    import urllib.parse
    return "https://wa.me/" + PHONE + "?text=" + urllib.parse.quote("\n".join(lines))

def splash_html(prefix):
    return ("""
<style>
#jg-splash{position:fixed;inset:0;z-index:99999;background:#0E5A40;display:flex;align-items:center;justify-content:center;transition:opacity .25s ease}
#jg-splash .in{display:flex;flex-direction:column;align-items:center;gap:14px;padding:24px;text-align:center}
#jg-splash .logo{width:104px;height:104px;display:block;border-radius:24px;box-shadow:0 10px 30px rgba(0,0,0,.28)}
#jg-splash .ring{width:44px;height:44px;border-radius:50%;border:4px solid rgba(255,255,255,.25);border-top-color:#fff;animation:jgspin .8s linear infinite}
@keyframes jgspin{to{transform:rotate(360deg)}}
#jg-splash .txt{color:#fff;font:700 18px/1.4 Tajawal,Tahoma,Arial,sans-serif}
#jg-splash .pct{color:#fff;font:800 22px/1 Tajawal,Tahoma,Arial,sans-serif;letter-spacing:.5px}
#jg-splash .bar{width:180px;height:6px;border-radius:99px;background:rgba(255,255,255,.22);overflow:hidden}
#jg-splash .bar i{display:block;height:100%;width:0;background:#fff;border-radius:99px;transition:width .2s ease}
@media (max-width:420px){#jg-splash .logo{width:92px;height:92px}#jg-splash .txt{font-size:16px}}
</style>
<div id="jg-splash" role="status" aria-live="polite">
<div class="in">
<img class="logo" src="__PREFIX__icon-512.png" alt="" width="104" height="104">
<div class="ring"></div>
<div class="txt">&#1580;&#1575;&#1585;&#1610; &#1575;&#1604;&#1578;&#1581;&#1605;&#1610;&#1604;...</div>
<div class="pct"><span id="jg-pct">0</span>%</div>
<div class="bar"><i id="jg-bar"></i></div>
</div>
</div>

""").replace("__PREFIX__", prefix)


def splash_script():
    return r"""<script>
(function(){
var el=document.getElementById('jg-splash');if(!el)return;
var num=document.getElementById('jg-pct'),bar=document.getElementById('jg-bar');
var exp=1,got={},finished=false;
function refresh(){var n=Object.keys(got).length;if(n>exp)exp=n;var p=Math.min(99,Math.round(n/exp*100));num.textContent=p;bar.style.width=p+'%'}
function add(u){if(finished||got[u])return;got[u]=1;refresh()}
function count(){exp=1+document.querySelectorAll('script[src],link[rel=stylesheet],link[rel=preload][as=font],img[src]').length;refresh()}
add(location.href);
try{new PerformanceObserver(function(l){l.getEntries().forEach(function(e){var t=e.initiatorType;if(t==='script'||t==='link'||t==='css'||t==='img'||t==='other'||/\.(js|css|woff2|png)(\?|$)/.test(e.name))add(e.name)})}).observe({type:'resource',buffered:true})}catch(e){}
document.addEventListener('DOMContentLoaded',count);
function hide(){if(finished)return;finished=true;num.textContent=100;bar.style.width='100%';el.style.opacity='0';setTimeout(function(){if(el.parentNode)el.parentNode.removeChild(el)},260)}
if(document.readyState==='complete')hide();else window.addEventListener('load',hide);
setTimeout(hide,9000);
})();
</script>"""


def layout(title, desc, body, prefix, variant, canonical, json_ld=None, noindex=False, og_title=None, page_cls="", share_main=False):
    name = SITE_NAME_CC if variant == "cc" else SITE_NAME
    if variant == "cc":
        for ph in ["+"+PHONE,PHONE,"0"+PHONE[2:]]:
            body=body.replace(ph,"")
    font_link = f'<link rel="preload" href="{prefix}fonts/tajawal-700.woff2" as="font" type="font/woff2" crossorigin>' if DASH_CONFIG.get('font_family','Tajawal')=='Tajawal' else f'<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family={esc(DASH_CONFIG.get("font_family","Tajawal"))}:wght@600;700;800;900&display=swap">'
    share_script = f'<script src="{prefix}sharing.js?v=20261129f" defer></script>' if 'data-share-tools' in body else ''
    legacy_script = f'<script src="{prefix}legacy.js" defer></script>' if page_cls=='pg-home' else ''
    robots = '<meta name="robots" content="noindex,nofollow">' if noindex else ""
    preview_image = ""
    share_title, share_desc = og_title or title, desc
    if page_cls == "pg-home" or share_main:
        share_title = "بوابة الوظائف"
        share_desc = "شوف الوظايف المتاحة وقدّم من الموقع"
        image_url = SITE_BASE + "jobs-preview-worker-compact-20261121.jpg"
        preview_image = f'''
<meta property="og:image" content="{esc(image_url)}">
<meta property="og:image:secure_url" content="{esc(image_url)}">
<meta property="og:image:type" content="image/jpeg">
<meta property="og:image:width" content="280">
<meta property="og:image:height" content="280">
<meta property="og:image:alt" content="عمال على خط تعبئة برطمانات، من صورة الإعلان">'''
    ld = f'<script type="application/ld+json">{json.dumps(json_ld, ensure_ascii=False)}</script>' if json_ld else ""
    vc = ('<script>window.__JG_BUILD="' + BUILD_STAMP + '";(function(){try{fetch("' + prefix + 'version.json?t="+Date.now(),{cache:"no-store"}).then(function(r){return r.json()}).then(function(j){if(j&&j.v&&j.v!==window.__JG_BUILD){var k="jgv_"+j.v;if(!sessionStorage.getItem(k)){sessionStorage.setItem(k,"1");location.reload()}}}).catch(function(){})}catch(e){}})();</script>')
    return f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<script>window.addEventListener("beforeinstallprompt",function(e){{e.preventDefault();window.__jgInstallPrompt=e}});</script>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
{robots}
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:title" content="{esc(share_title)}">
<meta property="og:description" content="{esc(share_desc)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:locale" content="ar_EG">
<meta property="og:site_name" content="{esc(name)}">{preview_image}
<meta name="theme-color" content="#e9eef7">
<link rel="manifest" href="{prefix}manifest.json">
{font_link}
<link rel="stylesheet" href="{prefix}style.css?v=20261228a">
<link rel="stylesheet" href="{prefix}menu.css?v=20261219a">
<style>.job .benefits,.job .tags{{display:inline-flex!important;flex-wrap:wrap!important;gap:4px!important;margin:0!important;vertical-align:middle}}.job .tags{{margin-inline-start:4px!important}}</style>
<link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='.9em' font-size='90'>🏭</text></svg>">
{ld}
</head>
<body class="{page_cls}" data-variant="{variant}" data-prefix="{prefix}">
{splash_html(prefix)}
{vc}
{configured(body)}
<script>window.JG_CONFIG={json.dumps(({k:v for k,v in DASH_CONFIG.items() if k not in ['whatsapp','followup_template','consent_text','save_failure']} if variant=='cc' else {k:v for k,v in DASH_CONFIG.items() if k not in ['consent_text','save_failure']}),ensure_ascii=False).replace(chr(60),chr(92)+'u003c')};</script>
<script src="{prefix}app.js?v=20261231b" defer></script>
{share_script}
{legacy_script}
<script src="{prefix}pwa.js?v=20261219a" defer></script>
<script src="{prefix}badges.js?v=20261204c" defer></script>
{splash_script()}
</body>
</html>"""

def header(prefix, variant):
    name = SITE_NAME_CC if variant == "cc" else SITE_NAME
    home = prefix + "index.html"
    drawer_links = ""
    if variant != "cc":
        import urllib.parse
        question = urllib.parse.quote(DASH_CONFIG.get("question_template","السلام عليكم، عندي استفسار بخصوص الوظايف").replace("{company}",DASH_CONFIG.get("company_name","")))
        drawer_links = f"""<a class="d-link contact-button" href="{prefix}cc-jobs/"><svg class="contact-logo" width="26" height="26" viewBox="0 0 32 32" aria-hidden="true"><path fill="currentColor" d="M16 4a10 10 0 0 0-10 10v2h3v-2a7 7 0 0 1 14 0v2h3v-2A10 10 0 0 0 16 4Z"/><path fill="currentColor" d="M4 15h6v9H7a3 3 0 0 1-3-3v-6Z"/><path fill="currentColor" d="M22 15h6v6a3 3 0 0 1-3 3h-3v-9Z"/><path fill="currentColor" d="M26 21v2a4 4 0 0 1-4 4h-3v-2h3a2 2 0 0 0 2-2v-2Z"/><circle fill="currentColor" cx="16.5" cy="26" r="2.2"/></svg><span>كول سنتر تسويق وظائف<small class="menu-apply-hint">(دوس هنا للتفاصيل وطرق التقديم)</small></span></a><div class="d-sep"></div>
<a class="d-link d-whatsapp contact-button" href="https://wa.me/{PHONE}?text={question}" rel="nofollow"><svg class="contact-logo" width="26" height="26" viewBox="0 0 32 32" aria-hidden="true"><path fill="currentColor" d="M16 2a14 14 0 0 0-12 21L2 30l7-2A14 14 0 1 0 16 2Z"/><path fill="#0A4532" d="m10 8 3 5-2 2c2 3 3 4 6 5l2-2 5 3c-1 4-4 4-7 3-6-2-10-6-11-11 0-3 1-4 4-5Z"/></svg><span>واتساب للتواصل</span></a>
<a class="d-link contact-button" href="https://www.facebook.com/share/1Kba7Asbx9/" target="_blank" rel="noopener"><svg class="contact-logo" width="26" height="26" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="8" fill="currentColor"/><path fill="#0A4532" d="M18 29V18h4l1-5h-5v-2c0-2 1-3 3-3h2V4h-4c-5 0-7 3-7 7v2H9v5h3v11Z"/></svg><span>تابعنا على فيسبوك</span></a><div class="d-sep"></div>
<section class="public-admin-links" aria-label="الإدارة"><div class="menu-heading">الإدارة، دخول بكلمة السر</div>
<a class="d-link" href="{prefix}stats.html">📊 الإحصائيات 🔒</a>
<a class="d-link" href="{prefix}admin.html">⚙️ لوحة الإدارة 🔒</a></section>
"""
    return f"""<header class="top"><div class="wrap">
<div class="logo">🏭</div>
<h1 class="brand"><a href="{home}">{esc(name)}</a></h1>
<button class="menu-btn" id="menuBtn" type="button" aria-label="القايمة">☰</button>
</div></header>
<div class="scrim" id="scrim"></div>
<nav class="drawer" id="drawer" aria-label="القايمة">
<div class="d-head"><span>🏭 {esc(name)}</span><button type="button" id="drawerClose" aria-label="قفل">✕</button></div>
{f'<a class="d-link" href="{home}">🏠 الوظائف</a>' if variant != 'cc' else (f'<a class="d-link" href="{home}">🏠 الرئيسية</a>' if prefix else '')}{drawer_links}
<button type="button" class="drawer-grab-close" id="drawerGrabClose" aria-label="قفل">✕</button>
<div class="drawer-grab" id="drawerGrab" aria-hidden="true"><span></span></div>
</nav>"""

def intro_strip():
    return '<section class="intro-strip" aria-label="عن الوظايف"><strong>عمال تعبئة وتغليف وفرز</strong><span>قدّم من الموبايل في دقايق</span><small>✅ التقديم من غير أي رسوم مقدما</small></section>'

def steps_strip():
    return """<div class="wrap"><div class="steps">
<div class="step"><span class="n">1</span>اختار<b>منطقتك</b></div>
<div class="step"><span class="n">2</span>اختار<b>الوظيفة</b></div>
<div class="step"><span class="n">3</span>دوس<b>قدّم 💬</b></div>
</div></div>"""

def card_hours_label(j):
    """Use the same available shifts as the salary summary, not a stale legacy label."""
    shifts = parse_shifts(j.get("الورديات") or "")
    available = [sh for sh in shifts if not sh["done"]] or shifts
    labels = []
    for raw in ([sh["h"] for sh in available] if available else [j.get("الشفت") or ""]):
        raw = str(raw).strip()
        match = re.match(r"^([0-9٠-٩]{1,2})\s*ساع(?:ة|ه|ات)", raw)
        label = (match.group(1) + (" ساعات" if 3 <= int(match.group(1)) <= 10 else " ساعة")) if match else raw
        if label and label not in labels:
            labels.append(label)
    return " أو ".join(labels)

def has_monthly_amount(j):
    """الوظيفة اللي ليها مرتب شهري مكتوب (30/26 يوم أو «في الشهر») — اللابل يبقى «في الشهر» مش «اليومية»."""
    if j.get("مرتب 30 يوم") or j.get("مرتب 26 يوم"):
        return True
    return bool(re.search(r"في الشهر|شهري", str(j.get("المرتب") or "")))

def card_salary_html(j):
    """Shift-only records are valid salary sources, including just one shift."""
    shifts = parse_shifts(j.get("الورديات") or "")
    available = [sh for sh in shifts if not sh["done"]] or shifts
    if len(shifts) > 1:
        amounts = [num_of(re.sub(r"(?<=\d)[.,](?=\d{3}(?:\D|$))", "", sh[field]))
                   for sh in available for field in ["p30", "p26"] if num_of(sh[field])]
        if amounts:
            return '<div class="sal"><b>لحد '+f'{max(amounts):,.0f}'+' ج في الشهر</b></div>'
    p = pays(j)
    # قبض يومي + شهري مكتوب: الكارت من بره يعرض الاتنين (شهري ويومية)
    if is_daily(j) and p and "يوم" in str(j.get("المرتب") or ""):
        raw = str(j.get("المرتب") or "")
        daily = _DAILY_AMOUNT_RE.search(raw)
        alt = fmt_sal(daily.group(1)) if daily else fmt_sal(raw)
        return ('<div class="sal"><b>'+esc(fmt_sal(p[0][1]))+'</b><small>في الشهر</small>'
            '<small>أو '+esc(alt)+' اليومية</small></div>')
    main = p[0][1] if p else (j.get("المرتب") or "")
    alt = p[1][1] if len(p) > 1 else ""
    label = "في الشهر" if (not is_daily(j) or has_monthly_amount(j)) else "اليومية"
    # Fill the missing exterior amount from the structured shift, not a made-up value.
    if not main and len(available) == 1:
        sh = available[0]
        main = sh["p30"] or sh["p26"]
        alt = sh["p26"] if sh["p30"] else ""
        label = "30 يوم عمل" if sh["p30"] else "26 يوم عمل"
    if not main:
        return ""
    result = '<div class="sal"><b>'+esc(fmt_hero_sal(main))+'</b>'
    result += '<small>'+esc(label)+'</small>'
    if alt:
        result += '<small>أو '+esc(fmt_sal(alt))+' (26 يوم + 4 إجازة)</small>'
    return result+'</div>'

def jtitle(j):
    """اسم الوظيفة اللي بيتعرض للعامل — بيتزوّد عليه فرق لو الاسم متكرر في نفس المنطقة."""
    return j.get("__title") or j.get("المصنع") or ""

def dup_qualifier(j, same):
    """أول حاجة بتفرّق الوظيفة عن اللي شبهها: الفئة، بعدها نظام القبض، بعدها السكن، بعدها الوردية."""
    others = [o for o in same if o is not j]
    cat = (j.get("الفئة") or "").strip()
    if cat and all(cat != (o.get("الفئة") or "").strip() for o in others):
        return cat
    pay = "قبض يومي" if is_daily(j) else "قبض شهري"
    if all(pay != ("قبض يومي" if is_daily(o) else "قبض شهري") for o in others):
        return pay
    house = (j.get("السكن") or "").strip()
    if house and all(house != (o.get("السكن") or "").strip() for o in others):
        if house.startswith("متوفر"):
            return "سكن متوفر"
        if house.startswith("غير"):
            return "بدون سكن"
        return house
    hours = card_hours_label(j)
    if hours and all(hours != card_hours_label(o) for o in others):
        return hours
    return ""

def mark_duplicate_titles(js):
    """لو نفس اسم المصنع متكرر في نفس المنطقة، زوّد فرق بسيط في العنوان عشان العامل يفرّق الكروت."""
    by_name = {}
    for j in js:
        by_name.setdefault((j.get("المصنع") or "").strip(), []).append(j)
    for name, same in by_name.items():
        for j in same:
            j.pop("__title", None)
        if len(same) < 2 or not name:
            continue
        for j in same:
            q = dup_qualifier(j, same)
            if q:
                j["__title"] = f"{name} - {q}"
            else:
                print("تحذير: وظيفتين بنفس الاسم ونفس البيانات:", name)

def job_card(j, prefix):
    sal_html = card_salary_html(j)
    hours = card_hours_label(j)
    url = f"{prefix}jobs/{j.get('__jid') or job_id(j)}/"
    cat = "b" if ("بنات" in j.get("الفئة","") and "شباب" in j.get("الفئة","")) else ("g" if "بنات" in j.get("الفئة","") else "m")
    pay = "d" if is_daily(j) else "m"
    if is_done(j):
        return f"""<div class="job done" data-cat="{cat}" data-pay="{pay}" data-area="{AREA_SLUG.get(id(j)) or city_slug(city_of(j))}">
<div class="ttl badge-slot"><div class="job-title"><h3>{esc(jtitle(j))}</h3></div>{corner_html(j)}</div>
<div class="meta"><span>📍 {esc(city_base(j))}</span><span>👥 {esc(j.get('الفئة'))}</span></div>
{f'<div class="card-hours">الوردية: {esc(hours)}</div>' if hours else ''}
{sal_html}
{benefit_chips(j)}
<div class="done-badge">✅ مكتملة دلوقتي — التقديم عليها اتقفل</div>
{office_mark_html(j)}
</div>"""
    return f"""<a class="job" data-cat="{cat}" data-pay="{pay}" data-area="{AREA_SLUG.get(id(j)) or city_slug(city_of(j))}" data-added="{iso_day(j.get('تاريخ الإضافة'))}" data-edited="{iso_day(j.get('آخر تعديل'))}" href="{url}">
<div class="ttl badge-slot"><div class="job-title"><h3>{esc(jtitle(j))}</h3></div>{corner_html(j)}</div>
<div class="meta"><span>📍 {esc(city_base(j))}</span><span>👥 {esc(j.get('الفئة'))}</span></div>
{f'<div class="card-hours">الوردية: {esc(hours)}</div>' if hours else ''}
{sal_html}
{benefit_chips(j)}
{tags_html(j)}
<div class="apply-hint">💬 دوس هنا تشوف التفاصيل وتقدّم <span class="chev">‹</span></div>
{office_mark_html(j)}
</a>"""

def bottom_bar(prefix, variant, job=None):
    if variant == "cc":
        return ""  # Header and breadcrumbs already provide home navigation.
    if job is not None:
        if is_done(job):
            return ""
        if APPLY_FLOW_PAGE and variant == "main":
            return f"""<nav class="bottombar"><a class="btn wa" href="{prefix}jobs/{job.get("__jid") or job_id(job)}/apply/">💬 قدّم دلوقتي</a></nav>"""
        return f"""<nav class="bottombar"><a class="btn wa" href="#apply">💬 قدّم دلوقتي</a></nav>"""
    return ""  # General WhatsApp questions now live in the compact menu item.

def footer():
    d = TODAY.strftime("%Y-%m-%d")
    return f"""<footer class="foot"><div>🏭 {esc(SITE_NAME)}</div>
<div class="livenote">بنضيف وظايف جديدة باستمرار</div></footer>"""

def segpay_filter():
    return """<div class="wrap"><div class="segpay-h">💳 اختار نظام القبض عشان تشوف الوظائف</div><div class="seg segpay" id="segpay">
<button type="button" data-pay="m">🗓️ قبض شهري<span class="tap-hint">دوس هنا ⬇</span></button>
<button type="button" data-pay="d">💵 متاح قبض يومي<span class="tap-hint">دوس هنا ⬇</span></button>
</div><div class="segpay-list-h" id="segpayListH" hidden></div></div>"""

def seg_filter():
    return """<div class="wrap"><div class="seg" id="seg">
<button type="button" data-cat="all" class="on">👥 الكل</button>
<button type="button" data-cat="m">👨 شباب</button>
<button type="button" data-cat="g">👩 بنات</button>
</div></div>"""

SECURITY_AREA = "الأمن والحراسة"
AREA_ICON = {SECURITY_AREA: "🛡️"}

def area_icon(c):
    return AREA_ICON.get(c, "🏭")

def security_card(j, prefix):
    import html as _h
    url = f"{prefix}jobs/{j.get('__jid') or job_id(j)}/"
    badges = [x.strip() for x in str(j.get("شارات") or public_notes(j.get("ملاحظات"))).split("·") if x.strip()]
    badge_html = "".join(f'<span class="tag">{esc(x)}</span>' for x in badges)
    chips = []
    lines = []
    for key, icon in (("السكن", "🏠"), ("المواصلات", "🚌"), ("وجبة", "🍽️")):
        v = str(j.get(key) or "").strip()
        if not v:
            continue
        head, _, rest = v.partition("|")
        chips.append(f'<span class="bchip">{icon} {esc(head.strip())}</span>')
        if rest.strip():
            lines.append(f"المواصلات: {rest.strip()}")
    for part in str(j.get("طبيعة العمل") or "").split("·"):
        if part.strip():
            lines.append(part.strip())
    if str(j.get("السن") or "").strip():
        lines.append("السن: " + str(j.get("السن")).strip())
    req = str(j.get("المؤهل") or "").strip()
    lines_html = "".join(f'<div class="card-hours">{esc(x)}</div>' for x in lines)
    sal = str(j.get("المرتب") or "").strip()
    sal_sub = str(j.get("تفاصيل المرتب") or "").strip()
    hours = str(j.get("الشفت") or "").strip()
    return f"""<a class="job" data-cat="m" data-pay="m" data-area="{AREA_SLUG.get(id(j)) or city_slug(city_of(j))}" href="{url}">
<div class="ttl badge-slot"><div class="job-title"><h3>{esc(jtitle(j))}</h3></div>{corner_html(j)}</div>
<div class="meta"><span>📍 {esc(SECURITY_AREA)}</span><span>👥 {esc(j.get('الفئة'))}</span>{badge_html}</div>
{f'<div class="card-hours">الوردية: {esc(hours)}</div>' if hours else ''}
<div class="sal"><b>{esc(sal)}</b><small>{esc(sal_sub)}</small></div>
<div class="benefits">{"".join(chips)}</div>
{lines_html}
{f'<div class="card-hours" style="color:#0E5A40;font-weight:700">المطلوب: {esc(req)}</div>' if req else ''}
<div class="apply-hint">💬 دوس هنا تشوف التفاصيل وتقدّم <span class="chev">‹</span></div>
{office_mark_html(j)}
</a>"""

def area_title_html(c):
    if " - " in c:
        main, sub = c.split(" - ", 1)
        return f'<h3>{esc(main)}</h3><span class="dailysub">💵 {esc(sub)}</span>'
    return f'<h3>{esc(c)}</h3>'

def sharing_tools(js, variant, title, sharepath=None):
    records=[]
    for j in js:
        jid=j.get("__jid") or job_id(j)
        t=ad_text(j,jid)
        if variant=="cc":
            t=t.replace(SITE_BASE+"jobs/",SITE_BASE+"cc/jobs/")
            t=t.replace(PHONE,"").replace("+"+PHONE,"")
        cat = "b" if ("بنات" in j.get("الفئة","") and "شباب" in j.get("الفئة","")) else ("g" if "بنات" in j.get("الفئة","") else "m")
        pay = "d" if is_daily(j) else "m"
        records.append({"name":jtitle(j) or "وظيفة", "text":t, "g":cat, "p":pay})
    payload=esc(json.dumps(records,ensure_ascii=False))
    sharepath=sharepath or (("jobs/"+(js[0].get("__jid") or job_id(js[0]))+"/") if len(js)==1 else ("regions/"+city_slug(city_of(js[0]))+"/"))
    sharelink=SITE_BASE+("cc/" if variant=="cc" else "")+sharepath
    count=len(js)
    unit='الوظيفة' if count==1 else 'الإعلانات'
    scope='الوظيفة' if count==1 else ('المنطقة' if sharepath and sharepath.startswith('regions/') else 'الصفحة')
    return f'<details class="share-tools share-prominent" data-share-tools data-link="{esc(sharelink)}" data-title="{esc(title)}" data-records="{payload}" aria-label="النسخ والمشاركة"><summary><span class="share-symbol" aria-hidden="true">⧉</span><span>انسخ وشارك من هنا</span><span class="share-chevron" aria-hidden="true">⌄</span></summary><p class="share-intro">{count} إعلان جاهز للنشر. اختار اللي محتاجه:</p><div class="share-grid"><button type="button" data-share="link"><b>نسخ رابط {scope}</b><small>ابعت اللينك لأي حد</small></button><button type="button" data-share="text"><b>نسخ {unit} كنص</b><small>جاهز للواتساب والجروبات</small></button><button type="button" data-share="image"><b>تجهيز {unit} كصور</b><small>صورة مستقلة لكل وظيفة</small></button><button type="button" data-share="share"><b>مشاركة {unit}</b><small>اختار التطبيق بنفسك</small></button></div><p class="share-help">للصور: دوس تجهيز، وبعدها احفظ الصورة اللي محتاجها.</p><p id="shareStatus" role="status"></p><div id="shareGallery"></div></details>'


def build_variant(jobs_open, variant, jobs_done=None):
    """يبني نسخة كاملة (رئيسية أو كول سنتر) داخل OUT أو OUT/cc — المكتملة تظهر باهتة في آخر صفحة المنطقة بس"""
    jobs_done = jobs_done or []
    root = OUT if variant == "main" else os.path.join(OUT, "cc")
    noindex = (variant == "cc")
    os.makedirs(root, exist_ok=True)
    src_css = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "site", "style.css")
    if os.path.abspath(root)!=os.path.abspath(OUT):shutil.copy(os.path.join(OUT,"style.css"),os.path.join(root,"style.css"))
    if root != OUT: shutil.copy(os.path.join(OUT, "app.js"), os.path.join(root, "app.js"))
    if root != OUT: shutil.copy(os.path.join(OUT,"menu.css"),os.path.join(root,"menu.css"))
    shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","site","sharing.js"),os.path.join(root,"sharing.js"))
    shutil.copytree(os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","site","fonts"),os.path.join(root,"fonts"),dirs_exist_ok=True)
    for asset in ["pwa.js","badges.js","sw.js","icon-192.png","icon-512.png"]:
        origin=(os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","cc-"+asset) if variant=="cc" and asset.startswith("icon-") else os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","site",asset)) if asset!="sw.js" else os.path.join(OUT,"sw.js")
        dest=os.path.join(root,asset)
        if os.path.abspath(origin)!=os.path.abspath(dest):shutil.copy(origin,dest)
    manifest={"id":"/jobs/apps/cc" if variant=="cc" else "/jobs/apps/main","lang":"ar","dir":"rtl","name":SITE_NAME_CC if variant=="cc" else SITE_NAME,"short_name":"Job Gate CC" if variant=="cc" else "Job Gate","start_url":"./index.html?app="+("cc" if variant=="cc" else "main"),"scope":"./","display":"standalone","background_color":"#0E5A40","theme_color":"#e9eef7","icons":[{"src":"icon-192.png","sizes":"192x192","type":"image/png"},{"src":"icon-512.png","sizes":"512x512","type":"image/png"}]}
    with open(os.path.join(root,"manifest.json"),"w",encoding="utf-8") as mf:json.dump(manifest,mf,ensure_ascii=False)
    order, groups = group_by_city(jobs_open)
    order_all, groups_all = group_by_city(jobs_open + jobs_done)
    AREA_SLUG.clear()
    for _c in order_all:
        for _j in groups_all[_c]:
            AREA_SLUG[id(_j)] = city_slug(_c)
    for c in order:
        mark_duplicate_titles(groups[c])
        if c in groups_all: mark_duplicate_titles(groups_all[c])
    n_open = len(jobs_open)

    # ---------- index ----------
    prefix = ""
    areas_html = ""
    for c in order:
        js = groups[c]
        slug = city_slug(c)
        nums = [best_salary_num(x) for x in js if best_salary_num(x)]
        pay_hint = f"لحد {max(nums):,} ج" if nums else ""
        areas_html += f"""<a class="area-card" href="regions/{slug}/">
<span class="go">‹</span>
<span class="ic">{area_icon(c)}</span>
{area_title_html(c)}
<span class="cnt">{len(js)} وظيفة مفتوحة</span>
{f'<span class="pay">💰 {pay_hint}</span>' if pay_hint else ''}
</a>"""
    body = header("", variant)
    body += intro_strip()
    body += steps_strip()
    body += f"""<div class="wrap"><div class="sec"><h2>📍 اختار منطقتك</h2><span class="ln"></span></div>
<p class="avail-line"><i class="dot-live" aria-hidden="true"></i><b>{n_open}</b> وظيفة متاحة حاليا <span class="dot-sep">•</span> <b class="n-done">{len(jobs_done)}</b> مكتملة</p></div>
<div class="wrap"><div class="areas">{areas_html}</div></div>"""
    body += footer()
    body += bottom_bar("", variant)
    desc = f"وظائف مصانع تعبئة وتغليف للشباب والبنات في {' و'.join(order[:4])}. مرتبات وورديات واضحة، والتقديم واتساب واستلام الشغل نفس اليوم."
    html_doc = layout(f"وظائف مصانع تعبئة وتغليف في {' و'.join(order[:3])}", desc, body, "", variant, SITE_BASE, noindex=noindex, page_cls="pg-home")
    with open(os.path.join(root, "index.html"), "w", encoding="utf-8") as f:
        f.write(html_doc)

    # ---------- region pages ----------
    for c in order:
        js = sort_jobs(groups[c])
        slug = city_slug(c)
        rdir = os.path.join(root, "regions", slug)
        os.makedirs(rdir, exist_ok=True)
        cards = "".join((security_card(j, "../../") if c == SECURITY_AREA and not is_done(j) else job_card(j, "../../")) for j in sort_jobs(groups_all.get(c, [])))
        region_done = sum(1 for j in groups_all.get(c, []) if is_done(j))
        body = header("../../", variant)
        body += f"""<div class="wrap"><a class="bc2" href="../../index.html">→ رجوع للرئيسية</a></div>
<div class="wrap"><div class="sec"><h1>{area_icon(c)} وظائف {esc(c) if c==SECURITY_AREA else "مصانع في "+esc(c)}</h1><span class="ln"></span></div>
<p class="avail-line"><i class="dot-live" aria-hidden="true"></i><b>{len(js)}</b> وظيفة متاحة حاليا <span class="dot-sep">•</span> <b class="n-done">{region_done}</b> مكتملة</p></div>
<div class="wrap">{sharing_tools(js,variant,c,"regions/"+slug+"/")}</div>
{seg_filter()}
{segpay_filter() if slug == "10th-ramadan" else ""}
<div class="wrap"><div class="jobs" id="jobs">{cards}</div></div>
<div class="scrollhint"><span>دي كل وظايف {esc(c)} دلوقتي ✅</span></div>
"""
        body += footer()
        body += bottom_bar("../../", variant)
        nums = [best_salary_num(x) for x in js if best_salary_num(x)]
        paybit = f"مرتبات لحد {max(nums):,} جنيه. " if nums else ""
        desc = f"{len(js)} وظيفة مصنع مفتوحة في {c} للشباب والبنات. {paybit}قدّم على الواتساب واستلم الشغل في نفس اليوم."
        doc = layout(f"وظائف {c} - {len(js)} وظيفة مفتوحة", desc, body, "../../", variant, SITE_BASE + f"regions/{slug}/", noindex=noindex, page_cls="pg-region")
        with open(os.path.join(rdir, "index.html"), "w", encoding="utf-8") as f:
            f.write(doc)

    # ---------- job pages ----------
    for j in jobs_open + jobs_done:
        build_job_page(j, root, variant, noindex)
        if APPLY_FLOW_PAGE and variant == "main" and not is_done(j):
            build_apply_page(j, root)

def detail_rows(j):
    ICONS = {"العنوان":"📍","السن":"🎂","طبيعة العمل":"👷","الشفت":"⏰","المؤهل":"🎓","نظام القبض":"💰",
             "السكن":"🏠","السلف":"💵","المواصلات":"🚌","وجبة":"🍽️","التأمينات":"🛡️","الأجازة":"📅","الفئة":"👥"}
    groups = [
        ("📋 الأساسيات", ["الفئة","السن","الشفت","طبيعة العمل","المؤهل","الأجازة"]),
        ("💰 الدفع والمميزات", ["قبض يومي","نظام القبض","الأساسي","حافز الانتظام","السلف","وجبة","التأمينات","تفاصيل المرتب"]),
        ("🏠 السكن والمواصلات", ["السكن","المواصلات","العنوان"]),
    ]
    out = ""
    for gname, keys in groups:
        rows = ""
        for k in keys:
            v = j.get(k) or j.get(k + " ") or (j.get(k.rstrip()) if k.endswith(" ") else None)
            if k == "قبض يومي":
                v = "بتقبض يوميتك بعد ما تخلّص الشغل" if is_daily(j) else None
            if not v: continue
            label = {"قبض يومي":"💵 قبض يومي","الأساسي":"الأساسي","تفاصيل المرتب ":"تفاصيل المرتب"}.get(k, k)
            ic = ICONS.get(k, ICONS.get(k.rstrip(), "▫️"))
            rows += f'<div class="row"><span class="ic">{ic}</span><div><small>{esc(label)}</small><b>{esc(v)}</b></div></div>'
        if rows:
            out += f'<div class="panel"><h2>{gname}</h2><div class="rows">{rows}</div></div>'
    fixed={"المصنع","المنطقة","العنوان","أرقام التواصل","الشفت","السن","طبيعة العمل","المؤهل","الأجازة","نظام القبض","السلف","التأمينات","وجبة","السكن","المواصلات","المرتب","مرتب 30 يوم","مرتب 26 يوم","تفاصيل المرتب","الورديات","تثبيت","الترتيب","آخر تعديل","ظاهر؟","الحالة","تاريخ الإضافة","ملاحظات","المكتب","الأساسي","حافز الانتظام","قبض يومي","الفئة"}
    extra="".join(f'<div class="row"><div><small>{esc(k)}</small><b>{esc(v)}</b></div></div>' for k,v in j.items() if k not in fixed and not k.startswith("__") and v)
    if extra:out+='<div class="panel"><h2>معلومات إضافية</h2><div class="rows">'+extra+'</div></div>'
    notes = public_notes(j.get("ملاحظات"))
    if notes:
        out += f'<div class="panel"><h2>📝 ملاحظات مهمة</h2><div class="notebox">{esc(notes)}</div></div>'
    return out

def ad_text(j, jid):
    L=[f"📍 المصنع: {jtitle(j) or 'غير محدد'}",f"📌 المنطقة: {j.get('المنطقة') or 'غير محددة'}"]
    shifts=parse_shifts(j.get("الورديات") or "")
    if shifts:
        for sh in shifts:
            pp=" | ".join(x for x in [("30 يوم: "+sh["p30"]) if sh["p30"] else "",("26 يوم: "+sh["p26"]) if sh["p26"] else ""] if x)
            L.append("⏰ "+hours_only(sh["h"])+(" (مكتملة)" if sh["done"] else "")+(": "+pp if pp else ""))
    else:
        if j.get("الشفت"): L.append("⏰ الشفت: "+hours_only(j["الشفت"]))
        L.append("💰 المرتب: "+(salary_line(j) or "يراجع داخل التفاصيل"))
    hidden={"المصنع","المنطقة","الشفت","المرتب","مرتب 30 يوم","مرتب 26 يوم","الورديات","أرقام التواصل","ظاهر؟","الحالة","الترتيب","آخر تعديل","تاريخ الإضافة","تثبيت","المكتب"}
    for k,v in j.items():
        if k in hidden or k.startswith("__") or not v:continue
        if k == "ملاحظات":
            v = public_notes(v)
            if not v: continue
        L.append(k+": "+str(v))
    L.append("🔗 التفاصيل والتقديم: "+SITE_BASE+f"jobs/{jid}/")
    return "\n".join(L)


def build_apply_page(j, root, prefix_depth="../../"):
    """صفحة تقديم مستقلة للوظيفة (APPLY_FLOW_PAGE): فورم واحد وزرار واحد واضح."""
    jid = j.get("__jid") or job_id(j)
    adir = os.path.join(root, "jobs", jid, "apply")
    os.makedirs(adir, exist_ok=True)
    prefix = "../../../"
    city = city_base(j)
    shifts = parse_shifts(j.get("الورديات") or "")
    multi = bool(shifts)
    wa_direct = wa_apply_link(j)
    age_attrs = (f' data-age-txt="{esc(j.get("السن"))}" data-shift="{esc(hours_only(j.get("الشفت") or ""))}"'
                 f' data-housing="{esc(j.get("السكن"))}" data-transport="{esc(j.get("المواصلات"))}" data-notice="{esc(transport_notice(j))}"'
                 f' data-notes="{esc(public_notes(j.get("ملاحظات")))}"')
    ar3 = age_range(j)
    age_hint2 = f"السن المطلوب في الوظيفة دي: من {ar3[0]} لـ {ar3[1]} سنة" if ar3 else "اكتب سنك بالأرقام"
    limits_txt = form_limits_text(j)
    limits_html = f'<p class="limits-line">👥 {esc(limits_txt)}</p>' if limits_txt else ""
    body = header(prefix, "main")
    body += f'<div class="wrap"><a class="form-close" href="../" aria-label="قفل التقديم والرجوع للوظيفة">✕</a><a class="bc2" href="../">→ رجوع للوظيفة</a></div>'
    body += f'<div class="wrap"><div class="hero-plain"><h1>💬 قدّم على {esc(jtitle(j))}</h1><div class="sub2">{esc(city)} — املى بياناتك وأكّد مرة واحدة</div></div></div>'
    if multi:
        opts = ""
        for sh in shifts:
            pay_bits = " | ".join(x for x in [(("30 يوم: " + sh["p30"]) if sh["p30"] else ""), (("26 يوم: " + sh["p26"]) if sh["p26"] else "")] if x)
            if not pay_bits:
                pm = re.search(r"(\d[\d.,]*)\s*ج[^()،]*", sh["h"])
                pay_bits = pm.group(0).strip() if pm else ""
            am = re.search(r"سن\s*(\d{2})\s*ل\s*(\d{2})", sh["h"])
            age_b = f' data-alo="{am.group(1)}" data-ahi="{am.group(2)}"' if am else ""
            opts += f'<button type="button" class="shift-opt{" done" if sh["done"] else ""}" data-h="{esc(hours_only(sh["h"]))}" data-pay="{esc(pay_bits)}"{age_b}{" disabled" if sh["done"] else ""}>{esc(hours_only(sh["h"]))}{" (مكتملة)" if sh["done"] else ""}<small>{esc(fmt_sal(pay_bits))}</small></button>'
        body += f'<div class="wrap"><div class="panel"><h2>🕒 1) اختار الوردية</h2><div class="shift-pick" id="shiftPick">{opts}</div><div class="err" id="e_s"></div></div></div>'
    body += f"""<div class="wrap"><div class="apply-panel" id="apply">
<h2>📝 بياناتك</h2>
{limits_html}
<div class="field"><label for="f_n">👤 اسمك ثلاثي<em class="req">*</em></label><div class="err" id="e_n"></div><input id="f_n" autocomplete="name" placeholder="مثال: محمد أحمد علي"><small class="hint">اكتب اسمك ثلاثي زي البطاقة</small></div>
<div class="field"><label for="f_a">🔢 سنك<em class="req">*</em></label><div class="err" id="e_a"></div><input id="f_a" inputmode="numeric" maxlength="2" placeholder="مثال: 25"><small class="hint">{age_hint2}</small></div>
<div class="field"><label for="f_t">📲 رقم الواتساب<em class="req">*</em></label><div class="err" id="e_t"></div><input id="f_t" type="tel" inputmode="tel" maxlength="15" placeholder="01XXXXXXXXX"><small class="hint">اكتب رقم فيه واتساب</small><small class="hint privacy-hint">🔒 رقمك هيستخدم للتواصل بخصوص الوظيفة بس، ومش هيتشارك مع حد</small></div>

{form_facts_line(j)}
<p class="same-day-note">ملاحظة: المقابلة واستلام الشغل في نفس اليوم، مش مضطر تروح وترجع تاني.</p>
<div class="sub" id="handoffNote">راجع بياناتك قبل التقديم. واتساب هيفتح برسالتك جاهزة، ابعتها عشان نتابع معاك.</div>
<a class="btn btn-wa" id="applyBtn" href="{esc(wa_direct)}" rel="nofollow"
 data-gender="{esc(j.get("الفئة"))}" data-phone="{PHONE}" data-area="{esc(j.get('المنطقة'))}" data-factory="{esc(jtitle(j))}" data-sal="{esc(salary_line(j))}" data-multi="{1 if multi else 0}"{age_attrs}>
<span class="waic">✓</span> قدّم دلوقتي وكمل على واتساب</a>
{transport_form_notice(j)}

</div></div>"""
    body += footer()
    doc = layout(f"قدّم على وظيفة {jtitle(j)} - {city} | {SITE_NAME}",
                 f"التقديم على وظيفة {jtitle(j)} في {city} عن طريق الواتساب.",
                 body, prefix, "main", SITE_BASE + f"jobs/{jid}/apply/", noindex=True, page_cls="pg-apply")
    with open(os.path.join(adir, "index.html"), "w", encoding="utf-8") as f:
        f.write(doc)


def build_job_page(j, root, variant, noindex):
    jid = j.get("__jid") or job_id(j)
    jdir = os.path.join(root, "jobs", jid)
    os.makedirs(jdir, exist_ok=True)
    prefix = "../../"
    city = city_base(j)
    shifts = parse_shifts(j.get("الورديات") or "")
    multi = bool(shifts)
    p = pays(j)
    main_sal_source = p[0][1] if p else (j.get("المرتب") or "")
    has_monthly_breakdown = bool(_SALARY_BREAKDOWN_RE.search(str(main_sal_source)))
    main_sal = fmt_hero_sal(main_sal_source)
    alt_sal = fmt_sal(p[1][1] if len(p) > 1 else "")

    chips = f'<span class="chip">📍 {esc(j.get("المنطقة"))}</span><span class="chip">👥 {esc(j.get("الفئة"))}</span>'
    if j.get("الشفت") and not multi:
        chips += f'<span class="chip">⏰ {esc(hours_only(j.get("الشفت")))}</span>'
    body = f"""<header class="hero-card" data-added="{iso_day(j.get('تاريخ الإضافة'))}" data-edited="{iso_day(j.get('آخر تعديل'))}"><div class="wrap">
<a class="bc" href="{prefix}index.html">→ رجوع للرئيسية</a>
<div class="hero-top badge-slot"><div class="hero-title"><h1>{esc(jtitle(j))}</h1></div>{corner_html(j)}</div>
<div class="chips">{chips}</div>
{tags_html(j)}
{office_mark_html(j, " hero-mark")}
</div></header>"""
    if main_sal:
        body += f"""<div class="sal-hero"><small>{"اليومية" if is_daily(j) and not has_monthly_breakdown else "المرتب"}</small>
<div class="big">{esc(main_sal)}</div>
{f'<div class="alt">أو {esc(alt_sal)} — نظام 26 يوم + 4 أيام إجازة</div>' if alt_sal else ''}
</div>"""
    # نسخة الكول سنتر ملهاش صفحة تقديم (apply/) — الزرار كان بيودّي 404 إنجليزي.
    # فبيتشال منها وبيتحط مكانه سطر الكول سنتر (طلب أحمد 2026-12-14).
    # والموقع الأصلي: الزرار العلوي «قدّم على الوظيفة دي» اتشال خلاص (طلب أحمد 2026-12-14 9:07 م)
    # — الزرار الثابت اللي تحت «قدّم دلوقتي» هو الوحيد اللي بيفضل في الصفحة.
    done = is_done(j)
    if variant == "cc" and not done:
        body += '<div class="wrap"><p class="cc-apply-note">لو عايز تقدّم على الوظيفة دي، ممكن تقدّم من خلال الكول سنتر اللي بعتلك اللينك</p></div>'
    if multi and not done:
        opts = ""
        for i, s in enumerate(shifts):
            pay_bits = " | ".join(x for x in [(("30 يوم: " + s["p30"]) if s["p30"] else ""), (("26 يوم: " + s["p26"]) if s["p26"] else "")] if x)
            if not pay_bits:
                pm = re.search(r"(\d[\d.,]*)\s*ج[^()،]*", s["h"])
                pay_bits = pm.group(0).strip() if pm else ""
            am = re.search(r"سن\s*(\d{2})\s*ل\s*(\d{2})", s["h"])
            age_b = f' data-alo="{am.group(1)}" data-ahi="{am.group(2)}"' if am else ""
            opts += f'<button type="button" class="shift-opt{" done" if s["done"] else ""}" data-h="{esc(hours_only(s["h"]))}" data-pay="{esc(pay_bits)}"{age_b}{" disabled" if s["done"] else ""}>{esc(hours_only(s["h"]))}{" (مكتملة)" if s["done"] else ""}<small>{esc(fmt_sal(pay_bits))}</small></button>'
        body += f'<div class="panel"><h2>🕒 اختار الوردية اللي تناسبك</h2><div class="shift-pick" id="shiftPick">{opts}</div><div class="err" id="e_s"></div></div>'
    body += f'<div id="jobMeta" hidden data-factory="{esc(jtitle(j))}" data-area="{esc(j.get("المنطقة"))}"></div>'
    body += detail_rows(j)

    cts = parse_contacts(j)
    if cts and variant == "main" and not done:
        cbtn = "".join(f'<a class="btn btn-call" href="tel:{esc(c["phone"])}">📞 {esc(c["name"] or "مسؤول التواصل")}<small>{esc(c["phone"])}</small></a>' for c in cts)
        body += f'<div class="wrap"><div class="panel"><h2>📞 كلم مسؤول التواصل</h2>{cbtn}</div></div>'

    if variant == "cc" and not done:
        body += """<div class="wrap"><div class="cc-note"><span class="ic">🙋‍♂️</span>
للتقديم على الوظيفة دي، ارجع للمسؤول اللي بعتلك اللينك ده وهو هيكمّلك إجراءات التقديم فورًا.</div></div>"""
    elif not done:
        wa_direct = wa_apply_link(j)
        age_attrs = (f' data-age-txt="{esc(j.get("السن"))}" data-shift="{esc(hours_only(j.get("الشفت") or ""))}"'
                     f' data-housing="{esc(j.get("السكن"))}" data-transport="{esc(j.get("المواصلات"))}" data-notice="{esc(transport_notice(j))}"'
                     f' data-notes="{esc(public_notes(j.get("ملاحظات")))}"')
        ar2 = age_range(j)
        age_hint = f"السن المطلوب في الوظيفة دي: من {ar2[0]} لـ {ar2[1]} سنة" if ar2 else "اكتب سنك بالأرقام"
        limits_txt = form_limits_text(j)
        limits_html = f'<p class="limits-line">👥 {esc(limits_txt)}</p>' if limits_txt else ""
        ap_cls = "apply-panel" if SHOW_APPLY_FORM else "apply-panel hidden"
        form_panel = f"""<div class="{ap_cls}" id="apply">
<h2>💬 قدّم على الوظيفة دي</h2>
<div class="sub">⏰ التقديم واستلام الشغل في نفس اليوم</div>
{limits_html}
<div class="field"><label for="f_n">👤 اسمك ثلاثي<em class="req">*</em></label><input id="f_n" autocomplete="name" placeholder="مثال: محمد أحمد علي"><small class="hint">اكتب اسمك ثلاثي زي البطاقة</small></div>
<div class="err" id="e_n"></div>
<div class="field"><label for="f_a">🔢 سنك<em class="req">*</em></label><input id="f_a" inputmode="numeric" maxlength="2" placeholder="مثال: 25"><small class="hint">{age_hint}</small></div>
<div class="err" id="e_a"></div>
<div class="field"><label for="f_t">📲 رقم الواتساب<em class="req">*</em></label><input id="f_t" type="tel" inputmode="tel" maxlength="15" placeholder="01XXXXXXXXX"><small class="hint">اكتب رقم فيه واتساب</small><small class="hint privacy-hint">🔒 رقمك هيستخدم للتواصل بخصوص الوظيفة بس، ومش هيتشارك مع حد</small></div>
<div class="err" id="e_t"></div>
{transport_form_notice(j)}
<a class="btn btn-wa" id="applyBtn" href="{esc(wa_direct)}" rel="nofollow"
 data-phone="{PHONE}" data-area="{esc(j.get('المنطقة'))}" data-factory="{esc(jtitle(j))}" data-sal="{esc(salary_line(j))}" data-multi="{1 if multi else 0}"{age_attrs}>
<span class="waic">💬</span> دوس هنا وكمّل على الواتساب</a>
<div class="sub" style="margin-top:10px">هيفتح الواتساب برسالة جاهزة فيها بياناتك والوظيفة — بس دوس ابعت ✅</div>
</div>"""
        copy_btn = ''
        if APPLY_FLOW_PAGE and variant == "main":
            body += ""
        elif SHOW_APPLY_FORM:
            body += '<div class="wrap">' + form_panel + copy_btn + '</div>'
        else:
            body += '<div class="wrap"><a class="btn btn-wa" href="#apply" data-reveal="#apply"><span class="waic">💬</span> قدّم دلوقتي</a>' + form_panel + copy_btn + '</div>'

    if done:
        region_url = prefix + 'regions/' + (AREA_SLUG.get(id(j)) or city_slug(city_of(j))) + '/'
        tool = ('<div class="wrap"><div class="done-banner">🔒 الوظيفة دي مقفولة — التقديم عليها اتقفل.<br>'
                '<a href="' + region_url + '">شوف وظايف تانية مفتوحة في ' + esc(city_base(j)) + '</a></div></div>')
    else:
        tool='<div class="wrap">'+sharing_tools([j],variant,jtitle(j))+'</div>'
    body=body.replace('</header>','</header>'+tool,1)
    body += footer()
    if variant == "main":
        body += office_signature_html(j, prefix)
    body += bottom_bar(prefix, variant, job=j)

    sal_val, sal_unit = salary_schema(j)
    # تاريخ النشر للجوجل: «تاريخ الإضافة» من الشيت (بنفس قارئ التواريخ بتاع data.py
    # اللي بيفهم 2026-12-03 و 3/12 و 11/9 والأرقام العربي)، ولو الخانة فاضية
    # بنستعمل تاريخ «آخر تعديل» لأنه أقرب تاريخ حقيقي متسجل للوظيفة — مش تاريخ النهاردة.
    posted = parse_day(j.get("تاريخ الإضافة")) or parse_day(j.get("آخر تعديل"))
    ld = {"@context": "https://schema.org", "@type": "JobPosting",
          "title": f"{j.get('المصنع')} - {city}",
          "description": re.sub(r"\s+", " ", f"وظيفة {j.get('طبيعة العمل') or 'عمال إنتاج'} في {j.get('المصنع')} بمنطقة {city}. المرتب: {salary_line(j)}. السن المطلوب: {j.get('السن','')}. التقديم عن طريق الواتساب.").strip(),
          "hiringOrganization": {"@type": "Organization", "name": j.get("المصنع"), "sameAs": SITE_BASE},
          "jobLocation": {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": city, "addressCountry": "EG"}},
          "employmentType": "FULL_TIME", "directApply": True}
    if posted:
        ld["datePosted"] = posted.isoformat()
    if sal_val:
        ld["baseSalary"] = {"@type": "MonetaryAmount", "currency": "EGP",
                            "value": {"@type": "QuantitativeValue", "value": sal_val, "unitText": sal_unit}}
    sal = salary_line(j).replace(" في الشهر", "")
    desc = f"وظيفة {j.get('المصنع')} في {city} - {j.get('الفئة')}. {('المرتب ' + sal + '. ') if sal else ''}التقديم واتساب واستلام الشغل في نفس اليوم."
    role_word = "عاملات" if ("بنات" in (j.get("الفئة") or "") and "شباب" not in (j.get("الفئة") or "")) else "عمال"
    # من غير تاريخ نشر مفيش JobPosting خالص: الصفحة بتفضل زي ما هي، وبس بنمنع
    # تحذير جوجل بدل ما نبعت له تاريخ غلط.
    doc = layout(f"وظائف {city} - مطلوب {role_word} في {jtitle(j)}", desc, body, prefix, variant,
                 SITE_BASE + f"jobs/{jid}/", json_ld=(ld if posted else None), noindex=noindex, page_cls="pg-job")
    with open(os.path.join(jdir, "index.html"), "w", encoding="utf-8") as f:
        f.write(doc)

def write_static_files():
    src_css = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "site", "style.css")
    shutil.copy(src_css, os.path.join(OUT, "style.css"))
    shutil.copy(os.path.join(os.path.dirname(src_css),"menu.css"),os.path.join(OUT,"menu.css"))
    for _logo in sorted(set(OFFICE_SIGNATURES.values())):
        _src_logo = os.path.join(os.path.dirname(src_css), _logo)
        if os.path.exists(_src_logo):
            shutil.copy(_src_logo, os.path.join(OUT, _logo))
    shutil.copy(os.path.join(os.path.dirname(src_css),"google3dba52bcd6a98ef7.html"),os.path.join(OUT,"google3dba52bcd6a98ef7.html"))
    with open(os.path.join(OUT,"style.css"),"a",encoding="utf-8") as f:
        f.write("\n:root{--brand:"+DASH_CONFIG.get('brand_color','#0E5A40')+"}body{font-family:'"+DASH_CONFIG.get('font_family','Tajawal')+"',sans-serif;font-size:"+DASH_CONFIG.get('font_size','14')+"px}\n")
    app_js = r"""
/* بوابة الوظائف — تفاعلات بسيطة (مفيش جلب بيانات، كل المحتوى موجود في الصفحة) */
(function(){
"use strict";
var STATS_URL="__STATS_URL__";
var CFG=window.JG_CONFIG||{};
function tpl(s,v){return String(s||"").replace(/\{([a-z_]+)\}/g,function(_,k){return v[k]==null?"":v[k]})}
function cfg(k,f){return CFG[k]||f}
window.jgTemplate=tpl;window.jgConfig=cfg;window.jgTrack=track;
var APPLICANTS_API="https://script.google.com/macros/s/AKfycbzwMRST469OBo-ym0Ccn-Ot84jGrL0KEM9SZcnfe-tip2U6-1gyryjnYxdNNsiwbLEyng/exec";
var SRC=(function(){var v="";try{var q=new URLSearchParams(location.search),cl=function(x){return String(x||"").replace(/[\r\n\/]+/g," ").trim().slice(0,20)},a=cl(q.get("src")||q.get("utm_source")),c=cl(q.get("utm_campaign")),m=cl(q.get("utm_medium"));v=[a,c,m].filter(function(x){return !!x}).join("/").slice(0,40)}catch(e){}
 try{if(v)sessionStorage.setItem("jobsrc",v);else v=sessionStorage.getItem("jobsrc")||""}catch(e){}return v})();
var VID="";try{VID=localStorage.getItem("vid");if(!VID){VID=Date.now().toString(36)+Math.random().toString(36).slice(2,8);localStorage.setItem("vid",VID)}}catch(e){}
var __tv={};
function track(t,f,r){try{
 if(t==="visit"&&parent!==window)return;

 if(t==="view"&&f){if(__tv[f])return;__tv[f]=1}
 var q=new URLSearchParams({a:"log",t:t,f:f||"",r:r||"",s:SRC,p:(location.pathname.split("/").pop()||"index.html"),v:VID});
 fetch(STATS_URL+"?"+q,{mode:"no-cors",keepalive:true}).catch(function(){})
}catch(e){}}
track("visit");
var jm=document.getElementById("jobMeta");if(jm)track("view",jm.getAttribute("data-factory"),jm.getAttribute("data-area"));
document.addEventListener("click",function(e){var a=e.target.closest('a[href^="tel:"]');if(!a)return;var jm2=document.getElementById("jobMeta");track("call",jm2?jm2.getAttribute("data-factory"):"",jm2?jm2.getAttribute("data-area"):"")});
window.addEventListener("pagehide",function(){try{if(window.__jgSaved)return;var jm3=document.getElementById("jobMeta");track("leave",jm3?jm3.getAttribute("data-factory"):"",jm3?jm3.getAttribute("data-area"):"")}catch(e){}});
/* فلتر شباب / بنات */
var segF={cat:"all",pay:"all"};
function segApply(){document.querySelectorAll("#jobs .job").forEach(function(card){
 var c=card.getAttribute("data-cat"),p=card.getAttribute("data-pay");
 var okc=(segF.cat==="all"||c===segF.cat||c==="b");
 var okp=(segF.pay==="all"||p===segF.pay);
 card.style.display=(okc&&okp)?"":"none";});}
var seg=document.getElementById("seg");
if(seg){
 seg.querySelectorAll("button").forEach(function(b){
  b.addEventListener("click",function(){
   seg.querySelectorAll("button").forEach(function(x){x.classList.remove("on")});
   b.classList.add("on");
   segF.cat=b.getAttribute("data-cat");
   segApply();
  });
 });
}
var segpay=document.getElementById("segpay");
if(segpay){
 var jobsBox=document.getElementById("jobs");
 if(jobsBox)jobsBox.style.display="none";
 if(seg)seg.parentElement.style.display="none";
 var hint=document.querySelector(".scrollhint");if(hint)hint.style.display="none";
 segpay.querySelectorAll("button").forEach(function(b){
  b.addEventListener("click",function(){
   segpay.querySelectorAll("button").forEach(function(x){x.classList.remove("on")});
   b.classList.add("on");
   segF.pay=b.getAttribute("data-pay");
   if(jobsBox)jobsBox.style.display="";
   if(seg)seg.parentElement.style.display="";
   var hint2=document.querySelector(".scrollhint");if(hint2)hint2.style.display="";
   var lh=document.getElementById("segpayListH");
   if(lh){lh.textContent=b.getAttribute("data-pay")==="d"?"🏭 متاح قبض يومي":"🏭 وظائف القبض الشهري";lh.hidden=false}
   if(jobsBox&&!window._noSegScroll){
    var topBar=document.querySelector(".top");
    var off=(topBar?topBar.offsetHeight:0)+10;
    var sy0=window.pageYOffset||document.documentElement.scrollTop||0;
    var yy=jobsBox.getBoundingClientRect().top+sy0-off;
    window.scrollTo({top:yy>0?yy:0,behavior:"smooth"});
   }
   segApply();
  });
 });
}

/* فتح لينك مشاركة فيه تحديد (#cat=..&pay=..) يفعّل نفس الفلتر */
try{var _fh=(location.hash||"").replace(/^#/,"");if(_fh){_fh.split("&").forEach(function(kv){var p=kv.split("=");var s2=document.getElementById("seg"),sp2=document.getElementById("segpay");if(p[0]==="cat"&&s2){var bb=s2.querySelector('button[data-cat="'+p[1]+'"]');if(bb)bb.click()}if(p[0]==="pay"&&sp2){var bb2=sp2.querySelector('button[data-pay="'+p[1]+'"]');if(bb2)bb2.click()}})}}catch(e){}
/* Default: monthly group preselected so the page never looks empty (Ahmed 2026-11-29) */
try{var _sp3=document.getElementById("segpay");if(_sp3&&!_sp3.querySelector("button.on")){window._noSegScroll=true;var _bm=_sp3.querySelector('button[data-pay="m"]');if(_bm)_bm.click();window._noSegScroll=false}}catch(e){}
function normalizedName(n){return String(n||"").trim().split(/\s+/)[0].replace(/[أإآ]/g,"ا").replace(/ى/g,"ي").replace(/[\u064B-\u065F\u0670ـ]/g,"")}
function nameMismatch(n,req,label){var first=normalizedName(n),female="ليلي فاطمة فاطمه عائشة عايشة خديجة خديجه مريم زينب رقية رقيه اميرة اميره هبة هبه نجلاء شيماء اسماء دعاء اسراء منة منه ايمان سارة ساره سمية سميه بسمة بسمه ياسمين نادية ناديه شيرين حنان عبير ولاء صفاء امل دينا هاجر رحاب رانيا شروق",male="احمد محمد محمود مصطفي ابراهيم اسماعيل اسحق يوسف يونس يحيي موسي عيسي ادم عمر عمرو عثمان خالد وليد سعيد سامح سمير شريف اشرف ايمن طارق حسن حسين حسام كريم هيثم معتز مجدي حمدي عادل صبري منصور فؤاد نبيل صلاح رمضان رجب شعبان";var g=/بنات|إناث|اناث/.test(req||""),b=/شباب|ذكور|رجال/.test(req||"");if(b&&!g&&female.split(" ").indexOf(first)>=0)return label+" للشباب بس";if(g&&!b&&male.split(" ").indexOf(first)>=0)return label+" للبنات بس";return ""}
function singleFormHandoff(form,rows,transport,url,existingPayload){
 if(form.dataset.handoffBusy)return;
 var next=document.getElementById('applyBtn'),original=next.innerHTML;
 var values={};rows.forEach(function(r){values[r[0]]=r[1]});
 var payload=existingPayload||{id:'jg_'+Date.now().toString(36)+'_'+Math.random().toString(36).slice(2)+Math.random().toString(36).slice(2),name:values['الاسم'],age:values['السن'],phone:values['رقم الواتساب'],job:values['المصنع'],area:next.getAttribute('data-area'),shift:values['الوردية']||'',salary:values['المرتب']||'',source:SRC};
 var box=document.createElement('div');box.className='handoff-progress';box.setAttribute('role','status');
 var status=document.createElement('p');status.textContent='';
 var cancel=document.createElement('button');cancel.type='button';cancel.className='btn btn-ghost';cancel.textContent='إلغاء والرجوع للبيانات';box.append(status,cancel);next.after(box);
 var active=true,controller=null,timer=null,controls=Array.from(form.querySelectorAll('input'));
 form.dataset.handoffBusy='1';controls.forEach(function(x){x.disabled=true});next.setAttribute('aria-disabled','true');next.textContent='جاري التحويل لواتساب...';next.classList.add('handoff-loading');next.setAttribute('aria-busy','true');
 var shiftControls=Array.from(document.querySelectorAll('#shiftPick button:not([disabled])'));shiftControls.forEach(function(x){x.disabled=true});
 function cleanup(){active=false;clearTimeout(timer);if(controller)controller.abort();delete form.dataset.handoffBusy;controls.concat(shiftControls).forEach(function(x){x.disabled=false});next.removeAttribute('aria-disabled');next.removeAttribute('aria-busy');next.classList.remove('handoff-loading');next.innerHTML=original;box.remove();window.removeEventListener('popstate',onBack);window.removeEventListener('pagehide',onLeave);document.removeEventListener('click',onClose,true);document.removeEventListener('keydown',onKey,true)}
 function onBack(){cleanup();next.focus()}
 function onLeave(){cleanup()}
 function stop(){var back=history.state&&history.state.jgHandoff;cleanup();next.focus();if(back)history.back()}
 function onClose(e){if(e.target.closest('.form-close,.bc2'))cleanup()}
 function onKey(e){if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();stop()}}
 if(!(history.state&&history.state.jgHandoff))history.pushState(Object.assign({},history.state,{jgHandoff:true}),'',location.href);window.addEventListener('popstate',onBack);window.addEventListener('pagehide',onLeave);document.addEventListener('click',onClose,true);document.addEventListener('keydown',onKey,true);cancel.onclick=stop;cancel.focus();
 (async function(){try{
  await new Promise(function(r){setTimeout(r,1000)});if(!active||!form.isConnected)return;
  controller=new AbortController();timer=setTimeout(function(){controller.abort()},25000);
  var response=await fetch(APPLICANTS_API,{method:'POST',headers:{'Content-Type':'text/plain;charset=utf-8'},body:JSON.stringify({action:'registerApplicant',data:payload}),signal:controller.signal});
  if(!response.ok)throw Error('network');var data=await response.json();if(!data.ok)throw Error('save');
  if(!active||!form.isConnected)return;try{window.__jgSaved=true}catch(e){}track('send',payload.job,payload.area);status.textContent='واتساب هيفتح برسالتك جاهزة. دوس إرسال هناك عشان نكمل معاك.';
  cleanup();var handoffState=Object.assign({},history.state);delete handoffState.jgHandoff;history.replaceState(handoffState,'',location.href);
  if(parent!==window)top.location.assign(url);else location.assign(url);
 }catch(err){if(!active)return;status.textContent='الخطوة ماكملتش. جرّب تاني أو افتح واتساب مباشرة. الرسالة لسه ما اتبعتتش.';
  var retry=document.createElement('button');retry.type='button';retry.className='btn btn-wa';retry.textContent='جرّب تاني';retry.onclick=function(){cleanup();singleFormHandoff(form,rows,transport,url,payload)};
  var bypass=document.createElement('a');bypass.href=url;bypass.className='btn btn-ghost';bypass.textContent='افتح واتساب مباشرة';if(parent!==window)bypass.target='_top';bypass.onclick=function(){track('send',payload.job,payload.area)};box.insertBefore(retry,cancel);box.insertBefore(bypass,cancel);
 }finally{clearTimeout(timer)}})();
}

function reviewScreen(form,rows,transport,url){
 var old=document.getElementById("confirmScreen");if(old)old.remove();
 var screen=document.createElement("section");screen.id="confirmScreen";screen.className="confirm-screen wrap";screen.setAttribute("aria-label","تأكيد بياناتك");document.body.classList.add("confirming");
 var card=document.createElement("div");card.className="panel";var title=document.createElement("h2");title.textContent=cfg("confirm_title","متأكد من البيانات اللي أنت دخلتها؟");card.appendChild(title);
 var back=document.createElement("button");back.type="button";back.className="btn btn-ghost";back.textContent=cfg("confirm_back","لا، ثواني هرجع أتأكد تاني");
 var next=document.createElement("a");next.href=url;next.target="_blank";next.rel="noopener";next.className="btn btn-wa";next.textContent=cfg("confirm_continue","آه متأكد، كمل على الواتساب");
 var hint=document.createElement("p");hint.className="hint";hint.textContent=cfg("handoff_hint","واتساب هيفتح برسالتك جاهزة. دوس إرسال هناك عشان طلبك يوصل.");

 var summary=document.createElement("div");summary.className="review-details";
 rows.forEach(function(r){if(r[0]==="المرتب"||r[1]==null||String(r[1]).trim()==="")return;var line=document.createElement("div");line.className="cfrow";var label=document.createElement("span"),value=document.createElement("b");label.textContent=r[0]==="المصنع"?"الوظيفة":r[0];value.textContent=r[1];if(r[0]==="رقم الواتساب"||r[0]==="رقم واتساب")value.dir="ltr";line.append(label,value);summary.appendChild(line)});card.append(summary,hint);
 var result=document.createElement("p");result.className="hint";result.setAttribute("role","status");card.appendChild(result);
 var bypass=document.createElement("a");bypass.href=url;bypass.className="btn btn-ghost";bypass.textContent="افتح واتساب مباشرة";bypass.style.display="none";if(parent!==window)bypass.target="_top";bypass.addEventListener("click",function(){track("send",payload.job,payload.area)});card.appendChild(bypass);
 var values={};rows.forEach(function(r){values[r[0]]=r[1]});var apply=document.getElementById("applyBtn");
 var token="jg_"+Date.now().toString(36)+"_"+Math.random().toString(36).slice(2)+Math.random().toString(36).slice(2);
 var payload={id:token,name:values["الاسم"],age:values["السن"],phone:values["رقم الواتساب"],job:values["المصنع"]||values["الوظيفة"],area:apply?apply.getAttribute("data-area"):"أونلاين",shift:values["الوردية"]||values["نظام الشغل"]||"",salary:values["المرتب"]||values["المقابل"]||"",source:SRC};
 var saving=false,saved=false;next.removeAttribute("target");if(parent!==window)next.target="_top";
 next.addEventListener("click",async function(e){
  if(saving){e.preventDefault();return}if(saved)return;e.preventDefault();saving=true;next.setAttribute("aria-disabled","true");next.textContent="جاري التجهيز...";result.textContent="استنى لحظة، بنجهز تحويلك لواتساب";bypass.style.display="none";
  var controller,timer;
  try{await new Promise(function(resolve){setTimeout(resolve,2000)});if(!screen.isConnected)return;controller=new AbortController();timer=setTimeout(function(){controller.abort()},25000);var response=await fetch(APPLICANTS_API,{method:"POST",headers:{"Content-Type":"text/plain;charset=utf-8"},body:JSON.stringify({action:"registerApplicant",data:payload}),signal:controller.signal});if(!response.ok)throw Error("network");var data=await response.json();if(!data.ok)throw Error("save");saved=true;try{window.__jgSaved=true}catch(e){}track("send",payload.job,payload.area);if(!screen.isConnected)return;result.textContent="واتساب هيفتح تلقائيًا. دوس إرسال هناك عشان نكمل معاك.";next.textContent="جاري تحويلك للواتساب";if(parent!==window)top.location.assign(url);else location.assign(url)}
  catch(err){result.textContent="الخطوة ماكملتش. جرّب تاني أو افتح واتساب مباشرة. الرسالة لسه ما اتبعتتش.";next.textContent="جرّب تاني";bypass.style.display=""}
  finally{clearTimeout(timer);saving=false;next.removeAttribute("aria-disabled")}
 });

 var close=back;card.append(next,back);screen.appendChild(card);form.closest(".wrap").after(screen);
 document.body.appendChild(screen);var priorFocus=document.activeElement;document.documentElement.classList.add("review-lock");screen.setAttribute("role","dialog");screen.setAttribute("aria-modal","true");close.focus();
 function restore(){document.body.classList.remove("confirming");document.documentElement.classList.remove("review-lock");screen.remove();window.removeEventListener("popstate",onBack);document.removeEventListener("keydown",onKey);if(priorFocus)priorFocus.focus()}function onBack(){restore()}function onKey(e){if(e.key==="Escape"){e.preventDefault();history.back()}if(e.key==="Tab"){var xs=Array.from(screen.querySelectorAll("button,a[href]")).filter(x=>x.offsetParent!==null),first=xs[0],last=xs[xs.length-1];if(e.shiftKey&&document.activeElement===first){last.focus();e.preventDefault()}else if(!e.shiftKey&&document.activeElement===last){first.focus();e.preventDefault()}}}history.pushState(Object.assign({},history.state,{jgConfirm:true}),"",location.href);window.addEventListener("popstate",onBack);document.addEventListener("keydown",onKey);back.onclick=close.onclick=function(){if(history.state&&history.state.jgConfirm)history.back();else restore()};

}
window.jgNameMismatch=nameMismatch;window.jgReviewScreen=reviewScreen;
var applyLayer=null,applyReturn=null;
function closeApply(){if(!applyLayer)return;applyLayer.remove();applyLayer=null;document.documentElement.classList.remove("apply-lock");if(applyReturn&&applyReturn.isConnected)applyReturn.focus()}
function renderApply(url){if(applyLayer)return;applyLayer=document.createElement("div");applyLayer.className="apply-layer";applyLayer.setAttribute("role","dialog");applyLayer.setAttribute("aria-modal","true");applyLayer.setAttribute("aria-label","التقديم على الوظيفة");var frame=document.createElement("iframe");frame.title="فورم التقديم";frame.src=url;applyLayer.appendChild(frame);document.body.appendChild(applyLayer);document.documentElement.classList.add("apply-lock");frame.focus()}
window.addEventListener("popstate",function(e){if(e.state&&e.state.jgApply&&e.state.jgApplyUrl){var u=new URL(e.state.jgApplyUrl,location.href);if(u.origin===location.origin&&/\/jobs\/[^/]+\/apply\/$/.test(u.pathname))renderApply(u.href)}else closeApply()});
document.addEventListener("click",function(e){var link=e.target.closest('a[href]');if(!link)return;var u=new URL(link.href,location.href);if(u.origin===location.origin&&/\/jobs\/[^/]+\/apply\/$/.test(u.pathname)&&!document.body.classList.contains("pg-apply")){e.preventDefault();var jm=document.getElementById("jobMeta");track("apply",jm?jm.getAttribute("data-factory"):"",jm?jm.getAttribute("data-area"):"");if(pickedShift&&jm)u.searchParams.set("shift",pickedShift.h);applyReturn=link;history.pushState(Object.assign({},history.state,{jgApply:true,jgApplyUrl:u.href}),"",location.href);renderApply(u.href)}else if(document.body.classList.contains("pg-apply")&&link.matches(".form-close,.bc2")&&parent!==window){e.preventDefault();parent.postMessage({jobgate:"close-apply"},location.origin)}});
document.addEventListener("keydown",function(e){if(e.key==="Escape"&&parent!==window&&!document.getElementById("confirmScreen")){parent.postMessage({jobgate:"close-apply"},location.origin)}});
window.addEventListener("message",function(e){if(e.origin===location.origin&&applyLayer&&e.source===applyLayer.querySelector("iframe").contentWindow&&e.data&&e.data.jobgate==="close-apply")history.back()});

/* اختيار وردية */
var pickedShift=null;
var sp=document.getElementById("shiftPick");
if(sp){
 sp.querySelectorAll(".shift-opt").forEach(function(b){
  b.addEventListener("click",function(){
   sp.querySelectorAll(".shift-opt").forEach(function(x){x.classList.remove("on")});
   b.classList.add("on");
   var es=document.getElementById("e_s");if(es)es.textContent="";
   sp.classList.remove("bad");
   pickedShift={h:b.getAttribute("data-h"),pay:b.getAttribute("data-pay"),alo:b.getAttribute("data-alo"),ahi:b.getAttribute("data-ahi")};
  });
 });
 // One available shift needs no extra tap; disabled/completed options never count.
 var availableShifts=Array.from(sp.querySelectorAll(".shift-opt:not([disabled])"));
 if(availableShifts.length===1){availableShifts[0].click();var shiftHeading=sp.parentElement.querySelector("h2");if(shiftHeading)shiftHeading.textContent="🕒 الوردية المتاحة";}
 // Only preselect a currently available option from this job, never a stale or completed shift.
 if(document.body.classList.contains("pg-apply")){var wanted=new URLSearchParams(location.search).get("shift");if(wanted){var match=Array.from(sp.querySelectorAll(".shift-opt:not([disabled])")).find(function(x){return x.getAttribute("data-h")===wanted});if(match)match.click()}}
}

/* فورم التقديم: نفس شروط ورسايل الموقع القديم بالظبط */
var btn=document.getElementById("applyBtn");
if(btn){

 var dg=function(s){return String(s||"").replace(/[٠-٩]/g,function(x){return "٠١٢٣٤٥٦٧٨٩".indexOf(x)})};
 var setErr=function(id,m){var e=document.getElementById(id);if(e)e.textContent=m||""};
 var en=document.getElementById("f_n"),ea=document.getElementById("f_a"),et=document.getElementById("f_t");
 try{var sv=JSON.parse(localStorage.getItem("jobform")||"{}");if(sv.n&&en)en.value=sv.n;if(sv.a&&ea)ea.value=sv.a;if(sv.t&&et)et.value=sv.t}catch(e){}

 var EG=/^(?:\+?20|0)1[0125]\d{8}$/;
 var fail=function(inp,id,m){setErr(id,m);if(inp){inp.classList.add("bad");inp.setAttribute("aria-invalid","true");inp.focus();inp.scrollIntoView({block:"center",behavior:"auto"})}};
 function ageRange(txt){
  var t=String(txt||"").replace(/[٠-٩]/g,function(d){return "٠١٢٣٤٥٦٧٨٩".indexOf(d)});
  var n=(t.match(/\d{1,2}/g)||[]).map(Number);
  if(!n.length)return null;
  if(n.length>=2)return{min:Math.min(n[0],n[1]),max:Math.max(n[0],n[1])};
  if(/لحد|حتى|لغاية|إلى|الى|أقل|اقل/.test(t))return{min:0,max:n[0]};
  if(/فوق|أكتر|اكتر|أكثر|\+|من/.test(t))return{min:n[0],max:0};
  return null}
 function ageMsg(a){
  var r=(pickedShift&&pickedShift.ahi)?{min:+pickedShift.alo,max:+pickedShift.ahi}:(ageRange(btn.getAttribute("data-age-txt"))||{min:16,max:60});
  var min=r.min?Math.max(16,r.min):16,max=r.max?Math.min(60,r.max):60;
  if(a<min)return tpl(cfg("age_below","سنك أصغر من المطلوب، أقل سن للتقديم {min} سنة"),{min:min,max:max});
  if(a>max)return tpl(cfg("age_above","سنك أكبر من المطلوب، أكبر سن للتقديم {max} سنة"),{min:min,max:max});
  return ""}

 function nameParts(n){var w=String(n||"").trim().replace(/\s+/g," ").split(" ").filter(function(x){return x.length>0});var out=[];for(var i=0;i<w.length;i++){if(i+1<w.length&&/^(?:عبد|أبو|ابو|أم|ام)$/.test(w[i])){out.push(w[i]+" "+w[i+1]);i++}else{out.push(w[i])}}return out}
 function nameError(){var n=en.value.trim().replace(/\s+/g," ");if(nameParts(n).length<3)return cfg("name_invalid3","اكتب الاسم ثلاثي");return nameMismatch(n,btn.getAttribute("data-gender"),"المصنع ده")}
 function showField(i,id,m){setErr(id,m);i.classList.toggle("bad",!!m);i.setAttribute("aria-invalid",m?"true":"false")}
 en.addEventListener("input",function(){showField(en,"e_n",nameError())});en.addEventListener("blur",function(){showField(en,"e_n",nameError())});
 et.addEventListener("input",function(){var t=dg(et.value).replace(/[\s-]/g,"");showField(et,"e_t",EG.test(t)?"":cfg("phone_invalid","الرقم ناقص، اكتب رقم واتساب مصري صحيح"))});
 ea.addEventListener("input",function(){var a=dg(ea.value);showField(ea,"e_a",/^\d{1,2}$/.test(a)?ageMsg(+a):cfg("age_invalid","اكتب السن بالأرقام"))});
 btn.addEventListener("click",function(ev){
  ev.preventDefault();if(CFG.maintenance==="true"){setErr("e_n",CFG.maintenance_text);return}var n=en.value.trim().replace(/\s+/g," "),a=dg(ea.value),t=dg(et.value).replace(/[\s-]/g,"");
  if(nameError())return fail(en,"e_n",nameError());
  if(!/^\d{1,2}$/.test(a))return fail(ea,"e_a",cfg("age_invalid","اكتب السن بالأرقام"));
  if(ageMsg(+a))return fail(ea,"e_a",ageMsg(+a));
  if(!EG.test(t))return fail(et,"e_t",cfg("phone_invalid","الرقم ناقص، اكتب رقم واتساب مصري صحيح"));
  if(btn.getAttribute("data-multi")==="1"&&!pickedShift){setErr("e_s",cfg("shift_required","لازم تختار الوردية"));sp.classList.add("bad");sp.scrollIntoView({block:"center",behavior:"auto"});return}
  var shift=pickedShift?pickedShift.h:btn.getAttribute("data-shift"),pay=pickedShift?pickedShift.pay:btn.getAttribute("data-sal");
  var L=["الاسم: "+n,"السن: "+a,"رقم الواتساب: "+t,"المكان: "+btn.getAttribute("data-area"),"المصنع: "+btn.getAttribute("data-factory"),"الوردية: "+shift,"المرتب: "+pay];if(SRC)L.push("المصدر: "+SRC);
  var text=tpl(cfg('application_template',L.join("\n")),{name:n,age:a,phone:t,area:btn.getAttribute('data-area'),job:btn.getAttribute('data-factory'),shift:shift,salary:pay,company:CFG.company_name||'',source:SRC});if(SRC&&!text.includes(SRC))text+='\nالمصدر: '+SRC;
  var u="https://wa.me/"+(CFG.whatsapp||btn.getAttribute("data-phone"))+"?text="+encodeURIComponent(text);
  var transport=btn.getAttribute("data-notice");
  singleFormHandoff(document.getElementById("apply"),[["المصنع",btn.getAttribute("data-factory")],["المكان",btn.getAttribute("data-area")],["الوردية",shift],["الاسم",n],["السن",a],["رقم الواتساب",t],["المرتب",pay]],transport,u);
 });
}

/* نسخ إعلان الوظيفة */
var cad=document.getElementById("copyAd");
if(cad){cad.addEventListener("click",function(){
 var txt=cad.getAttribute("data-txt")||"";
 var done=function(){cad.textContent="✅ اتنسخ، ابعته في أي مكان";setTimeout(function(){cad.textContent="📋 انسخ إعلان الوظيفة"},2500)};
 if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(txt).then(done,done)}
 else{var ta=document.createElement("textarea");ta.value=txt;document.body.appendChild(ta);ta.select();try{document.execCommand("copy")}catch(e){}ta.remove();done()}
});}
})();
"""
    app_js += """
// القايمة الجانبية
(function(){
 var mb=document.getElementById("menuBtn"),dr=document.getElementById("drawer"),
     sc=document.getElementById("scrim"),dc=document.getElementById("drawerClose");
 function setD(o){if(!dr)return;dr.classList.toggle("open",o);sc.classList.toggle("open",o);document.body.classList.toggle("menu-open",o);mb.setAttribute("aria-expanded",o?"true":"false");dr.setAttribute("aria-hidden",o?"false":"true");if(o)dc.focus();else mb.focus()}
 function openD(){if(dr.classList.contains("open"))return;history.pushState(Object.assign({},history.state,{jgMenu:true}),"",location.href);setD(true)}
 function closeD(){if(!dr.classList.contains("open"))return;if(history.state&&history.state.jgMenu)history.back();else setD(false)}
 if(mb){mb.setAttribute("aria-expanded","false");mb.addEventListener("click",function(){if(dr.classList.contains("open"))closeD();else openD()})}
 if(dc)dc.addEventListener("click",closeD);
 var gb=document.getElementById("drawerGrab"),gx=document.getElementById("drawerGrabClose");
 if(gx)gx.addEventListener("click",closeD);
 if(gb){var gsY=0,gdY=0,gdrag=false;
 gb.addEventListener("pointerdown",function(e){if(!dr.classList.contains("open"))return;gdrag=true;gsY=e.clientY;gdY=0;dr.style.setProperty("transition","none","important");try{gb.setPointerCapture(e.pointerId)}catch(_){}});
 gb.addEventListener("pointermove",function(e){if(!gdrag)return;gdY=e.clientY-gsY;if(gdY<0)dr.style.setProperty("transform","translateY("+gdY+"px)","important");});
 var gend=function(){if(!gdrag)return;gdrag=false;dr.style.removeProperty("transition");dr.style.removeProperty("transform");if(gdY<-50)closeD();};
 gb.addEventListener("pointerup",gend);gb.addEventListener("pointercancel",gend);}
 if(sc)sc.addEventListener("click",closeD);
 window.addEventListener("popstate",function(e){setD(!!(e.state&&e.state.jgMenu))});
 window.addEventListener("pageshow",function(){setD(!!(history.state&&history.state.jgMenu))});
 document.addEventListener("keydown",function(e){if(e.key==="Escape")closeD()});
})();
"""
    app_js += """
// فتح فورم التقديم لو مخفية ورا زرار (أو من الزرار اللي تحت)
document.addEventListener("click",function(e){
 var b=e.target.closest("[data-reveal],a[href='#apply']"); if(!b)return;
 var sel=b.getAttribute("data-reveal")||b.getAttribute("href");
 var p=document.querySelector(sel); if(!p)return;
 e.preventDefault();
 p.classList.remove("hidden");
 p.scrollIntoView({behavior:"auto",block:"start"});
 if(b.hasAttribute("data-reveal"))b.style.display="none";
});
"""
    app_js = app_js.replace("__STATS_URL__", STATS_URL)
    with open(os.path.join(OUT, "app.js"), "w", encoding="utf-8") as f:
        f.write(app_js)
    admin_manifest={"id":"/jobs/apps/dashboard","name":"Job Gate Admin","short_name":"الإدارة","start_url":"./admin.html?app=dashboard","scope":"./admin.html","display":"standalone","lang":"ar","dir":"rtl","background_color":"#0a1428","theme_color":"#0a1428","icons":[{"src":"admin-icon-192.png","sizes":"192x192","type":"image/png"},{"src":"admin-icon-512.png","sizes":"512x512","type":"image/png"}]}
    with open(os.path.join(OUT,"admin-manifest.json"),"w",encoding="utf-8") as f:json.dump(admin_manifest,f,ensure_ascii=False)
    for app_key,app_label,app_hash in [('stats','الإحصائيات','analytics'),('applicants','المتقدمين','applicants')]:
        section_manifest=dict(admin_manifest)
        section_manifest.update(id='/jobs/apps/'+app_key,name='Job Gate '+app_label,short_name=app_label,start_url='./admin.html?app='+app_key+'#'+app_hash,icons=[{'src':app_key+'-icon-'+str(size)+'.png','sizes':str(size)+'x'+str(size),'type':'image/png'} for size in [192,512]])
        with open(os.path.join(OUT,'admin-'+app_key+'-manifest.json'),'w',encoding='utf-8') as f:json.dump(section_manifest,f,ensure_ascii=False)
    for size in [192,512]:shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","site",f"admin-icon-{size}.png"),os.path.join(OUT,f"admin-icon-{size}.png"))
    for app_key in ["stats","applicants"]:
        for size in [192,512]:shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","site",f"{app_key}-icon-{size}.png"),os.path.join(OUT,f"{app_key}-icon-{size}.png"))
    with open(os.path.join(OUT,"callcenter.html"),"w",encoding="utf-8") as f:f.write('<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><meta name="robots" content="noindex"><meta http-equiv="refresh" content="0;url=cc/"><title>Job Gate CC</title><script>location.replace("cc/")</script><a href="cc/">افتح نسخة CC</a></html>')
    legacy_cc={"id":"/jobs/apps/cc","name":"Job Gate CC","short_name":"Job Gate CC","start_url":"./cc/index.html?app=cc","scope":"./cc/","display":"standalone","icons":[{"src":"cc/icon-192.png","sizes":"192x192","type":"image/png"},{"src":"cc/icon-512.png","sizes":"512x512","type":"image/png"}]}
    with open(os.path.join(OUT,"manifest-cc.json"),"w",encoding="utf-8") as f:json.dump(legacy_cc,f,ensure_ascii=False)
    # Network-first caching replaces the old worker and labels offline copies.
    sw = r"""self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',e=>e.waitUntil((async()=>{try{for(const k of await caches.keys())await caches.delete(k)}catch(_){}try{await self.registration.unregister()}catch(_){}const cs=await self.clients.matchAll({type:'window'});cs.forEach(c=>{try{c.navigate(c.url)}catch(_){}})})()));
"""
    with open(os.path.join(OUT, "sw.js"), "w", encoding="utf-8") as f:f.write(sw)



def write_cc_jobs_page():
    """صفحة توظيف فريق تسويق الوظائف — نفس رسالة الواتساب بتاعة الصفحة القديمة"""
    cdir = os.path.join(OUT, "cc-jobs")
    os.makedirs(cdir, exist_ok=True)
    body = header("../", "main")
    body += r"""<div class="wrap"><a class="bc2" href="../index.html">→ رجوع للرئيسية</a></div>
<div class="wrap"><div class="hero-plain"><h1>📢 كول سنتر تسويق وظائف</h1>
<div class="sub2">فرصة كول سنتر تسويق وظائف لشغل مصانع، أونلاين من الموبايل بنظام العمولة</div></div></div>
<div class="wrap"><section class="panel recruitment-details"><h2>تفاصيل شغل فريق التوظيف</h2><img src="../recruitment-ad.webp" width="800" height="885" alt="مطلوب فريق توظيف أونلاين بالعمولة، نشر الإعلانات والتواصل مع العمال وتقديم الوظيفة المناسبة" style="display:block;width:100%;height:auto;border-radius:14px" loading="lazy"></section></div>
<div class="wrap"><div class="apply-panel" id="ccApply"><a class="form-close" href="../" aria-label="قفل التقديم والرجوع للرئيسية">✕</a>
<h2>📲 قدّم على واتساب</h2>
<div class="field"><label for="c_n">👤 الاسم<em class="req">*</em></label><input id="c_n" autocomplete="name" placeholder="اكتب اسمك"><small class="hint">اكتب اسمك الحقيقي</small></div>
<div class="field"><label for="c_a">🔢 السن<em class="req">*</em></label><input id="c_a" inputmode="numeric" maxlength="2" placeholder="مثال: 22"><small class="hint">اكتب سنك بالأرقام</small></div>
<div class="field"><label for="c_t">📞 رقم الواتساب اللي هتشتغل بيه<em class="req">*</em></label><input id="c_t" type="tel" inputmode="tel" maxlength="15" placeholder="01XXXXXXXXX"><small class="hint">اكتب رقم فيه واتساب</small></div>
<div class="field"><label for="c_x">💼 اشتغلت الشغل ده قبل كده؟<em class="req">*</em></label>
<select id="c_x"><option value="">— اختار —</option><option value="آه">آه</option><option value="لا">لا</option></select></div>
<div class="field" id="c_cw" hidden><label for="c_c">🏢 اسم الشركة اللي كنت شغال فيها</label><input id="c_c" placeholder="اسم الشركة"></div>

<div class="err" id="c_e"></div>
<button class="btn btn-wa" type="button" id="ccSend"><span class="waic">💬</span> قدّم دلوقتي</button>
</div></div>
<script>
(function(){
var $=function(i){return document.getElementById(i)};
if(!$('ccSend'))return;
var dg=function(s){return String(s||'').replace(/[٠-٩]/g,function(ch){return '٠١٢٣٤٥٦٧٨٩'.indexOf(ch)})};

function fieldError(id,msg){var f=$(id),e=$(id+'_error');if(!e){e=document.createElement('div');e.id=id+'_error';e.className='err';f.before(e)}e.textContent=msg;f.classList.toggle('bad',!!msg);f.setAttribute('aria-invalid',msg?'true':'false')}
function fail(id,msg){fieldError(id,msg);$(id).focus();$(id).scrollIntoView({block:'center',behavior:'auto'})}
function ccNameError(){var n=$('c_n').value.trim();return n.split(/\s+/).filter(function(w){return w.length>=2}).length<3?window.jgConfig('name_invalid','لازم تكتب اسمك ثلاثي'):''}
$('c_n').addEventListener('input',function(){fieldError('c_n',ccNameError())});
$('c_t').addEventListener('input',function(){fieldError('c_t',/^(?:\+?20|0)1[0125]\d{8}$/.test(dg(this.value).replace(/[\s-]/g,''))?'':window.jgConfig('phone_invalid','الرقم ناقص، اكتب رقم واتساب مصري صحيح'))});
$('c_x').onchange=function(){$('c_cw').hidden=this.value!=='آه';fieldError('c_x','')};
$('ccSend').onclick=function(){
 if(window.JG_CONFIG&&JG_CONFIG.maintenance==='true'){fieldError('c_n',JG_CONFIG.maintenance_text);return}
 var n=$('c_n').value.trim().replace(/\s+/g,' '),a=dg($('c_a').value.trim()),p=dg($('c_t').value.replace(/[\s-]/g,'')),x=$('c_x').value,c=$('c_c').value.trim();
 if(ccNameError())return fail('c_n',ccNameError());
 if(!/^\d{1,2}$/.test(a)||+a<1)return fail('c_a',window.jgConfig('age_invalid','اكتب السن بالأرقام'));
 if(!/^(?:\+?20|0)1[0125]\d{8}$/.test(p))return fail('c_t',window.jgConfig('phone_invalid','الرقم ناقص، اكتب رقم واتساب مصري صحيح'));
 if(!x)return fail('c_x','اختار آه أو لا');if(x==='آه'&&!c)return fail('c_c','اكتب اسم الشركة');
 ['c_n','c_a','c_t','c_x','c_c'].forEach(function(id){fieldError(id,'')});
 var L=['السلام عليكم، محتاج التفاصيل عن وظيفة مسوق بالعمولة (فريق التوظيف أونلاين)','الاسم: '+n,'السن: '+a,'رقم الواتساب: '+p,'اشتغلت الشغل ده قبل كده: '+x];if(x==='آه')L.push('الشركة: '+c);
 window.jgReviewScreen($('ccApply'),[['الاسم',n],['السن',a],['رقم الواتساب',p],['الوظيفة','كول سنتر تسويق وظائف'],['نظام الشغل','أونلاين من الموبايل'],['المقابل','بالعمولة'],['اشتغلت قبل كده؟',x],['الشركة',c]],'الشغل ده أونلاين من الموبايل، مفيش انتقال لمصنع ولا مواصلات.', 'https://wa.me/'+(JG_CONFIG.whatsapp||'__PHONE__')+'?text='+encodeURIComponent(window.jgTemplate(JG_CONFIG.cc_application_template||L.join('\n'),{name:n,age:a,phone:p,job:'كول سنتر تسويق وظائف',experience:x,previous_company:c,company:JG_CONFIG.company_name||''})));
};

})();
</script>"""
    body = body.replace("__PHONE__", PHONE)
    body += footer()
    desc = "كول سنتر تسويق وظائف، أونلاين من الموبايل بنظام العمولة لتوظيف عمال المصانع. قدّم على الواتساب."
    doc = layout("كول سنتر تسويق وظائف | " + SITE_NAME, desc, body, "../", "main",
                 SITE_BASE + "cc-jobs/", page_cls="pg-job", share_main=True)
    with open(os.path.join(cdir, "index.html"), "w", encoding="utf-8") as f:
        f.write(doc)

def write_seo_files(city_order, jobs_open):
    urls = [SITE_BASE, SITE_BASE + "cc-jobs/"]
    for c in city_order:
        urls.append(SITE_BASE + "regions/" + city_slug(c) + "/")
    for j in jobs_open:
        urls.append(SITE_BASE + "jobs/" + (j.get("__jid") or job_id(j)) + "/")
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    d = TODAY.strftime("%Y-%m-%d")
    for i, u in enumerate(urls):
        pri = "1.0" if i == 0 else ("0.8" if "/regions/" in u else "0.6")
        sm.append(f"<url><loc>{u}</loc><lastmod>{d}</lastmod><changefreq>daily</changefreq><priority>{pri}</priority></url>")
    sm.append("</urlset>")
    with open(os.path.join(OUT, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write("\n".join(sm))
    # نسخة تانية بنفس المحتوى على مسار جديد (لأن إدخال sitemap.xml في Search Console عالق على "Couldn't fetch")
    with open(os.path.join(OUT, "sitemap-jobs.xml"), "w", encoding="utf-8") as f:
        f.write("\n".join(sm))
    with open(os.path.join(OUT, "robots.txt"), "w", encoding="utf-8") as f:
        f.write("User-agent: *\nAllow: /\nDisallow: /cc/\nDisallow: /admin.html\nDisallow: /stats.html\nDisallow: /marketing.html\nDisallow: /callcenter.html\n\nSitemap: " + SITE_BASE + "sitemap.xml\n")

def assign_ids(jobs):
    seen = {}
    for j in jobs:
        base = job_id(j)
        n = seen.get(base, 0) + 1
        seen[base] = n
        j["__jid"] = base if n == 1 else f"{base}-{n}"

def write_compact_preview_trial():
    """Isolated WhatsApp thumbnail experiment; never changes the real homepage."""
    trial_url = SITE_BASE + "preview-compact-20261121.html"
    with open(os.path.join(OUT, "index.html"), encoding="utf-8") as f:
        trial = f.read()
    trial = trial.replace('<link rel="canonical" href="' + SITE_BASE + '">', '<link rel="canonical" href="' + trial_url + '">', 1)
    trial = trial.replace('<meta property="og:url" content="' + SITE_BASE + '">', '<meta property="og:url" content="' + trial_url + '">', 1)
    trial = trial.replace('</head>', '<meta name="robots" content="noindex,nofollow">\n</head>', 1)
    with open(os.path.join(OUT, "preview-compact-20261121.html"), "w", encoding="utf-8") as f:
        f.write(trial)
    shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "site", "jobs-preview-worker-compact-20261121.jpg"), os.path.join(OUT, "jobs-preview-worker-compact-20261121.jpg"))

def write_404_page():
    """صفحة 404 بالعربي بدل صفحة جيت هب الإنجليزية.
    جيت هب بيستخدم 404.html اللي في جذر الموقع لأي لينك مش موجود تحت /jobs/.
    مفيش أي لينك خارجي فيها — الزرار بيرجع على الرئيسية بس."""
    html = """<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>الصفحة دي مش موجودة | بوابة الوظائف</title>
<style>
*{box-sizing:border-box}
body{margin:0;min-height:100dvh;display:flex;align-items:center;justify-content:center;padding:22px;background:#e9eef7;color:#17376a;font-family:Tajawal,"Segoe UI",Tahoma,Arial,sans-serif;text-align:center}
.card{width:100%;max-width:420px;background:#fff;border:1px solid #cad4e1;border-radius:18px;padding:26px 20px 22px;box-shadow:0 10px 30px rgba(23,55,106,.08)}
.num{font-size:58px;font-weight:900;line-height:1;color:#245a9f;letter-spacing:2px}
h1{font-size:20px;margin:10px 0 6px}
p{margin:0 0 18px;font-size:14px;line-height:1.8;color:#5b6c80}
.btn{display:flex;align-items:center;justify-content:center;gap:8px;width:100%;min-height:52px;border-radius:14px;background:#245a9f;color:#fff;text-decoration:none;font-weight:900;font-size:15px}
.btn:active{opacity:.9}
.foot{margin-top:16px;font-size:12px;color:#5b6c80}
</style>
</head>
<body>
<div class="card">
<div class="num">404</div>
<h1>الصفحة دي مش موجودة</h1>
<p>يمكن الوظيفة دي اتقفلت أو اللينك قديم.<br>بس فيه وظايف تانية مفتوحة دلوقتي.</p>
<a class="btn" href="/jobs/">شوف الوظايف المتاحة</a>
<div class="foot">بوابة الوظائف</div>
</div>
</body>
</html>
"""
    with open(os.path.join(OUT, "404.html"), "w", encoding="utf-8") as f:
        f.write(html)


def main():
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "version.json"), "w", encoding="utf-8") as _vf: json.dump({"v": BUILD_STAMP}, _vf)
    load_dashboard_config()
    local_jobs = os.environ.get("JOBS_CSV")
    if local_jobs:
        with open(local_jobs, encoding="utf-8") as f:
            csv_text = f.read()
    else:
        csv_text = fetch_csv("الوظائف")
    jobs = load_jobs(csv_text)
    open_jobs = [j for j in visible_jobs(jobs) if not is_done(j)]
    done_jobs = [j for j in visible_jobs(jobs) if is_done(j)]
    assign_ids(open_jobs + done_jobs)
    print("rows:", len(jobs), "visible:", len(visible_jobs(jobs)), "open:", len(open_jobs))
    os.makedirs(OUT, exist_ok=True)
    write_static_files()
    write_404_page()
    shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","site","jobs-preview-worker-20261121.jpg"), os.path.join(OUT,"jobs-preview-worker-20261121.jpg"))
    shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","site","recruitment-ad.webp"),os.path.join(OUT,"recruitment-ad.webp"))
    write_cc_jobs_page()
    for old, target in [("callcenter.html","cc/"),("marketing.html","cc-jobs/")]:
        with open(os.path.join(OUT,old),"w",encoding="utf-8") as f:
            f.write(f'<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><script>location.replace("{target}"+location.search+location.hash)</script><title>بوابة الوظايف</title><a href="{target}">افتح الصفحة</a></html>')
    build_variant(open_jobs, "main", done_jobs)
    build_variant(open_jobs, "cc", done_jobs)
    write_compact_preview_trial()
    route_data=[{"name":j.get("المصنع"),"id":j["__jid"],"area":j.get("المنطقة"),"region":city_slug(city_of(j)),"legacyIndex":i} for i,j in enumerate(visible_jobs(jobs)) if j in open_jobs]
    route_script="""(function(){var rows=__DATA__,q=new URLSearchParams(location.search),base=document.body.getAttribute('data-prefix')||'',cc=location.pathname.indexOf('/cc/')>=0,raw=location.hash,match=null;function hid(n){var h=5381;for(var c of String(n))h=((h<<5)+h+c.charCodeAt(0))>>>0;return h.toString(36)}if(q.get('j'))match=rows.find(function(j){return hid(j.name)===q.get('j')});if(raw.indexOf('#f=')===0){try{var name=decodeURIComponent(raw.slice(3));match=rows.find(function(j){return j.name===name})}catch(e){}}var m=raw.match(/^#job(\d+)$/);if(m&&!match)match=rows.find(function(j){return j.legacyIndex===+m[1]});if(!match&&q.get('area')){var ar=rows.find(function(j){return j.area===q.get('area')});if(ar){location.replace(base+'regions/'+ar.region+'/');return}}if(match){var src=q.get('src');location.replace(base+'jobs/'+match.id+'/'+(src?'?src='+encodeURIComponent(src):''))}})();""".replace('__DATA__',json.dumps(route_data,ensure_ascii=False))
    for rt in [OUT,os.path.join(OUT,"cc")]:
        with open(os.path.join(rt,"legacy.js"),"w",encoding="utf-8") as f:f.write(route_script)
    order, _ = group_by_city(open_jobs)
    write_seo_files(order, open_jobs)
    n_pages = sum(len(files) for _, _, files in os.walk(OUT))
    print("files written:", n_pages)

if __name__ == "__main__":
    main()
