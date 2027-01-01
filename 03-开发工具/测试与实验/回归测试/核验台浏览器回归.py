"""可选验收。使用本机 Edge 和 Playwright，不读 EDA、用户模型配置或实验日志。"""
import json
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "自动化脚本"))
import workbench as web


class BrowserReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise RuntimeError("未执行浏览器验收，需要测试专用 Playwright 与 Edge") from None
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = driver.chromium.launch(channel="msedge", headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.requests = []
        self.errors = []
        offline = patch.object(web, "CONNECTION", (None, "强制离线"))
        offline.start()
        self.addCleanup(offline.stop)
        for name in ("resolve", "build_opener", "replay"):
            guard = patch.object(web, name, side_effect=AssertionError("越界调用"))
            mock = guard.start()
            self.addCleanup(guard.stop)
            self.addCleanup(mock.assert_not_called)
        app = web.server()
        self.url = "http://" + app.host + "/"
        threading.Thread(target=app.serve_forever, daemon=True).start()
        self.addCleanup(app.server_close)
        self.addCleanup(app.shutdown)
        self.context = self.browser.new_context(service_workers="block")
        self.addCleanup(self.context.close)
        self.context.route("**/*", self.restrict)
        self.page = self.open_page()

    def restrict(self, route):
        request = route.request
        self.requests.append(request.method)
        if (request.method, request.url) in (("GET", self.url), ("POST", self.url+"review")):
            route.continue_()
        else:
            self.errors.append("非预期页面请求")
            route.abort()

    def open_page(self):
        page = self.context.new_page()
        page.on("pageerror", lambda _: self.errors.append("脚本执行错误"))
        page.set_default_timeout(12000)
        page.goto(self.url)
        page.locator("#out").filter(has_text="就绪").wait_for()
        return page

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def test_workflow(self):
        page = self.page
        for width in (1280, 375):
            page.set_viewport_size({"width":width, "height":820})
            for tab in page.locator("nav button").all():
                tab.click()
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        page.get_by_text("规则与工具", exact=True).click()
        self.assertEqual(page.locator("#event option").count(), 12)
        page.locator("#event").select_option("H06")
        page.locator("#limits").filter(has_text="不直接重放").wait_for()
        page.get_by_text("实测回放", exact=True).click()
        page.locator("#example").click()
        page.locator("#out").filter(has_text="格式阻断").wait_for()
        self.assertIn("PRIMITIVE.display × 3", page.locator("#out").inner_text())

    def test_history_evidence(self):
        page = self.page
        page.get_by_text("实测回放", exact=True).click()
        page.locator("#sample").fill("eda-route-sim")
        route = dict(source="route-log", status="blocked", physical=4, segments=10,
                     remaining=0, electrical=True, errors=4, warnings=0, info=1,
                     preference_and_display=True, before_save_checked=False, same_implementation=False)
        incident = dict(source="local-log", status="blocked", reason="同步未确认", samples=2,
                        stable=True, physical=4, pads=8, pcb_netlist=0, document_ready=True,
                        net_names=4, ratlines_page=0, in_flight="unknown")
        with patch.object(web, "replay", side_effect=[route, dict(route, before_save_checked=True, same_implementation=True),
                                                    incident]) as simulated:
            for expected in ("缺少保存前网表复核记录", "保存前网表已复核", "零飞线不能证明导通"):
                page.locator("#history").click()
                page.locator("#out").filter(has_text=expected).wait_for(timeout=5000)
                message = page.locator("#out").inner_text()
                if expected.startswith("零"):
                    self.assertIn("勿重复导入", message)
                else:
                    self.assertIn("历史核验未通过", message)
                    self.assertIn("格式错误 4 项", message)
                    self.assertEqual("已按当前工具复算端点" in message, expected.startswith("缺少"))
            self.assertEqual(simulated.call_count, 3)

    def test_rule_change(self):
        other = self.open_page()
        self.page.get_by_text("规则与工具", exact=True).click()
        self.page.locator("#prefix").fill("PWR_")
        self.page.locator("#apply").click()
        self.page.locator("#out").filter(has_text="已生效").wait_for()
        other.locator("#name").fill("PWR_OK")
        for expected in ("命名规则已变化", "模拟通过", "已阻断"):
            if expected == "已阻断":
                other.locator("#fault").check()
            other.locator("#run").click()
            other.locator("#out").filter(has_text=expected).wait_for()
            self.assertEqual(other.locator("#name").input_value(), "PWR_OK")

    def download(self):
        with self.page.expect_download() as event:
            self.page.locator("#download").click()
        return event.value.path().read_bytes()

    def test_draft_limits(self):
        page = self.page
        page.get_by_text("需求草稿", exact=True).click()
        self.requests.clear()
        wish = page.locator("#wish")
        original = "灯"*299+"💡"
        long_text = original+"禁止接入 12V"
        wish.focus()
        page.keyboard.insert_text(long_text)
        self.assertEqual(wish.input_value(), long_text)
        for key in ("manual", "intake", "download"):
            self.assertTrue(page.locator("#"+key).is_disabled())
        self.assertIn("超出", page.locator("#wishCount").inner_text())
        wish.fill(original)
        page.locator("#manual").click()
        page.locator("#segments select").first.select_option("U08")
        impact = page.locator("#impact")
        note = "板"*159+"💡"
        impact.focus()
        page.keyboard.insert_text(note+"电池")
        self.assertEqual(impact.input_value(), note+"电池")
        self.assertTrue(page.locator("#download").is_disabled())
        self.assertIn("超出", page.locator("#pendingCount").inner_text())
        impact.fill(note)
        raw = self.download()
        wish.fill("")
        page.locator("#draftFile").set_input_files(
            dict(name="test.json", mimeType="application/json", buffer=raw))
        page.locator("#out").filter(has_text="已载入未签名草稿").wait_for()
        self.assertEqual(wish.input_value(), original)
        self.assertEqual(impact.input_value(), note)
        self.assertEqual(self.download(), raw)
        self.assertEqual(self.requests, [])

    def test_pending_across_import(self):
        page = self.page
        page.get_by_text("需求草稿", exact=True).click()
        self.requests.clear()
        wish = page.locator("#wish")
        wish.fill("电池待确认")
        page.locator("#manual").click()
        page.locator("#segments select").first.select_option("U08")
        page.locator("#impact").fill("电池座")
        imported = self.download()

        wish.fill("尺寸待确认\n供电待确认")
        page.locator("#manual").click()
        for pick in page.locator("#segments select").all():
            pick.select_option("U08")
        page.locator("#pendingItem").select_option("1")
        page.locator("#impact").fill("接口耐压")
        page.locator("#revisit").fill("确认电压后")
        local = self.download()
        wish.fill("")
        page.locator("#draftFile").set_input_files(
            dict(name="battery.json", mimeType="application/json", buffer=imported))
        page.locator("#out").filter(has_text="已载入未签名草稿").wait_for()
        self.assertTrue(page.locator("#swapDraft").is_visible())
        for expected, index, impact, from_file in (
            (local, "1", "接口耐压", False), (imported, "0", "电池座", True)):
            page.locator("#swapDraft").click()
            self.assertEqual(page.locator("#fromFile").is_visible(), from_file)
            self.assertEqual(page.locator("#pendingItem").input_value(), index)
            self.assertEqual(page.locator("#impact").input_value(), impact)
            self.assertEqual(self.download(), expected)
        page.locator("#forgetDraft").click()
        self.assertFalse(page.locator("#swapDraft").is_visible())
        self.assertEqual(self.download(), imported)
        self.assertEqual(self.requests, [])

    def test_local_draft(self):
        page = self.page
        page.set_viewport_size({"width":375, "height":820})
        page.get_by_text("需求草稿", exact=True).click()
        self.assertTrue(page.locator("#intake").is_hidden())
        self.requests.clear()
        wish = page.locator("#wish")
        text = "供电待定\n板宽 <script> & 5V\n"
        wish.fill(text)
        page.locator("#manual").click()
        page.locator("#segments select").first.select_option("U08")
        page.locator("#impact").fill("影响接口")
        page.locator("#revisit").fill("电池规格确认后")
        raw = self.download()
        data = json.loads(raw)
        self.assertEqual(data["original"], text)
        self.assertFalse(data["write_authorized"] or data["stage_approved"])
        self.assertEqual(data["segments"][0]["pending"]["impact"], "影响接口")
        wish.fill("换一个方案")
        self.assertEqual(page.locator("#segments select").count(), 0)
        page.locator("#swapDraft").click()
        self.assertEqual(self.download(), raw)
        wish.fill("")
        file = page.locator("#draftFile")
        for payload, message in ((raw.replace(b"false", b"true"), "草稿未载入"),
                                 (raw, "已载入未签名草稿")):
            file.set_input_files(dict(name="test.json", mimeType="application/json", buffer=payload))
            page.locator("#out").filter(has_text=message).wait_for()
            self.assertEqual(wish.input_value(), text if payload == raw else "")
        self.assertEqual(page.locator("#segments script").count(), 0)
        self.assertEqual(self.download(), raw)
        self.assertEqual(self.requests, [])


if __name__ == "__main__":
    unittest.main()
