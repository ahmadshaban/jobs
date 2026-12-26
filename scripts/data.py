# -*- coding: utf-8 -*-
"""Shared data layer: fetch + parse the jobs Google Sheet (gviz CSV)."""
import csv, io, json, re, sys, urllib.request

SHEET_ID = "1UXAwDfIn3oxU68byv1I6dIrdQaKm2OXhhj7NoHlwRBU"  # الشيت الأساسي (مصدر الحقيقة)
PHONE = "201095237207"
SITE_BASE = "https://ahmadshaban.github.io/jobs/"
SITE_NAME = "بوابة الوظائف"
SITE_NAME_CC = "Job Gate CC"

EXPORT_GID = "0"  # تاب «الوظائف» (أول تاب في الشيت)

def _get_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": "jobgate-builder/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8")

def fetch_csv(sheet_name):
    """التصدير العادي (export?format=csv) بيرجّع القيم زي ما هي في الشيت.
    gviz بيرجّع بعض خلايا التواريخ فاضية (اتأكدنا 4 ديسمبر 2026: 5 صفوف)،
    فبنستخدمه fallback بس لو التصدير فشل."""
    try:
        text = _get_text("https://docs.google.com/spreadsheets/d/" + SHEET_ID +
                         "/export?format=csv&gid=" + EXPORT_GID)
        if text.count("\n") > 1:
            return text
    except Exception:
        pass
    return _get_text("https://docs.google.com/spreadsheets/d/" + SHEET_ID +
                     "/gviz/tq?tqx=out:csv&headers=1&sheet=" + urllib.parse.quote(sheet_name))

def load_jobs(csv_text):
    rows = list(csv.reader(io.StringIO(csv_text)))
    if not rows:
        return []
    headers = [h.strip() for h in rows[0]]
    jobs = []
    for raw in rows[1:]:
        if not any(c.strip() for c in raw):
            continue
        j = {headers[i]: (raw[i] if i < len(raw) else "").strip() for i in range(len(headers))}
        jobs.append(j)
    return jobs

AR_DIGITS = "٠١٢٣٤٥٦٧٨٩"
def num_of(s):
    t = str(s or "")
    t = "".join(str(AR_DIGITS.index(d)) if d in AR_DIGITS else d for d in t)
    t = t.replace(",", "")
    m = re.search(r"\d+(\.\d+)?", t)
    return float(m.group(0)) if m else 0

def is_done(j):
    return "مكتمل" in (j.get("الحالة") or "")

def is_urgent(j):
    return bool(re.search(r"عاجل|الأكثر تقديم", j.get("الحالة") or ""))

NEW_DAYS = 7

