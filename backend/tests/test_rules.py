import os
import socket
import unittest
from importlib.util import find_spec
from io import BytesIO
from unittest.mock import patch

from app.net import (
    FetchError,
    addresses,
    allowed_by_robots,
    canonical,
    in_scope,
    robots_permissions,
)
from app.processing import assess, document


class RulesTest(unittest.TestCase):
    def test_url_canonicalization(self):
        self.assertEqual(
            canonical("https://Example.ORG/notices?n=23&utm_medium=rss#notice"),
            "https://example.org/notices?n=23",
        )
        self.assertTrue(in_scope("https://example.org/notices/24", "example.org", "/notices"))
        self.assertFalse(in_scope("https://example.org/notices-old", "example.org", "/notices"))
        with self.assertRaises(FetchError):
            canonical("https://example.org/notices?token=placeholder")

    def test_robots(self):
        rules = robots_permissions(b"User-agent: *\nDisallow: /notices/*\nAllow: /notices/open$\n", "Dideban/0.1")
        self.assertTrue(allowed_by_robots("https://example.org/notices/open", rules))
        self.assertFalse(allowed_by_robots("https://example.org/notices/closed", rules))
        self.assertFalse(allowed_by_robots("https://example.org/notices/open?cycle=2", rules))

    def test_network_policy_rejects_nonpublic_results(self):
        for ip in ("127.0.0.1", "10.0.0.2", "169.254.1.2", "224.0.0.1", "::1"):
            endpoint = (ip, 443)
            answer = (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", endpoint)
            with self.subTest(address=ip), patch("app.net.socket.getaddrinfo", return_value=[answer]):
                with self.assertRaisesRegex(FetchError, "nonpublic_address"):
                    addresses("example.org", 443)

    def test_persian_evidence_and_conflict(self):
        source = dict(html=True, primary=True, auto_publish=True)
        title = "فراخوان جذب امريه دانشگاه آزمايشی"
        line = "مهلت ثبت‌نام:۱۴۰۵/۱۰/۰۵"
        result = assess(title, [line], **source)
        self.assertEqual(result.decision, "published")
        self.assertEqual(result.deadline.isoformat(), "2026-12-26")
        self.assertEqual(result.evidence["deadline"], "۱۴۰۵/۱۰/۰۵")
        self.assertEqual(assess(title, [line, "مهلت ثبت نام تا ۱۴۰۵/۱۰/۰۶"], **source).decision, "review")
        self.assertEqual(assess(title, ["مهلت ثبت نام تا ۱۴۰۵/۱۲/۳۰"], **source).decision, "review")
        self.assertEqual(assess("راهنمای ثبت نام امریه", [line], **source).decision, "review")
        self.assertEqual(assess("بورسیه دانشگاه", [line], **source).decision, "irrelevant")

    def test_sitemap_and_rss(self):
        base = "https://example.org/"
        rss = b"<rss><channel><item><link>https://example.org/news?item=3</link></item></channel></rss>"
        self.assertEqual(document(base, "application/rss+xml", rss)[2], [base + "news?item=3"])
        xml = b"<urlset><url><loc>https://example.org/archive</loc></url></urlset>"
        self.assertEqual(document(base, "application/xml", xml)[2], [base + "archive"])

    @unittest.skipUnless(find_spec("pypdf"), "requires the PDF runtime dependency")
    def test_pdf_text(self):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

        writer = PdfWriter()
        page = writer.add_blank_page(100, 100)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        })
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 10 Tf 10 30 Td (Synthetic PDF) Tj ET")
        page[NameObject("/Contents")] = writer._add_object(stream)
        handle = BytesIO()
        writer.write(handle)
        with patch.dict(os.environ):
            os.environ.pop("PYTHONPATH", None)
            title, lines, _, route = document("https://example.org/sample.pdf", "application/pdf", handle.getvalue())
        self.assertEqual((title, lines, route), ("Synthetic PDF", ["Synthetic PDF"], "pdf"))


if __name__ == "__main__":
    unittest.main()
