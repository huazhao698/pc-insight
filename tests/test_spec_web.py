# -*- coding: utf-8 -*-
"""v3.2.3 联网规格补全回归：提取口径 / 型号核对 / 证据与置信 / 缓存 / 回填校验。

锁住四件事：
1. 只从原文里按明确单位提取规格，型号编号不在证据里一律丢弃；
2. 每个字段都带证据原文与来源，多站一致才算 high，冲突值保留备选；
3. 联网查不到时 found=False、spec 为空，不生成猜测值；
4. 回填接口只接受与最近一次联网结果一致的内容，并写入 spec_source 可追溯。
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(BASE, "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import spec_web as S  # noqa: E402
import periph_eval  # noqa: E402


class ExtractTest(unittest.TestCase):
    def test_cooler_fields(self):
        t = "瓦尔基里 EL125 BLACK 双塔 逆重力6热管纯铜底 260W 解热能力 塔体高度157mm"
        ex = S.extract_fields("散热器", t)
        self.assertEqual(ex["tdp"][2], "260W 解热")
        self.assertEqual(ex["height"][2], "高157mm")
        self.assertEqual(ex["heatpipes"][2], "6热管")
        self.assertEqual(ex["tower"][2], "双塔")

    def test_psu_fields(self):
        t = "鑫谷 GM850W 额定功率：850W，80PLUS金牌认证，全模组设计，支持 ATX3.1 标准"
        ex = S.extract_fields("电源", t)
        self.assertEqual(ex["watt"][2], "额定 850W")
        self.assertEqual(ex["cert"][2], "金牌")
        self.assertEqual(ex["modular"][2], "全模组")
        self.assertEqual(ex["atx"][2], "ATX3.1")

    def test_case_fields(self):
        t = "ATX 中塔机箱 散热器限高165mm 显卡限长330mm"
        ex = S.extract_fields("机箱", t)
        self.assertEqual(ex["cooler_mm"][2], "限高165mm")
        self.assertEqual(ex["gpu_mm"][2], "限长330mm")
        self.assertEqual(ex["form"][2], "ATX")

    def test_monitor_fields_with_hyphen_panel(self):
        t = "雷神 JQ27F210 27英寸 2560x1440 210Hz Fast-IPS 电竞显示器"
        ex = S.extract_fields("显示器", t)
        self.assertEqual(ex["size"][2], "27英寸")
        self.assertEqual(ex["resolution"][2], "2560×1440")
        self.assertEqual(ex["hz"][2], "210Hz")
        self.assertEqual(ex["panel"][2], "Fast IPS")

    def test_no_fabrication_on_unrelated_text(self):
        self.assertEqual(S.extract_fields("散热器", "瓦尔基里 EL125 散热器开箱图赏"), {})
        self.assertEqual(S.extract_fields("显示器", "雷神 JQ27F210 显示器新品上市"), {})

    def test_model_tokens_and_variants(self):
        self.assertEqual(S.model_tokens("瓦尔基里 黑色 EL125"), ["el125"])
        self.assertEqual(S.model_tokens("雷神JQ27F210"), ["jq27f210"])
        self.assertEqual(S.model_tokens("ATX 中塔"), [])
        self.assertEqual(S.model_tokens("850W 金牌"), [], "纯功率不构成可核对的型号")
        self.assertEqual(S.model_tokens("1TB NVMe"), [], "纯容量不构成可核对的型号")
        v = S.name_variants("瓦尔基里 黑色 EL125", ["el125"])
        self.assertIn("瓦尔基里 EL125", v)

    def test_spec_matches_periph_eval(self):
        """联网拼出的规格必须能被 periph_eval 真正评分（否则补了也白补）。"""
        spec = "260W 解热 · 双塔 · 6热管 · 高157mm"
        sc, note = periph_eval.judge("散热器", spec, "瓦尔基里 EL125", {"cpu_cool_load": 200})
        self.assertIsNotNone(sc)
        self.assertIn("260W", note)
        spec2 = "27英寸 · 2560×1440 · 210Hz · Fast IPS"
        sc2, _ = periph_eval.judge("显示器", spec2, "雷神JQ27F210")
        self.assertIsNotNone(sc2)
        self.assertGreater(sc2, 8.0)

    def test_merge_spec_dedupes(self):
        merged = S.merge_spec("850W金牌全模组", "额定 850W · 金牌 · 全模组 · ATX3.1")
        self.assertNotIn("额定 850W", merged)
        self.assertIn("ATX3.1", merged)
        merged2 = S.merge_spec("黑色 EL125 六热管双塔双风扇", "260W 解热 · 双塔 · 6热管 · 高157mm")
        self.assertIn("260W 解热", merged2)
        self.assertIn("高157mm", merged2)
        self.assertIn("6热管", merged2, "260W 里的 6 不能被当成已有 6 热管")
        self.assertEqual(merged2.count("双塔"), 1)
        self.assertEqual(S.merge_spec("27英寸 2K 210Hz", "27英寸 · 2560×1440 · 210Hz · Fast IPS"),
                         "27英寸 2K 210Hz · Fast IPS")

    def test_token_windows_avoid_other_models(self):
        text = "瓦尔基里 SL125 单塔 230W 解热 " + "x" * 400 + " 瓦尔基里 EL125 双塔 260W 解热"
        wins = S._token_windows(["el125"], text)
        joined = " ".join(wins)
        self.assertNotIn("SL125", joined)
        self.assertIn("260W", joined)

    def test_bot_page_detected(self):
        self.assertTrue(S._bot_page("<html><title>访问异常页面</title></html>"))
        self.assertFalse(S._bot_page("<html>" + "内容" * 5000 + "验证码" + "</html>"))


class LookupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pcinsight-spec-")
        self.old = os.environ.get("PCINSIGHT_DATA_DIR")
        os.environ["PCINSIGHT_DATA_DIR"] = self.tmp

    def tearDown(self):
        if self.old is None:
            os.environ.pop("PCINSIGHT_DATA_DIR", None)
        else:
            os.environ["PCINSIGHT_DATA_DIR"] = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_lookup_requires_model_token(self):
        r = S.lookup("ATX 中塔", "机箱")
        self.assertTrue(r["ok"])
        self.assertFalse(r["found"])
        self.assertEqual(r["spec"], "")
        self.assertIn("字母数字编号", r["message"])

    def test_lookup_aggregates_and_filters(self):
        docs = [
            {"title": "瓦尔基里 EL125 散热器", "snippet": "瓦尔基里 EL125 双塔 6热管 260W 解热",
             "url": "https://a.example/1", "site": "a.example"},
            {"title": "EL125 评测", "snippet": "EL125 双塔 6热管 解热 260W",
             "url": "https://b.example/2", "site": "b.example"},
            # 非本型号（无 el125 编号）必须被丢弃
            {"title": "瓦尔基里 SL125 散热器", "snippet": "SL125 230W 解热 单塔 6热管",
             "url": "https://c.example/3", "site": "c.example"},
        ]
        with mock.patch.object(S, "zol_page", return_value=None), \
             mock.patch.object(S, "search_360", return_value=docs), \
             mock.patch.object(S.time, "sleep", lambda *_a: None):
            r = S.lookup("瓦尔基里 黑色 EL125", "散热器")
        self.assertTrue(r["found"])
        self.assertIn("260W 解热", r["spec"])
        self.assertIn("双塔", r["spec"])
        f = r["fields"]["tdp"]
        self.assertEqual(f["display"], "260W 解热")
        self.assertEqual(f["confidence"], "high")   # 两个不同站点一致
        self.assertEqual(f["count"], 2)
        ev = f["evidence"][0]
        self.assertTrue(ev["url"].startswith("https://"))
        self.assertIn("260W", ev["text"])
        # 未匹配型号的 230W 不应出现在结果里
        self.assertNotIn("230W", r["spec"])
        # 二次查询走缓存，不再联网
        with mock.patch.object(S, "search_360", side_effect=AssertionError("不应再联网")):
            r2 = S.lookup("瓦尔基里 黑色 EL125", "散热器")
        self.assertTrue(r2["cached"])
        self.assertEqual(r2["spec"], r["spec"])

    def test_lookup_not_found_does_not_fabricate(self):
        docs = [{"title": "EL125 开箱", "snippet": "EL125 散热器图赏，外观不错",
                 "url": "https://a.example/1", "site": "a.example"}]
        with mock.patch.object(S, "zol_page", return_value=None), \
             mock.patch.object(S, "search_360", return_value=docs), \
             mock.patch.object(S.time, "sleep", lambda *_a: None):
            r = S.lookup("瓦尔基里 EL125", "散热器", force=True)
        self.assertFalse(r["found"])
        self.assertEqual(r["spec"], "")
        self.assertIn("没有可核对的规格参数", r["message"])

    def test_lookup_conflicting_values_lists_alternatives(self):
        docs = [
            {"title": "EL125 评测 A", "snippet": "EL125 解热 260W", "url": "https://a.example/1", "site": "a.example"},
            {"title": "EL125 评测 B", "snippet": "EL125 解热 220W", "url": "https://b.example/2", "site": "b.example"},
        ]
        with mock.patch.object(S, "zol_page", return_value=None), \
             mock.patch.object(S, "search_360", return_value=docs), \
             mock.patch.object(S.time, "sleep", lambda *_a: None):
            r = S.lookup("瓦尔基里 EL125", "散热器", force=True)
        self.assertTrue(r["found"])
        self.assertEqual(len(r["fields"]["tdp"]["alternatives"]), 1)

    def test_lookup_falls_back_when_360_empty(self):
        page = {"title": "搜狗搜索：瓦尔基里 EL125 解热", "site": "m.sogou.com",
                "url": "https://m.sogou.com/web/searchList.jsp?keyword=el125",
                "snippet": "前文无关内容 " + "x" * 500 + " 瓦尔基里 EL125 双塔 260W 解热 塔体高度157mm"}
        def fake_engine(k, q):
            return page if k == "sogou_m" else None
        with mock.patch.object(S, "zol_page", return_value=None), \
             mock.patch.object(S, "search_360", return_value=[]), \
             mock.patch.object(S, "engine_page", side_effect=fake_engine), \
             mock.patch.object(S.time, "sleep", lambda *_a: None):
            r = S.lookup("瓦尔基里 黑色 EL125", "散热器", force=True)
        self.assertTrue(r["found"])
        self.assertIn("260W 解热", r["spec"])
        self.assertIn("高157mm", r["spec"])
        self.assertEqual(r["sources"][0]["site"], "m.sogou.com")


class ApiEnrichTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pcinsight-spec-api-")
        self.old = os.environ.get("PCINSIGHT_DATA_DIR")
        os.environ["PCINSIGHT_DATA_DIR"] = self.tmp
        import app
        app.save_peripheral_doc([{"part": "散热器", "model": "瓦尔基里 黑色 EL125",
                                  "spec": "黑色 EL125 六热管双塔", "score": None, "user_added": True}])
        from webui import api as A
        self.api = A
        with A._LOCK:
            A._DATA["periphs"] = None

    def tearDown(self):
        from webui import api as A
        with A._LOCK:
            A._DATA["periphs"] = None
        if self.old is None:
            os.environ.pop("PCINSIGHT_DATA_DIR", None)
        else:
            os.environ["PCINSIGHT_DATA_DIR"] = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_lookup_then_apply_upgrades_rating(self):
        before = self.api.periphs_payload()["items"][0]
        self.assertIsNone(before["score"])
        fake = {"found": True, "part": "散热器", "model": "瓦尔基里 黑色 EL125",
                "spec": "260W 解热 · 双塔 · 6热管", "fields": {
                    "tdp": {"display": "260W 解热", "confidence": "medium", "count": 1,
                            "evidence": [{"text": "260W 解热能力", "url": "https://a.example", "site": "a.example"}],
                            "alternatives": []}},
                "sources": [{"title": "ZOL", "url": "https://a.example", "site": "a.example"}],
                "message": "联网找到 3 项规格"}
        with mock.patch.object(S, "lookup", return_value=fake):
            r = self.api.periph_lookup({"i": 0})
            self.assertTrue(r["found"])
            self.assertIn("260W 解热", r["merged_spec"])
            # 伪造/不匹配的规格必须被拒绝
            bad = self.api.periph_apply({"i": 0, "spec": "500W 解热"})
            self.assertFalse(bad["ok"])
            ok = self.api.periph_apply({"i": 0, "spec": fake["spec"]})
            self.assertTrue(ok["ok"], ok.get("error"))
        items = self.api.periphs_payload()["items"]
        mine = items[0]
        self.assertIn("260W 解热", mine["spec"])
        self.assertIsNotNone(mine["score"], "回填后应按规格正常评级")
        self.assertGreater(mine["score"], 7.0)
        self.assertEqual((mine.get("spec_source") or {}).get("from"), "联网补全")

    def test_lookup_rejects_non_index(self):
        r = self.api.periph_lookup({"i": 9})
        self.assertFalse(r["ok"])


if __name__ == "__main__":
    unittest.main()