def parse_day(value):
    """يقرا أي شكل تاريخ ممكن يطلع من الشيت:
    2026-12-03 / 2026-12-03 00:50:00 / 03/12/2026 / 3/12 (من غير سنة) / أرقام عربية."""
    import datetime
    t = str(value or "")
    t = "".join(str(AR_DIGITS.index(ch)) if ch in AR_DIGITS else ch for ch in t).strip()
    if not t:
        return None
    m = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", t)
    if m:
        try:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = re.match(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", t)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            y += 2000
        try:
            return datetime.date(y, mo, d)
        except ValueError:
            try:
                return datetime.date(y, d, mo)
            except ValueError:
                return None
    m = re.match(r"^(\d{1,2})[-/.](\d{1,2})$", t)
    if m:
        try:
            return datetime.date(datetime.date.today().year, int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    return None

def days_since(value, today=None):
    import datetime
    d = parse_day(value)
    if not d:
        return None
    return ((today or datetime.date.today()) - d).days

def is_new(j, today):
    n = days_since(j.get("تاريخ الإضافة"), today)
    return n is not None and -1 <= n < NEW_DAYS

def is_edited(j, today):
    """اتعدل خلال الأسبوع ومش جديد — الجديد بيغلب التعديل."""
    if is_new(j, today):
        return False
    n = days_since(j.get("آخر تعديل"), today)
    return n is not None and -1 <= n < NEW_DAYS

def is_daily(j):
    return (j.get("قبض يومي") or "").strip() == "نعم"

def office_of(j):
    office = str(j.get("المكتب") or "").strip()
    if office:
        return office
    return "Makka" if re.search(r"makka", str(j.get("ملاحظات") or ""), re.IGNORECASE) else ""

def is_makka_office(j):
    return office_of(j).casefold() == "makka"

def parse_shifts(txt):
    out = []
    for line in str(txt or "").split("\n"):
        parts = [p.strip() for p in line.split("|")]
        parts = [p for p in parts]
        if not parts or not parts[0]:
            continue
        s = {"h": parts[0], "p30": "", "p26": "", "done": False}
        for x in parts[1:]:
            if x == "مكتمل":
                s["done"] = True
                continue
            m = re.match(r"^(30|26)\s*يوم\s*:\s*(.*)$", x)
            if m:
                s["p" + m.group(1)] = m.group(2).strip()
        if s["h"] or s["p30"] or s["p26"]:
            out.append(s)
    return out

AR2EN = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

def split_contact(raw):
    """يفصل اسم المسؤول عن الرقم وينضّف الرقم ليكون أرقام فقط.
    أي رقم ناقص أو وهمي (زي 00000) يرجّع رقم الموقع بدل رابط اتصال مكسور."""
    s = str(raw or "").translate(AR2EN).strip()
    name = ""
    m = re.match(r"^([^\d]{2,}?)\s*[:\-–]\s*(.+)$", s)
    if m:
        name = m.group(1).strip(" :،-–")
        s = m.group(2)
    d = re.sub(r"\D", "", s)
    if len(d) < 8 or len(set(d)) == 1:
        d = PHONE
    if d.startswith("20") and len(d) == 12:
        d = "0" + d[2:]
    if len(d) == 10 and d.startswith("1"):
        d = "0" + d
    return name, d

def parse_contacts(j):
    out = []
    if j.get("أرقام التواصل"):
        for line in str(j["أرقام التواصل"]).split("\n"):
            p = [x.strip() for x in line.split("|")]
            if len(p) > 1 and p[1]:
                name, phone = split_contact(p[1])
                out.append({"name": p[0] or name, "phone": phone})
            elif p[0]:
                name, phone = split_contact(p[0])
                out.append({"name": name, "phone": phone})
    return out

P30, P26 = "مرتب 30 يوم", "مرتب 26 يوم"
def pays(j):
    a = []
    if j.get(P30): a.append(("30 يوم عمل", j[P30]))
    if j.get(P26): a.append(("26 يوم عمل + 4 أيام إجازة", j[P26]))
    return a

def is_multi(j):
    return bool(parse_shifts(j.get("الورديات") or ""))

def pay_score(j):
    cands = [j.get(P30, ""), j.get(P26, ""), j.get("المرتب", "")]
    for s in parse_shifts(j.get("الورديات") or ""):
        cands += [s["p30"], s["p26"]]
    m = 0
    for x in cands:
        n = num_of(x)
        if n and re.search(r"اليوم|يومي|يومية", str(x)):
            n *= 26
        if n > m: m = n
    return m

def hours_only(v):
    s = str(v or "").strip()
    m = re.match(r"(\d{1,2})\s*ساعة", s) or re.match(r"(\d{1,2})\s*ساعات", s)
    if m: return m.group(1) + " ساعة"
    return s or "مش محدد"

def city_name(j):
    return re.sub(r"\s*\(.*?\)\s*", " ", str(j.get("المنطقة") or "")).strip()

def job_id(j):
    h = 5381
    for ch in str(j.get("المصنع") or ""):
        h = ((h << 5) + h + ord(ch)) & 0xFFFFFFFF
    return base36(h)

def base36(n):
    chars = "0123456789abcdefghijklmnopqrstuvwxyz"
    if n == 0: return "0"
    out = ""
    while n:
        n, r = divmod(n, 36)
        out = chars[r] + out
    return out

def manual_order(j):
    try:
        return float(j.get("الترتيب") or "nan")
    except ValueError:
        pass
    if (j.get("تثبيت") or "").strip() == "نعم":
        return 0.0
    return None

def rank(j):
    if is_done(j): return 2
    return 0 if manual_order(j) is not None else 1

def visible_jobs(jobs):
    return [j for j in jobs if (j.get("ظاهر؟") or "نعم").strip() != "لا" and j.get("المصنع")]

def sort_jobs(jobs, today=None):
    """الترتيب: مجموعة الجديد الأول (الأحدث إضافة الأول)، بعدها مجموعة المعدّل
    (الأحدث تعديل الأول)، بعدها الباقي بنفس ترتيب القايمة القديم."""
    import datetime
    t = today or datetime.date.today()
    def key(j):
        mo = manual_order(j)
        mo_v = mo if mo is not None else 0
        if is_new(j, t):
            n = days_since(j.get("تاريخ الإضافة"), t)
            return (0, n if n is not None else 99, rank(j), mo_v)
        if is_edited(j, t):
            n = days_since(j.get("آخر تعديل"), t)
            return (1, n if n is not None else 99, rank(j), mo_v)
        return (2, rank(j), mo_v, -pay_score(j) if rank(j) == 1 else 0)
    return sorted(jobs, key=key)

CITY_SLUGS = [
    (r"الأمن|الحراسة|امن|حراسة", "security", "الأمن والحراسة"),
    (r"أكتوبر|اكتوبر", "6-october", "6 أكتوبر"),
    (r"العاشر|رمضان", "10th-ramadan", "العاشر من رمضان"),
    (r"السادات", "sadat", "السادات"),
    (r"بدر", "badr", "مدينة بدر"),
    (r"العبور", "obour", "العبور"),
]
def city_slug(city):
    for pat, slug, name in CITY_SLUGS:
        if re.search(pat, city):
            return slug + "-daily" if "قبض يومي" in city else slug
    return "area-" + base36(abs(hash(city)) % 36**4)

def group_by_city(jobs):
    groups = {}
    order = []
    for j in jobs:
        c = city_name(j)
        for pat, slug, canon in CITY_SLUGS:
            if re.search(pat, c):
                c = canon
                break
        if c not in groups:
            groups[c] = []
            order.append(c)
        groups[c].append(j)
    REGION_PRIORITY = {"العاشر من رمضان": 0, "6 أكتوبر": 1, "السادات": 2}
    order.sort(key=lambda c: (REGION_PRIORITY.get(c, 3), -len(groups[c])))
    return order, groups
