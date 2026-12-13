from app import net
from app.processing import assess, document


def test_robots_reports_winning_rule():
    rules = [("disallow", "/news"), ("allow", "/news/civilian"), ("disallow", "/news/civilian")]
    assert net.robots_rule("https://example.org/news/civilian/1", rules) == ("allow", "/news/civilian")
    assert net.robots_rule("https://example.org/other", rules) is None


def test_deadline_with_time_and_day_of_week_keeps_year_unknown():
    result = assess("فراخوان جذب نیروی امریه",
                    ["متقاضیان می‌توانند تا ساعت ۱۶ روز دوشنبه، ۲۵ دی‌ماه سال جاری ثبت‌نام کنند."],
                    html=True, primary=True, auto_publish=True)
    assert result.deadline is None
    assert result.evidence["deadline"] == "۲۵ دی‌ماه"
    assert result.public_date_review


def test_public_date_review_requires_unambiguous_primary_notice():
    def rating(title, lines, primary=True):
        return assess(title, lines, html=True, primary=primary, auto_publish=True)

    title = "فراخوان جذب امریه دانشگاه"
    assert rating(title, ["ثبت‌نام طبق فراخوان دانشگاه انجام می‌شود."]).public_date_review
    assert not rating(title, ["ثبت‌نام"], primary=False).public_date_review
    assert not rating("فهرست فراخوان‌های امریه", [title]).public_date_review
    assert not rating(title, ["مهلت تا ۳۰ اسفند ۱۴۰۰"]).public_date_review
    assert not rating(title, ["مهلت تا ۱۴۰۵/۱۰/۲۵", "مهلت تا ۱۴۰۵/۱۰/۲۶"]).public_date_review
    assert not rating(title, ["مهلت ثبت‌نام ۱۴۰۵/۱۰/۲۵ لغو شد"]).public_date_review


def test_notice_link_survives_a_long_archive_navigation():
    navigation = "".join(f'<a href="/other/{index}">خبر عمومی</a>' for index in range(110))
    body = f'<nav>{navigation}</nav><main><a href="/notice.pdf">فراخوان جذب سرباز امریه</a></main>'
    _, _, links, _ = document("https://example.org/notices", "text/html", body.encode())
    assert links[0] == "https://example.org/notice.pdf"
