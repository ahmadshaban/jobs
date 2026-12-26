import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from data import is_makka_office, office_of
from build import build_job_page, detail_rows, job_card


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
            "المكتب": "Makka",
            "ملاحظات": "تنبيه عام · Makka - داخلي",
        }

        rendered = job_card(job, "../../")

        self.assertIn('class="office-logo"', rendered)
        self.assertIn('aria-hidden="true"', rendered)
        self.assertNotIn("makka", rendered.lower())

    def test_detail_page_logo_and_public_notes_are_sanitized(self):
        job = {
            "المصنع": "مصنع البلاستيك",
            "المنطقة": "السادات",
            "الفئة": "شباب",
            "المكتب": "Makka",
            "ملاحظات": "تنبيه عام · Makka - داخلي",
        }
        rows = detail_rows(job)
        self.assertIn("تنبيه عام", rows)
        self.assertNotIn("makka", rows.lower())
        self.assertNotIn("معلومات إضافية", rows)

        with tempfile.TemporaryDirectory() as root:
            build_job_page(job, root, "main", False)
            page = next(Path(root).glob("jobs/*/index.html")).read_text(encoding="utf-8")

        self.assertIn('class="office-logo"', page)
        self.assertNotIn("makka", page.lower())


if __name__ == "__main__":
    unittest.main()
