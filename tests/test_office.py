import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from data import is_makka_office, office_of
from build import build_job_page, detail_rows, fmt_hero_sal, job_card


class OfficeTests(unittest.TestCase):
    def test_office_value_and_notes_fallback(self):
        self.assertEqual(office_of({"المكتب": "  Cairo  "}), "Cairo")
        self.assertEqual(office_of({"ملاحظات": "Other · mAkKa - internal office"}), "Makka")
        self.assertEqual(office_of({"ملاحظات": "ordinary note"}), "")
        self.assertTrue(is_makka_office({"المكتب": " Makka "}))
        self.assertFalse(is_makka_office({"المكتب": "Cairo", "ملاحظات": "Makka"}))

    def test_card_has_secret_logo_without_internal_office_text(self):
        job = {
            "المصنع": "مصنع البلاستيك",
            "المنطقة": "السادات",
            "الفئة": "شباب",
            "ملاحظات": "تنبيه عام · Makka - تبع شركة مكه أو الفا",
        }

        rendered = job_card(job, "../../")

        self.assertIn('<div class="job-title"><h3>مصنع البلاستيك</h3>', rendered)
        self.assertNotIn('<div class="job-title"><svg', rendered)
        self.assertIn('<div class="card-mark"><span class="office-mark" aria-hidden="true">M</span></div>', rendered)
        # العلامة آخر حاجة جوه الكارت، بعد زرار التقديم
        self.assertLess(rendered.index('apply-hint'), rendered.index('card-mark'))
        self.assertNotIn("makka", rendered.lower())

    def test_detail_page_logo_and_public_notes_are_sanitized(self):
        job = {
            "المصنع": "مصنع البلاستيك",
            "المنطقة": "السادات",
            "الفئة": "شباب",
            "ملاحظات": "تنبيه عام · Makka - تبع شركة مكه أو الفا",
        }
        rows = detail_rows(job)
        self.assertIn("تنبيه عام", rows)
        self.assertNotIn("makka", rows.lower())
        self.assertNotIn("معلومات إضافية", rows)

        with tempfile.TemporaryDirectory() as root:
            build_job_page(job, root, "main", False)
            page = next(Path(root).glob("jobs/*/index.html")).read_text(encoding="utf-8")

        self.assertIn('class="office-mark"', page)
        self.assertIn('hero-mark', page)
        self.assertNotIn('class="hero-title"><svg', page)
        self.assertRegex(page, r'style\.css\?v=\d{8}[a-z]')
        self.assertNotIn("makka", page.lower())

    def test_card_uses_monthly_breakdown_total_and_month_label(self):
        """كارت الوظيفة لازم يستخدم نفس قاعدة الهيرو: مجموع البريك داون، ولابل «في الشهر» لو فيه مرتب شهري."""
        job = {
            "المصنع": "مصنع بطاطس",
            "المنطقة": "6 أكتوبر",
            "الفئة": "شباب",
            "المرتب": "12000 ج (10000 + 2000)",
            "مرتب 30 يوم": "1200 ج (10000 + 2000)",
            "قبض يومي": "نعم",
        }
        rendered = job_card(job, "../../")
        self.assertIn('<b>12,000 ج (10,000 + 2,000)</b>', rendered)
        self.assertIn('<small>في الشهر</small>', rendered)
        self.assertNotIn('<small>اليومية</small>', rendered)

        daily = {"المصنع": "مصنع المكرونة", "المنطقة": "العاشر من رمضان", "الفئة": "شباب",
                 "المرتب": "550 ج يوميًا", "قبض يومي": "نعم"}
        self.assertIn('<small>اليومية</small>', job_card(daily, "../../"))

    def test_detail_hero_uses_monthly_breakdown_total(self):
        salary = "12000 ج (10000 + 2000)"
        self.assertEqual(fmt_hero_sal(salary), "12,000 ج (10,000 + 2,000)")
        job = {
            "المصنع": "مصنع بطاطس",
            "المنطقة": "6 أكتوبر",
            "الفئة": "شباب",
            "المرتب": salary,
            "قبض يومي": "نعم",
        }

        with tempfile.TemporaryDirectory() as root:
            build_job_page(job, root, "main", False)
            page = next(Path(root).glob("jobs/*/index.html")).read_text(encoding="utf-8")

        self.assertIn('<small>المرتب</small>', page)
        self.assertIn('<div class="big">12,000 ج (10,000 + 2,000)</div>', page)
        self.assertNotIn('<small>اليومية</small>', page)


if __name__ == "__main__":
    unittest.main()
