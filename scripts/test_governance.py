"""Offline behavior checks using synthetic, non-publishable records."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from opc_radar.fetchers import dispatch_source
from opc_radar.governance import STEPS, fingerprint, prepare, read, review, save
from opc_radar.render import render_html_report
from opc_radar.scoring import score_for_opc


class GovernanceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "data"
        self.folder.mkdir()
        self.url = "https://buyer.example/notice"
        self.snapshot = dict(captured_at="2026-01-01 02:00 MST", folded_duplicates=0,
                             items=[dict(source="buyer", title="Looking for a supplier", industry="需求",
                                         url=self.url, lang="en")])
        self.status = {"buyer": 1}
        self.opp = dict(
            id="sample-product", title="采购线索", buyer="采购方", budget="待查证", alternative="既有供方",
            info_gap="缺中国侧报价", trade_mechanism="向买家报价", effort="查资料", stop_if="无报价即停止",
            change="首见", signals=[dict(url=self.url, side="overseas")], gap_type="one_sided_pending",
            evidence_chain=[dict(step=step, claim="测试判断", source_or_check="核对采购公告",
                                 status="verified" if i == 0 else "unverified", urls=[self.url] if not i else [])
                            for i, step in enumerate(STEPS)],
            merchant_verdict=dict(stance="先核验再掏钱", verify_before_spend=["核对规格", "核对资质"],
                                  dont_spend_on=["暂不下单"], cashflow_risks=["账期"]))
        self.report = dict(headline="测试", merchant_brief=dict(do_watch=["查证"], dont_buy=["暂缓"],
                           save=["核价"], protect=["核验交期"], urls=[self.url]),
                           opportunities=[self.opp], rejected=[], reviews=[])
        save(self.folder / "opc_source_status.json", self.status)
        save(self.folder / "opc_signal_enrich_global.json", {self.url: dict(title_zh="采购公告")})
        self.sync()

    def sync(self):
        save(self.folder / "opc_signals_global.json", self.snapshot)
        self.report["snapshot_id"] = fingerprint(self.snapshot, self.status, None)

    def check(self):
        save(self.folder / "opc_insights_global.json", self.report)
        return review(self.folder)

    def test_intent(self):
        for title in ("AI agent looking for brutal feedback on our live demo", "I made a free AI template",
                      "How do I ship a SaaS workflow?", "开源免费工具", "个人接单 API 开发"):
            self.assertLess(score_for_opc(title)[0], 50)
        for title in ("Looking for a replacement for our paid CRM", "有偿求供应商", "仕入先募集",
                      "공급업체 모집", "Seller lost the chargeback"):
            self.assertGreaterEqual(score_for_opc(title)[0], 50)

    def test_empty_day(self):
        self.report["opportunities"] = []
        page = render_html_report(*self.check()[:7], public_mode=True)
        self.assertIn("没有新增", page)
        self.assertNotIn("<script", page)
        self.assertIn('id="legal-notice"', page)

    def test_stale_inputs(self):
        self.report["snapshot_id"] = "previous"
        with self.assertRaises(ValueError):
            self.check()
        self.sync()
        save(self.folder / "x_community_notes_digest.json", {"items": []})
        with self.assertRaises(ValueError):
            self.check()

    def test_evidence(self):
        for row, field, bad in [
            (self.opp, "gap_type", "bidirectional"),
            (self.opp["signals"][0], "url", "javascript:void(0)"),
            (self.opp["evidence_chain"][0], "urls", ["https://unknown.example/"]),
            (self.opp["evidence_chain"][1], "source_or_check", "待查证"),
            (self.opp["merchant_verdict"], "stance", "小额试单"),
            (self.opp, "stop_if", " "),
        ]:
            with self.subTest(field=field):
                old = row[field]
                row[field] = bad
                with self.assertRaises(ValueError):
                    self.check()
                row[field] = old
        save(self.folder / "opc_signal_enrich_global.json", {})
        with self.assertRaises(ValueError):
            self.check()

    def test_two_markets_are_not_an_advantage(self):
        url = "https://supplier.example/notice"
        self.snapshot["items"].append(dict(source="supplier", title="工厂投产", industry="供应", url=url, lang="zh"))
        self.status["supplier"] = 1
        save(self.folder / "opc_source_status.json", self.status)
        self.sync()
        self.opp["signals"].append(dict(url=url, side="china"))
        self.opp["gap_type"] = "bidirectional"
        self.opp["evidence_chain"][0]["urls"].append(url)
        self.assertEqual(self.check()[2]["opportunities"][0]["level"], 2)
        for row in self.opp["evidence_chain"][1:3]:
            row.update(status="verified", urls=[self.url])
        with self.assertRaises(ValueError):
            self.check()
        self.opp["evidence_chain"][2]["urls"].append(url)
        self.assertEqual(self.check()[2]["opportunities"][0]["level"], 3)

    def test_journal_replay(self):
        journal = self.check()[-1]
        save(self.folder / "decision_journal.json", journal)
        self.assertEqual(journal, self.check()[-1])
        self.snapshot["captured_at"] = "2026-01-02 02:00 MST"
        self.sync()
        prepare(self.folder, self.snapshot, self.status, None)
        queue = read(self.folder / "review_queue.json")
        self.assertIn(self.opp["id"], queue["open_reviews"])
        self.assertFalse(queue["leads"][0]["new"])
        self.report["opportunities"] = []
        with self.assertRaises(ValueError):
            self.check()
        self.report["reviews"] = [dict(id=self.opp["id"], state="过期", change="公告截止", urls=[self.url])]
        result = self.check()
        self.assertEqual(result[2]["changes"][0]["previous"], "待核验")
        self.assertEqual(len(result[-1]), 2)

    def test_new_runner_uses_public_headings(self):
        archive = self.folder.parent / "docs" / "archive"
        archive.mkdir(parents=True)
        page = render_html_report(*self.check()[:7], public_mode=True)
        (archive / "2026-01-01.html").write_text(page, encoding="utf-8")
        self.snapshot["captured_at"] = "2026-01-02 02:00 MST"
        self.sync()
        self.report["opportunities"] = []
        with self.assertRaisesRegex(ValueError, "sample-product"):
            self.check()
        self.report["reviews"] = [dict(id=self.opp["id"], state="待核验", change="未见新证据")]
        page = render_html_report(*self.check()[:7], public_mode=True)
        self.assertIn('id="lead-sample-product"', page)

    @patch("opc_radar.fetchers.http_get")
    def test_sources(self, get):
        cfg = dict(name="test", url=self.url, limit=2, industry="采购", default_region="英国",
                   default_bucket="欧洲 / 英国", lang="en")
        get.return_value = json.dumps([dict(title="外包", url=self.url, created=1234567890)])
        self.assertTrue(dispatch_source(dict(cfg, kind="v2ex"))[1])
        get.return_value = json.dumps(dict(releases=[dict(date="2026", tender=dict(
            title="Goods", status="active", mainProcurementCategory="goods", tenderPeriod=dict(endDate=d),
            documents=[dict(url="https://www.contractsfinder.service.gov.uk/Notice/example")]))
            for d in ("2000-01-01T00:00:00Z", "2999-01-01T00:00:00Z", "unknown")]))
        self.assertEqual(len(dispatch_source(dict(cfg, kind="ocds"))[2]), 1)
        get.return_value = "<rss><item><title>推广</title><link>https://example.org</link></item></rss>"
        self.assertFalse(dispatch_source(dict(cfg, kind="rss", include="开源"))[1])


if __name__ == "__main__":
    unittest.main()
