"""Controlled integration test. Use a new disposable database named dideban_test."""
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import jdatetime
from app.main import app
from app.net import FetchError
from app.pipeline import TEHRAN, claim, engine, execute, migrate, process, schedule
from app.sources import Source, save_source
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url


@unittest.skipUnless(os.getenv("DIDEBAN_TEST_DATABASE_URL"), "requires an isolated PostgreSQL database")
class PipelineTest(unittest.TestCase):
    def test_fixture_trace(self):
        url = os.environ["DIDEBAN_TEST_DATABASE_URL"]
        if not (make_url(url).database or "").startswith("dideban_test"):
            self.fail("The integration test requires an empty database with a dideban_test prefix")
        env = {"DATABASE_URL": url, "DIDEBAN_CRAWLER_CONTACT": "fixture@example.org",
               "DIDEBAN_ADMIN_TOKEN": "a-synthetic-token-for-the-controlled-test", "BRAVE_ENABLED": "0"}
        with patch.dict(os.environ, env):
            db = engine()
            self.addCleanup(db.dispose)
            migrate(db)
            now = datetime.now(timezone.utc)
            today = now.astimezone(TEHRAN).date()
            with db.begin() as conn:
                if execute(conn, "SELECT count(*) FROM cycles").scalar():
                    self.fail("Use a new disposable integration database")
                source = execute(conn, """
                    INSERT INTO sources(host,entry_url,path_prefix,organization,policy_url,policy_notes,
                        reviewed_until,primary_source,auto_publish,interval_seconds,delay_seconds,next_due)
                    VALUES ('example.org','https://example.org/notices','/notices','ناشر آزمایشی',
                        'https://example.org/policy','Synthetic fixture',:review,true,true,1800,2,:due)
                    RETURNING id
                """, review=today + timedelta(days=10), due=now).scalar_one()
            self.assertTrue(schedule(db, now))
            self.assertFalse(schedule(db, now))
            worker = uuid4()
            index = claim(db, worker)
            self.assertEqual(index["source_id"], source)
            index_html = b'<main><h1>Index</h1><a href="/notices/1">Notice</a><a href="https://example.net/2">Unknown</a></main>'
            with patch("app.pipeline.fetch", return_value=(index["target"], {"content-type": "text/html"}, index_html)):
                process(db, index)
            notice = claim(db, worker)
            self.assertEqual(notice["kind"], "notice")
            with db.begin() as conn:
                self.assertEqual(execute(conn, "SELECT count(*) FROM candidates").scalar(), 2)
                execute(conn, "UPDATE jobs SET lease_until=now()-interval '1 second' WHERE id=:id", id=notice["id"])
            recovered = claim(db, uuid4())
            self.assertEqual(recovered["id"], notice["id"])
            self.assertEqual(recovered["attempts"], 2)
            deadline = jdatetime.date.fromgregorian(date=today + timedelta(days=4)).strftime("%Y/%m/%d")
            notice_html = f'<article><h1>فراخوان جذب امریه آزمایشی</h1><p>مهلت ثبت نام {deadline}</p></article>'.encode()
            mocked_response = (notice["target"], {"content-type": "text/html"}, notice_html)
            with patch("app.pipeline.fetch", return_value=mocked_response):
                process(db, recovered)
                process(db, notice)
            self.assertIsNone(claim(db, worker))
            with TestClient(app) as client:
                ready = client.get("/health/ready")
                self.assertEqual(ready.status_code, 200, ready.text)
                findings = client.get("/api/v1/opportunities", params={"q": "امريه"}).json()["items"]
                self.assertEqual(len(findings), 1)
                notice_id = findings[0]["id"]
                detail = client.get(f"/api/v1/opportunities/{notice_id}")
                self.assertEqual(detail.json()["evidence"]["deadline"], deadline)
                self.assertIn("دیده‌بان خدمت", client.get("/").text)
                self.assertEqual(client.get(f"/opportunity/{notice_id}").status_code, 200)
                self.assertEqual(client.get("/api/v1/admin/status").status_code, 401)
                headers = {"Authorization": "Bearer " + env["DIDEBAN_ADMIN_TOKEN"]}
                self.assertEqual(client.get("/api/v1/admin/status", headers=headers).json()["queue"], {"done": 2})
                self.assertEqual(client.get("/api/v1/freshness").json()["reason"], "active_notices")
                self.assertTrue(schedule(db, now + timedelta(minutes=30)))
                failed_index = claim(db, worker)
                with patch("app.pipeline.fetch", side_effect=FetchError("http_429", True, 3600)):
                    process(db, failed_index)
                with db.connect() as conn:
                    retry = execute(conn, "SELECT state,last_error FROM jobs WHERE id=:id",
                                    id=failed_index["id"]).one()
                    self.assertEqual(retry, ("queued", "http_429"))
                    self.assertTrue(execute(conn, """
                        SELECT cooldown_until > now() FROM sources WHERE id=:id
                    """, id=source).scalar())
                with db.begin() as conn:
                    execute(conn, "UPDATE opportunities SET deadline=:old", old=today - timedelta(days=1))
                self.assertEqual(client.get("/api/v1/freshness").json()["active_count"], 0)
                status = client.get("/api/v1/freshness").json()
                self.assertEqual(status["reason"], "no_active_notices")
                self.assertEqual(status["sources"][0]["last_error"], "http_429")
                self.assertEqual(len(client.get("/api/v1/opportunities?status=expired").json()["items"]), 1)
                self.assertIn("آرشیو اطلاعیه‌ها", client.get("/?status=expired").text)
                with db.begin() as conn:
                    execute(conn, "UPDATE opportunities SET state='review'")
                review_item = client.get("/api/v1/admin/review", headers=headers).json()["items"][0]
                endpoint = f"/api/v1/admin/opportunities/{notice_id}/moderate"
                approval = {"document_id": review_item["document_id"], "decision": "approve",
                            "reason": "Controlled source evidence review"}
                self.assertEqual(client.post(endpoint, json=approval, headers=headers).json()["state"], "published")
                self.assertEqual(client.post(endpoint, json=approval, headers=headers).status_code, 409)
                self.assertEqual(client.post(
                    endpoint, json={**approval, "decision": "retract"}, headers=headers
                ).json()["state"], "retracted")
                self.assertEqual(client.get(f"/api/v1/opportunities/{notice_id}").status_code, 404)
                with db.connect() as conn:
                    self.assertEqual(execute(conn, "SELECT count(*) FROM moderation").scalar(), 2)
                catalog_source = {
                    "entry_url": "https://example.net/rss", "allowed_path_prefixes": ["/rss", "/articles"],
                    "organization": "Synthetic publisher", "organization_type": "fixture",
                    "policy_url": "https://example.net/policy", "policy_notes": "Controlled fixture",
                    "reviewed_until": (today + timedelta(days=10)).isoformat(),
                    "enabled": True, "policy_status": "approved",
                }
                source_endpoint = "/api/v1/admin/sources"
                self.assertEqual(client.post(source_endpoint, json=catalog_source).status_code, 401)
                self.assertEqual(client.post(source_endpoint, headers=headers, json={
                    **catalog_source, "allowed_path_prefixes": ["/articles"]
                }).status_code, 422)
                self.assertEqual(client.post(source_endpoint, headers=headers, json={
                    **catalog_source, "policy_status": "pending"
                }).status_code, 422)
                added = client.post(source_endpoint, headers=headers, json=catalog_source)
                self.assertEqual(added.status_code, 200, added.text)
                added_id = added.json()["id"]
                run_path = f"{source_endpoint}/{added_id}/crawl"
                self.assertEqual(client.post(run_path, headers=headers, json={
                    "url": "https://example.net/other"
                }).status_code, 422)
                queued = client.post(run_path, headers=headers, json={
                    "url": "https://example.net/articles/1"
                })
                self.assertEqual(queued.status_code, 200, queued.text)
                changed = client.put(f"{source_endpoint}/{added_id}", headers=headers,
                                     json={**catalog_source, "enabled": False, "reason": "Controlled disable"})
                self.assertEqual(changed.status_code, 200, changed.text)
                self.assertEqual(client.get("/admin", headers=headers).status_code, 200)
                self.assertEqual(client.get("/sitemap.xml").status_code, 200)
                self.assertIn("dideban_jobs", client.get("/metrics", headers=headers).text)
                catalog = Source.model_validate({
                    **catalog_source, "entry_url": "https://catalog.example.org/rss",
                    "policy_url": "https://catalog.example.org/policy", "primary_source": True,
                })
                with db.begin() as conn:
                    catalog_id = save_source(conn, catalog, bootstrap=True)
                settings = f"{source_endpoint}/{catalog_id}/settings"
                self.assertEqual(client.patch(settings, headers=headers, json={"enabled": False}).status_code, 422)
                result = client.patch(settings, headers=headers, json={
                    "enabled": False, "auto_publish": True, "reason": "Controlled operator decision",
                })
                self.assertEqual(result.status_code, 200, result.text)
                with db.begin() as conn:
                    save_source(conn, catalog.model_copy(update={"organization": "Updated catalog title"}), bootstrap=True)
                    updated = execute(conn, "SELECT * FROM sources WHERE id=:id", id=catalog_id).mappings().one()
                    self.assertEqual(updated["organization"], "Updated catalog title")
                    self.assertTrue(updated["managed_by_catalog"])
                    self.assertFalse(updated["enabled"])
                    self.assertTrue(updated["auto_publish"])
                    self.assertEqual(execute(conn, """
                        SELECT reason FROM source_settings_audit WHERE source_id=:id
                    """, id=catalog_id).scalar(), "Controlled operator decision")
            boundary = datetime.fromtimestamp((int(now.timestamp()) // 1800 + 8) * 1800, timezone.utc)
            with db.begin() as conn:
                execute(conn, "UPDATE sources SET cooldown_until=NULL, next_due=:due WHERE id=:id",
                        due=boundary, id=source)
                execute(conn, "UPDATE jobs SET state='done' WHERE source_id=:id", id=source)
            for index, jitter in enumerate((4, 1, 3, 2)):
                tick = boundary + timedelta(minutes=30 * index, seconds=jitter)
                schedule(db, tick)
                with db.begin() as conn:
                    execute(conn, "UPDATE jobs SET state='done' WHERE source_id=:id", id=source)
            with db.connect() as conn:
                self.assertEqual(execute(conn, """
                    SELECT count(*) FROM jobs WHERE source_id=:id AND slot>=:start AND kind='index'
                """, id=source, start=boundary).scalar(), 4)
            same_slot = boundary + timedelta(hours=2)
            with db.begin() as conn:
                execute(conn, "UPDATE sources SET next_due=:due WHERE id=:id",
                        due=same_slot + timedelta(seconds=5), id=source)
            self.assertTrue(schedule(db, same_slot + timedelta(seconds=1)))
            self.assertFalse(schedule(db, same_slot + timedelta(seconds=6)))
            with db.connect() as conn:
                self.assertEqual(execute(conn, """
                    SELECT count(*) FROM jobs WHERE source_id=:id AND slot=:slot AND kind='index'
                """, id=source, slot=same_slot).scalar(), 1)
            with db.begin() as conn:
                no_date_job = execute(conn, """
                    INSERT INTO jobs(slot,source_id,kind,target,state,lease_owner,lease_until,attempts)
                    VALUES (:slot,:id,'notice','https://example.org/notices/no-date','running',:worker,
                            now()+interval '5 minutes',1)
                    RETURNING *
                """, slot=same_slot, id=source, worker=worker).mappings().one()
            no_date_html = """<article><h1>فراخوان جذب امریه نمونه</h1>
            <p>ثبت نام متقاضیان در سامانه دانشگاه انجام می‌شود.</p></article>""".encode()
            with patch("app.pipeline.fetch", return_value=(
                no_date_job["target"], {"content-type": "text/html"}, no_date_html,
            )):
                process(db, no_date_job)
            with TestClient(app) as client:
                status = client.get("/api/v1/freshness").json()
                self.assertEqual((status["active_count"], status["date_review_count"]), (0, 1))
                self.assertEqual(client.get("/api/v1/opportunities").json()["items"], [])
                flagged = client.get("/api/v1/opportunities?status=date_review").json()["items"][0]
                self.assertIsNone(flagged["deadline"])
                self.assertEqual(flagged["status"], "date_review")
                self.assertIn("نیازمند بررسی تاریخ", client.get("/").text)
                detail_page = client.get(f"/opportunity/{flagged['id']}")
                self.assertEqual(detail_page.status_code, 200)
                self.assertIn(flagged["url"], detail_page.text)
                self.assertIn(flagged["evidence"]["title"], detail_page.text)
            with db.begin() as conn:
                execute(conn, "UPDATE sources SET enabled=false")
            with TestClient(app) as client:
                self.assertEqual(client.get("/api/v1/freshness").json()["reason"], "no_enabled_sources")
                self.assertIn("هیچ منبع فعالی نیست", client.get("/").text)
