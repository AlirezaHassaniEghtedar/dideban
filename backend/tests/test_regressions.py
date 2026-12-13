"""Synthetic regression inputs. Never use these in the live catalog."""
import gzip
import io
import unittest
from pathlib import Path
from unittest.mock import patch

from app.net import FetchError, fetch, request
from app.processing import assess, document


class AcquisitionRegression(unittest.TestCase):
    def setUp(self):
        self.source = {"host": "example.org", "path_prefix": "/", "delay_seconds": 2}
        self.url = "https://example.org/notices/1"
        self.addCleanup(patch.stopall)
        patch("app.net.time.sleep").start()

    def test_missing_robots_permits_reviewed_path(self):
        with patch("app.net.request", side_effect=[(404, {}, b""), (200, {}, b"page")]):
            self.assertEqual(fetch(self.url, self.source, "Dideban/0.1")[2], b"page")

    def test_robots_alias_redirect_and_html_wrapper(self):
        responses = [(301, {"location": "https://www.example.org/robots.txt"}, b""),
                     (200, {"content-type": "text/html"}, b"<pre>User-agent: *\nDisallow: /private</pre>"),
                     (200, {}, b"page")]
        with patch("app.net.request", side_effect=responses):
            self.assertEqual(fetch(self.url, self.source, "Dideban/0.1")[2], b"page")

    def test_unreachable_robots_defers_document(self):
        with patch("app.net.request", return_value=(503, {}, b"")) as call:
            with self.assertRaisesRegex(FetchError, "robots_http_503") as caught:
                fetch(self.url, self.source, "Dideban/0.1")
        self.assertTrue(caught.exception.retryable)
        self.assertEqual(call.call_count, 1)

    def test_gzip_is_bounded_by_decoded_bytes(self):
        with patch("app.net.PublicHTTPS") as connection:
            response = connection.return_value.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.getheaders.return_value = [("Content-Encoding", "gzip")]
            for size in (28, 100):
                response.read1.side_effect = io.BytesIO(gzip.compress(b"x" * size)).read1
                if size == 28:
                    self.assertEqual(request(self.url, "Dideban/0.1", max_bytes=30)[2], b"x" * size)
                else:
                    with self.assertRaisesRegex(FetchError, "size_limit"):
                        request(self.url, "Dideban/0.1", max_bytes=30)


class ExtractionRegression(unittest.TestCase):
    def test_cms_content_without_main(self):
        html = """<html><head><meta property="og:title" content="فراخوان دانشگاه"></head>
        <body><nav>راهنما</nav><div class="entry-content"><h1>عنوان پیش‌فرض</h1>
        <p>مهلت ثبت نام تا پایان ۲۵ دی‌ماه ۱۴۰۵</p></div></body></html>"""
        title, lines, _, _ = document("https://example.org/notice", "text/html", html.encode())
        self.assertEqual(title, "فراخوان دانشگاه")
        self.assertIn("مهلت ثبت نام تا پایان ۲۵ دی‌ماه ۱۴۰۵", lines)

    def test_synthetic_cms_fixtures(self):
        cases = {
            "wordpress": ("فراخوان آزمایشی امریه", "amriyeh"),
            "joomla": ("اطلاعیه آزمایشی", "amriyeh"),
            "university": ("فراخوان آزمایشی پذیرش", "research-replacement"),
        }
        for cms, (heading, category) in cases.items():
            with self.subTest(cms=cms):
                body = Path(__file__).with_name("fixtures").joinpath(f"{cms}_notice.html").read_bytes()
                title, lines, _, _ = document("https://example.org/notice", "text/html", body)
                result = assess(title, lines, html=True, primary=True, auto_publish=True)
                self.assertEqual((title, result.category), (heading, category))
                self.assertEqual(result.deadline.isoformat(), "2027-01-15")

    def test_body_classification_and_exact_named_date(self):
        lines = ["فراخوان جذب سرباز امريه دانشگاه", "مهلت اعلام شد",
                 "آخرین مهلت تا پایان ۲۵ دی‌ماه ۱۴۰۵"]
        result = assess("اطلاعیه دانشگاه", lines, html=True, primary=True, auto_publish=True)
        self.assertEqual(result.category, "amriyeh")
        self.assertEqual(result.decision, "published")
        self.assertEqual(result.evidence["deadline"], "۲۵ دی‌ماه ۱۴۰۵")

    def test_partial_deadline_requires_review(self):
        result = assess("فراخوان جذب امریه", ["آخرین مهلت تا پایان دی ۱۴۰۵"],
                        html=True, primary=True, auto_publish=True)
        self.assertEqual(result.decision, "review")
        self.assertIsNone(result.deadline)
        self.assertEqual(result.deadline_precision, "month")

    def test_explicit_fields_keep_the_matching_quote(self):
        result = assess("فراخوان جذب امریه",
                        ["شهر: تبریز", "مقطع تحصیلی: کارشناسی ارشد", "رشته تحصیلی: مهندسی برق",
                         "مدت پروژه: ۱۲ ماه", "میزان کسری خدمت: ۳ ماه", "مهلت تا ۱۴۰۵/۱۰/۲۵"],
                        html=True, primary=True, auto_publish=True)
        self.assertEqual(result.fields["city"], "تبریز")
        self.assertEqual(result.fields["degree"], "کارشناسی ارشد")
        self.assertEqual(result.fields["duration"], "۱۲ ماه")
        self.assertEqual(result.fields["reduction"], "۳ ماه")
        self.assertEqual(result.evidence["major"], "رشته تحصیلی: مهندسی برق")

    def test_jalali_leap_boundaries(self):
        def check(line):
            return assess("فراخوان امریه", [line], html=True, primary=True, auto_publish=True)

        self.assertEqual(check("حداکثر تا ۳۰ اسفند ۱۳۹۹").deadline.isoformat(), "2021-03-20")
        self.assertEqual(check("حداکثر تا ۳۰ اسفند ۱۴۰۰").decision, "review")
        self.assertEqual(check("تا تاریخ ١٤٠٥-١٠-٢٥").deadline.isoformat(), "2027-01-15")
