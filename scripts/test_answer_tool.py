#!/usr/bin/env python3
"""Comprehensive offline unit tests for answer_tool.py (Python 3.10+ stdlib only)."""

from __future__ import annotations

import contextlib
import copy
import gzip
import io
import json
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from unittest import mock

SCRIPT_DIR = Path(__file__).resolve().parent
SCRIPT_PATH = SCRIPT_DIR / "answer_tool.py"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import answer_tool  # noqa: E402


class _FakeHTTPResponse:
    """Minimal context-manager mock compatible with urllib.request.urlopen."""

    def __init__(
        self,
        body: bytes,
        status: int = 200,
        headers: dict[str, str] | None = None,
    ) -> None:
        self._body = body
        self.status = status
        self.headers = headers or {"Content-Type": "text/html; charset=utf-8"}
        self.read_sizes: list[int | None] = []

    def read(self, size: int | None = None) -> bytes:
        self.read_sizes.append(size)
        if size is None or size < 0:
            return self._body
        return self._body[:size]

    def getcode(self) -> int:
        return self.status

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
        code = answer_tool.main(argv)
    return code, stdout_buf.getvalue(), stderr_buf.getvalue()


def _sample_valid_payload() -> dict:
    return {
        "title": "企业级 RAG 知识库问答评测与调优",
        "slug": "rag-eval-tuning",
        "what": {
            "domain": "大模型应用工程 / 检索增强生成（RAG）",
            "project_type": "端到端系统搭建与质量评测",
            "top15_edge": "前50%只把文档切块塞进向量库跑通 Demo；前15%死磕混合检索、重排和基于黄金评测集的回归护栏。",
            "anti_cheat_redline": "只挑3个顺手问题人工肉眼夸好是假分；真实红线是50+真实工单问题上 Recall@5>=0.85 且幻觉率<5%。",
        },
        "how": {
            "workflow_stages": [
                {
                    "stage": "构建黄金评测集",
                    "goal": "先把真实业务问题和标准证据句固定下来。",
                    "artifact": "eval_dataset.jsonl（50条以上问答与证据片段）",
                    "pass_signal": "每条样本都能追溯到原文段落且覆盖长尾难问。",
                    "demo": 'echo \'{"q":"退款时效","gold_chunk":"7个工作日内原路退回"}\' > eval_dataset.jsonl',
                },
                {
                    "stage": "混合检索与重排基线",
                    "goal": "用 BM25 + 向量检索加 Rerank 拉高召回上限。",
                    "artifact": "retriever.py 与 Recall@5 基线报告",
                    "pass_signal": "混合检索 Recall@5 显著高于纯向量检索。",
                    "demo": "python eval_retrieval.py --mode hybrid --rerank bge-reranker-v2\n# Recall@5: 0.68 -> 0.89",
                },
                {
                    "stage": "生成护栏与回归验收",
                    "goal": "强制引用原文并在无证据时拒答。",
                    "artifact": "regression_report.md",
                    "pass_signal": "无中生有率低于 5%，每次改提示词都自动重跑。",
                    "demo": "python run_eval.py --strict-citation --threshold 0.95",
                },
            ],
            "modern_shortcuts": [
                {
                    "name": "混合检索 + Cross-Encoder 重排",
                    "traditional": "只调向量切块大小盲试一下午",
                    "modern": "BM25 + Dense 双路召回再过轻量 Reranker",
                    "gain": "专有名词与编号类查询召回率直接跃升，少走 80% 调参弯路",
                }
            ],
        },
        "why": {
            "tool_choices": [
                {
                    "tool": "Ragas / 固定黄金集回归脚本",
                    "reason": "把主观感觉变成可对比的检索召回率与忠实度指标",
                    "risk_if_skipped": "每次改 prompt 都像开盲盒，修好一个坏三个",
                }
            ],
            "delegate_to_agent": [
                "PDF 解析清洗脚本与分块代码编写",
                "评测指标汇总图表与日志格式化",
            ],
            "must_learn_20pct": [
                "区分检索失败（没找着）与生成失败（找着了但胡说）",
                "亲自审阅黄金评测集里的 20 条核心难题",
            ],
            "expert_checks": [
                "把回答错的 10 道题拆出来：到底是 Top-5 没召回，还是召回了但模型没看懂？",
                "当知识库里根本没有答案时，系统有没有老实拒答而不是编造条款？",
            ],
            "reusable_prompt": "做任何 RAG 需求时，先基于真实业务文档建 30~50 条带证据原文的评测集，再分别汇报 Recall@5 与 Faithfulness，禁止只给 3 个手写 Demo 示例。",
        },
        "glossary": [
            {
                "term": "Recall@K（前 K 召回率）",
                "plain_meaning": "系统翻出的前 K 段资料里，有没有把真正包含答案的那一段找出来。",
                "role_in_project": "定位问题出在找资料阶段还是写答案阶段的核心仪表盘。",
            },
            {
                "term": "Reranker（重排模型）",
                "plain_meaning": "粗筛出一堆候选段落后，逐句精读打分重新排座次的裁判。",
                "role_in_project": "以极低改造成本显著提升 Top-5 资料命中率。",
            },
        ],
        "video_resources": [
            {
                "title": "RAG 高阶调优与混合检索实战",
                "platform": "Bilibili",
                "kind": "search_link",
                "url": "https://search.bilibili.com/all?keyword=RAG+%E6%B7%B7%E5%90%88%E6%A3%80%E7%B4%A2+%E8%AF%84%E6%B5%8B",
                "why_watch": "重点看混合检索与重排对比实验，建立检索/生成分层排错直觉。",
                "verified": True,
                "verified_title": "Bilibili 检索：RAG 混合检索 评测",
            }
        ],
    }


class TestTemplate(unittest.TestCase):
    def test_template_stdout_is_valid_contract(self) -> None:
        code, out, err = _run_cli(["template"])
        self.assertEqual(code, 0, msg=err)
        data = json.loads(out)
        errors, _warnings = answer_tool.validate_data(data, strict=False)
        self.assertEqual(errors, [])

    def test_template_output_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "nested" / "tpl.json"
            code, out, err = _run_cli(["template", "--output", str(target)])
            self.assertEqual(code, 0, msg=err)
            self.assertIn("模板已写入", out)
            self.assertTrue(target.exists())
            loaded = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(loaded["slug"], "short-english-or-pinyin-slug")


class TestValidate(unittest.TestCase):
    def test_valid_payload_passes_standard_and_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "ok.json"
            p.write_text(
                json.dumps(_sample_valid_payload(), ensure_ascii=False), encoding="utf-8"
            )
            code, out, _ = _run_cli(["validate", str(p), "--strict", "--json"])
            self.assertEqual(code, 0)
            report = json.loads(out)
            self.assertTrue(report["valid"])
            self.assertTrue(report["strict"])
            self.assertEqual(report["errors"], [])

    def test_utf8_bom_json_loads_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bom.json"
            p.write_text(
                json.dumps(_sample_valid_payload(), ensure_ascii=False),
                encoding="utf-8-sig",
            )
            code, out, _ = _run_cli(["validate", str(p), "--json"])
            self.assertEqual(code, 0)
            self.assertTrue(json.loads(out)["valid"])

    def test_strict_blocks_unverified_direct_video(self) -> None:
        payload = _sample_valid_payload()
        payload["video_resources"].append(
            {
                "title": "未核验的直链视频",
                "platform": "YouTube",
                "kind": "direct_video",
                "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "why_watch": "深入讲解核心机制。",
                "verified": False,
                "verified_title": "",
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "unverified.json"
            p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

            # Standard mode: passes with warning
            code_std, out_std, _ = _run_cli(["validate", str(p), "--json"])
            self.assertEqual(code_std, 0)
            rep_std = json.loads(out_std)
            self.assertTrue(rep_std["valid"])
            self.assertTrue(any("direct_video" in w for w in rep_std["warnings"]))

            # Strict mode: fails with non-zero exit code
            code_strict, out_strict, _ = _run_cli(["validate", str(p), "--strict", "--json"])
            self.assertNotEqual(code_strict, 0)
            rep_strict = json.loads(out_strict)
            self.assertFalse(rep_strict["valid"])
            self.assertTrue(any("direct_video" in e for e in rep_strict["errors"]))

            # Once marked verified=True, strict mode passes
            payload["video_resources"][-1]["verified"] = True
            p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            code_ok, out_ok, _ = _run_cli(["validate", str(p), "--strict", "--json"])
            self.assertEqual(code_ok, 0)
            self.assertTrue(json.loads(out_ok)["valid"])

    def test_stage_and_collection_count_boundaries(self) -> None:
        # 2 workflow stages -> error
        p2 = _sample_valid_payload()
        p2["how"]["workflow_stages"] = p2["how"]["workflow_stages"][:2]
        errors, _ = answer_tool.validate_data(p2)
        self.assertTrue(any("3 到 6" in e for e in errors))

        # 6 workflow stages -> valid
        p6 = _sample_valid_payload()
        stage_tpl = copy.deepcopy(p6["how"]["workflow_stages"][0])
        p6["how"]["workflow_stages"] = [copy.deepcopy(stage_tpl) for _ in range(6)]
        errors, _ = answer_tool.validate_data(p6)
        self.assertEqual(errors, [])

        # 7 workflow stages -> error
        p7 = _sample_valid_payload()
        p7["how"]["workflow_stages"] = [copy.deepcopy(stage_tpl) for _ in range(7)]
        errors, _ = answer_tool.validate_data(p7)
        self.assertTrue(any("3 到 6" in e for e in errors))

        # Missing stage demo -> error
        p_nodemo = _sample_valid_payload()
        p_nodemo["how"]["workflow_stages"][0]["demo"] = "   "
        errors, _ = answer_tool.validate_data(p_nodemo)
        self.assertTrue(any("workflow_stages[0].demo" in e for e in errors))

        # modern_shortcuts 0 or 4 -> error
        p_sc = _sample_valid_payload()
        p_sc["how"]["modern_shortcuts"] = []
        errors, _ = answer_tool.validate_data(p_sc)
        self.assertTrue(any("modern_shortcuts" in e for e in errors))

        sc_item = copy.deepcopy(_sample_valid_payload()["how"]["modern_shortcuts"][0])
        p_sc["how"]["modern_shortcuts"] = [copy.deepcopy(sc_item) for _ in range(4)]
        errors, _ = answer_tool.validate_data(p_sc)
        self.assertTrue(any("modern_shortcuts" in e for e in errors))

        # why constraints
        p_why = _sample_valid_payload()
        p_why["why"]["tool_choices"] = []
        p_why["why"]["delegate_to_agent"] = []
        p_why["why"]["must_learn_20pct"] = ["a", "b", "c", "d"]
        p_why["why"]["expert_checks"] = ["only one"]
        p_why["why"]["reusable_prompt"] = ""
        errors, _ = answer_tool.validate_data(p_why)
        self.assertTrue(any("tool_choices" in e for e in errors))
        self.assertTrue(any("delegate_to_agent" in e for e in errors))
        self.assertTrue(any("must_learn_20pct" in e for e in errors))
        self.assertTrue(any("expert_checks" in e for e in errors))
        self.assertTrue(any("reusable_prompt" in e for e in errors))

        # glossary < 2 & invalid video_resources
        p_gv = _sample_valid_payload()
        p_gv["glossary"] = p_gv["glossary"][:1]
        p_gv["video_resources"] = [
            {
                "title": "Bad",
                "platform": "TikTok",
                "kind": "unknown_kind",
                "url": "ftp://example.com/file",
                "why_watch": "watch",
                "verified": "yes",
            }
        ]
        errors, _ = answer_tool.validate_data(p_gv)
        self.assertTrue(any("glossary 至少包含 2 条" in e for e in errors))
        self.assertTrue(any("platform" in e for e in errors))
        self.assertTrue(any("kind" in e for e in errors))
        self.assertTrue(any("http(s) URL" in e for e in errors))
        self.assertTrue(any("verified 必须为布尔值" in e for e in errors))

    def test_long_text_emits_warning(self) -> None:
        payload = _sample_valid_payload()
        payload["what"]["top15_edge"] = "测" * 305
        errors, warnings = answer_tool.validate_data(payload)
        self.assertEqual(errors, [])
        self.assertTrue(any("what.top15_edge" in w and "300" in w for w in warnings))

    def test_missing_file_and_bad_json_exit_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nope.json"
            code, out, _ = _run_cli(["validate", str(missing), "--json"])
            self.assertEqual(code, 1)
            self.assertFalse(json.loads(out)["valid"])

            broken = Path(tmp) / "broken.json"
            broken.write_text("{not valid json", encoding="utf-8")
            code2, _, err2 = _run_cli(["validate", str(broken)])
            self.assertEqual(code2, 1)
            self.assertIn("JSON 解析失败", err2)


class TestVerifyVideos(unittest.TestCase):
    @mock.patch("answer_tool.urllib.request.urlopen")
    def test_search_links_verified_without_network(self, mock_urlopen: mock.MagicMock) -> None:
        res_yt = answer_tool.verify_single_video(
            "https://www.youtube.com/results?search_query=rag+eval"
        )
        self.assertTrue(res_yt["verified"])
        self.assertEqual(res_yt["status"], "search_link_valid")

        res_bili = answer_tool.verify_single_video(
            "https://search.bilibili.com/all?keyword=RAG"
        )
        self.assertTrue(res_bili["verified"])
        self.assertEqual(res_bili["status"], "search_link_valid")

        res_empty = answer_tool.verify_single_video(
            "https://www.youtube.com/results", kind="search_link", title="RAG 检索"
        )
        self.assertFalse(res_empty["verified"])
        self.assertEqual(res_empty["status"], "search_link_missing_query")
        self.assertEqual(len(res_empty["fallback_search_links"]), 2)
        mock_urlopen.assert_not_called()

    @mock.patch("answer_tool.urllib.request.urlopen")
    def test_youtube_oembed_success_and_failure(self, mock_urlopen: mock.MagicMock) -> None:
        oembed_payload = json.dumps(
            {"title": "Building Production RAG", "author_name": "AI Engineer"}
        ).encode("utf-8")
        mock_urlopen.return_value = _FakeHTTPResponse(
            oembed_payload,
            status=200,
            headers={"Content-Type": "application/json; charset=utf-8"},
        )

        res = answer_tool.verify_single_video("https://youtu.be/abc123XYZ00")
        self.assertTrue(res["verified"])
        self.assertEqual(res["status"], "youtube_oembed_ok")
        self.assertEqual(res["verified_title"], "Building Production RAG")
        self.assertEqual(res["author_name"], "AI Engineer")
        called_req = mock_urlopen.call_args[0][0]
        self.assertIn("https://www.youtube.com/oembed?", called_req.full_url)

        # Simulate HTTP 404 from oEmbed
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url=called_req.full_url, code=404, msg="Not Found", hdrs=None, fp=None
        )
        res_fail = answer_tool.verify_single_video(
            "https://www.youtube.com/watch?v=deadbeef000", title="失效视频"
        )
        self.assertFalse(res_fail["verified"])
        self.assertEqual(res_fail["status"], "youtube_oembed_failed")
        self.assertEqual(len(res_fail["fallback_search_links"]), 2)

    @mock.patch("answer_tool.urllib.request.urlopen")
    def test_bilibili_api_ok_and_not_found(self, mock_urlopen: mock.MagicMock) -> None:
        api_ok = json.dumps(
            {
                "code": 0,
                "data": {"title": "20分钟讲透RAG混合检索", "owner": {"name": "技术UP"}},
            },
            ensure_ascii=False,
        ).encode("utf-8")
        mock_urlopen.return_value = _FakeHTTPResponse(
            api_ok, status=200, headers={"Content-Type": "application/json"}
        )

        res = answer_tool.verify_single_video(
            "https://www.bilibili.com/video/BV1xx411c7mD/?p=1"
        )
        self.assertTrue(res["verified"])
        self.assertEqual(res["status"], "bilibili_api_ok")
        self.assertEqual(res["verified_title"], "20分钟讲透RAG混合检索")
        self.assertEqual(res["bvid"], "BV1xx411c7mD")

        # API returns code -404 -> fail directly with fallback links
        api_404 = json.dumps({"code": -404, "message": "啥都木有"}).encode("utf-8")
        mock_urlopen.return_value = _FakeHTTPResponse(api_404, status=200)
        res_missing = answer_tool.verify_single_video(
            "https://www.bilibili.com/video/BV1dead000000/", title="已删稿件"
        )
        self.assertFalse(res_missing["verified"])
        self.assertEqual(res_missing["status"], "bilibili_api_not_found")
        self.assertEqual(len(res_missing["fallback_search_links"]), 2)

    @mock.patch("answer_tool.urllib.request.urlopen")
    def test_bilibili_412_fallback_to_page_ok_and_dead(
        self, mock_urlopen: mock.MagicMock
    ) -> None:
        err_412 = urllib.error.HTTPError(
            url="https://api.bilibili.com/x/web-interface/view?bvid=BV1ab411c7mD",
            code=412,
            msg="Precondition Failed",
            hdrs=None,
            fp=None,
        )
        ok_html = (
            "<html><head><title>手把手做 RAG 评测_哔哩哔哩_bilibili</title></head><body>ok</body></html>"
        ).encode("utf-8")
        mock_urlopen.side_effect = [err_412, _FakeHTTPResponse(ok_html, status=200)]

        res = answer_tool.verify_single_video(
            "https://www.bilibili.com/video/BV1ab411c7mD/"
        )
        self.assertTrue(res["verified"])
        self.assertEqual(res["status"], "bilibili_page_ok")
        self.assertEqual(res["verified_title"], "手把手做 RAG 评测_哔哩哔哩_bilibili")

        # Fallback page returns dead title
        dead_html = (
            "<html><head><title>视频不见了 - 哔哩哔哩</title></head><body>啥都木有</body></html>"
        ).encode("utf-8")
        mock_urlopen.side_effect = [err_412, _FakeHTTPResponse(dead_html, status=200)]
        res_dead = answer_tool.verify_single_video(
            "https://www.bilibili.com/video/BV1ab411c7mD/", title="测试稿件"
        )
        self.assertFalse(res_dead["verified"])
        self.assertEqual(res_dead["status"], "bilibili_page_dead")
        self.assertEqual(len(res_dead["fallback_search_links"]), 2)

    @mock.patch("answer_tool.urllib.request.urlopen")
    def test_generic_http_gzip_and_64kb_limit(self, mock_urlopen: mock.MagicMock) -> None:
        raw_html = (
            "<!doctype html><html><head><title>Official Docs &amp; Guide</title></head>"
            "<body>" + ("x" * 1000) + "</body></html>"
        ).encode("utf-8")
        gz_bytes = gzip.compress(raw_html)
        fake_resp = _FakeHTTPResponse(
            gz_bytes,
            status=200,
            headers={
                "Content-Type": "text/html; charset=utf-8",
                "Content-Encoding": "gzip",
            },
        )
        mock_urlopen.return_value = fake_resp

        res = answer_tool.verify_single_video("https://docs.example.org/rag")
        self.assertTrue(res["verified"])
        self.assertEqual(res["status"], "http_ok")
        self.assertEqual(res["verified_title"], "Official Docs & Guide")
        self.assertEqual(fake_resp.read_sizes, [65536])

        # Network error -> fallback links
        mock_urlopen.side_effect = urllib.error.URLError("timed out")
        res_err = answer_tool.verify_single_video("https://docs.example.org/broken")
        self.assertFalse(res_err["verified"])
        self.assertEqual(res_err["status"], "network_error")
        self.assertEqual(len(res_err["fallback_search_links"]), 2)

    @mock.patch("answer_tool.urllib.request.urlopen")
    def test_cli_verify_write_back_and_standalone_url(
        self, mock_urlopen: mock.MagicMock
    ) -> None:
        oembed_payload = json.dumps(
            {"title": "Verified YT Video", "author_name": "Channel"}
        ).encode("utf-8")
        mock_urlopen.return_value = _FakeHTTPResponse(oembed_payload, status=200)

        payload = _sample_valid_payload()
        payload["video_resources"].append(
            {
                "title": "待核验 YT 视频",
                "platform": "YouTube",
                "kind": "direct_video",
                "url": "https://www.youtube.com/watch?v=valid123456",
                "why_watch": "重点看第 10 分钟评估演示。",
                "verified": False,
                "verified_title": "",
            }
        )

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "draft.json"
            p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

            code, out, err = _run_cli(
                ["verify-videos", str(p), "--write-back", "--timeout", "5", "--json"]
            )
            self.assertEqual(code, 0, msg=err)
            rep = json.loads(out)
            self.assertTrue(rep["wrote_back"])
            self.assertTrue(rep["all_verified"])
            self.assertEqual(rep["verified_count"], 2)

            # Verify JSON file was updated and now passes strict validation
            updated = json.loads(p.read_text(encoding="utf-8"))
            self.assertTrue(updated["video_resources"][1]["verified"])
            self.assertEqual(
                updated["video_resources"][1]["verified_title"], "Verified YT Video"
            )
            v_code, _, _ = _run_cli(["validate", str(p), "--strict"])
            self.assertEqual(v_code, 0)

        # Standalone --url mode with multiple URLs
        code_u, out_u, _ = _run_cli(
            [
                "verify-videos",
                "--url",
                "https://search.bilibili.com/all?keyword=Python",
                "--url",
                "https://www.youtube.com/watch?v=valid123456",
                "--json",
            ]
        )
        self.assertEqual(code_u, 0)
        rep_u = json.loads(out_u)
        self.assertEqual(rep_u["total"], 2)
        self.assertTrue(rep_u["all_verified"])

        # Missing args & invalid --write-back usage
        code_bad1, _, _ = _run_cli(["verify-videos"])
        self.assertEqual(code_bad1, 2)
        code_bad2, _, _ = _run_cli(
            ["verify-videos", "--url", "https://example.com", "--write-back"]
        )
        self.assertEqual(code_bad2, 2)


class TestBuildSearchLinks(unittest.TestCase):
    def test_build_search_links_encoding_and_contract_compatibility(self) -> None:
        code, out, err = _run_cli(
            [
                "build-search-links",
                "--topic",
                "RAG 评测",
                "--keywords",
                "RAGAS，黄金数据集,Rerank",
                "--json",
            ]
        )
        self.assertEqual(code, 0, msg=err)
        items = json.loads(out)
        self.assertEqual(len(items), 3)

        platforms = [item["platform"] for item in items]
        self.assertEqual(platforms, ["Bilibili", "YouTube", "Official"])

        for item in items:
            self.assertEqual(item["kind"], "search_link")
            self.assertTrue(item["verified"])
            parsed = urllib.parse.urlparse(item["url"])
            self.assertEqual(parsed.scheme, "https")
            qs = urllib.parse.parse_qs(parsed.query)
            joined_values = " ".join(v for vals in qs.values() for v in vals)
            self.assertIn("RAG 评测", joined_values)
            self.assertIn("RAGAS", joined_values)
            self.assertIn("黄金数据集", joined_values)
            self.assertIn("Rerank", joined_values)

        # Plug directly into payload and validate strictly
        payload = _sample_valid_payload()
        payload["video_resources"] = items
        errors, _ = answer_tool.validate_data(payload, strict=True)
        self.assertEqual(errors, [])

    def test_build_search_links_text_mode(self) -> None:
        code, out, err = _run_cli(["build-search-links", "--topic", "Rust FFI"])
        self.assertEqual(code, 0, msg=err)
        self.assertIn("https://search.bilibili.com/all?", out)
        self.assertIn("https://www.youtube.com/results?", out)
        self.assertIn("https://github.com/search?", out)


class TestRender(unittest.TestCase):
    def test_render_all_five_sections_and_badges(self) -> None:
        payload = _sample_valid_payload()
        payload["how"]["modern_shortcuts"][0]["gain"] = "省成本 | 提质量\n两全其美"
        payload["video_resources"].extend(
            [
                {
                    "title": "核验通过的直链",
                    "platform": "YouTube",
                    "kind": "direct_video",
                    "url": "https://www.youtube.com/watch?v=ok123456789",
                    "why_watch": "看核心演示。",
                    "verified": True,
                    "verified_title": "Verified Official Walkthrough",
                },
                {
                    "title": "尚未核验的直链",
                    "platform": "Bilibili",
                    "kind": "direct_video",
                    "url": "https://www.bilibili.com/video/BV1xx411c7mD/",
                    "why_watch": "待验证后再看。",
                    "verified": False,
                    "verified_title": "",
                },
            ]
        )

        with tempfile.TemporaryDirectory() as tmp:
            jpath = Path(tmp) / "input.json"
            mpath = Path(tmp) / "out.md"
            jpath.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

            # Strict render must reject unverified direct_video and not create output
            code_strict, _, err_strict = _run_cli(
                ["render", str(jpath), "--output", str(mpath), "--strict"]
            )
            self.assertEqual(code_strict, 1)
            self.assertIn("拒绝渲染", err_strict)
            self.assertFalse(mpath.exists())

            # Standard render succeeds and writes Markdown
            code_ok, out_ok, _ = _run_cli(["render", str(jpath), "--output", str(mpath)])
            self.assertEqual(code_ok, 0)
            self.assertIn("Markdown 已渲染至", out_ok)
            md = mpath.read_text(encoding="utf-8")

            # Check all 5 fixed sections
            self.assertIn("## 一、是什么", md)
            self.assertIn("## 二、做什么", md)
            self.assertIn("## 三、为什么", md)
            self.assertIn("## 四、关键名词解释", md)
            self.assertIn("## 五、推荐视频学习地址", md)

            # Check micro-demo block and escaped table cell
            self.assertIn("eval_dataset.jsonl", md)
            self.assertIn(r"省成本 \| 提质量<br>两全其美", md)

            # Check all three video badges
            self.assertIn("[平台精准检索]", md)
            self.assertIn("[已核验直链]", md)
            self.assertIn("[待核验]", md)
            self.assertIn("Verified Official Walkthrough", md)

    def test_render_stdout_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            jpath = Path(tmp) / "ok.json"
            jpath.write_text(
                json.dumps(_sample_valid_payload(), ensure_ascii=False), encoding="utf-8"
            )
            code, out, _ = _run_cli(["render", str(jpath), "--strict"])
            self.assertEqual(code, 0)
            self.assertTrue(out.startswith("# 企业级 RAG 知识库问答评测与调优"))


class TestArchiveAndList(unittest.TestCase):
    def test_archive_list_and_upsert(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            archive_dir = tmp_path / "my_archive"

            # Empty list before archiving
            code_empty, out_empty, _ = _run_cli(
                ["list", "--dir", str(archive_dir), "--json"]
            )
            self.assertEqual(code_empty, 0)
            self.assertEqual(json.loads(out_empty), [])

            code_empty_txt, out_empty_txt, _ = _run_cli(
                ["list", "--dir", str(archive_dir)]
            )
            self.assertEqual(code_empty_txt, 0)
            self.assertIn("暂无记录", out_empty_txt)

            # Archive first item
            p1 = tmp_path / "a.json"
            d1 = _sample_valid_payload()
            p1.write_text(json.dumps(d1, ensure_ascii=False), encoding="utf-8")

            code_a1, out_a1, err_a1 = _run_cli(
                ["archive", str(p1), "--dir", str(archive_dir), "--strict", "--json"]
            )
            self.assertEqual(code_a1, 0, msg=err_a1)
            res1 = json.loads(out_a1)
            entry1 = res1["entry"]
            for required_key in (
                "date",
                "slug",
                "title",
                "domain",
                "markdown_path",
                "json_path",
            ):
                self.assertIn(required_key, entry1)
                self.assertTrue(entry1[required_key])
            self.assertTrue(Path(entry1["markdown_path"]).exists())
            self.assertTrue(Path(entry1["json_path"]).exists())
            self.assertTrue((archive_dir / "index.json").exists())

            # Re-archive same slug with updated title -> upsert (still 1 entry)
            d1["title"] = "企业级 RAG 知识库问答评测与调优（修订版）"
            p1.write_text(json.dumps(d1, ensure_ascii=False), encoding="utf-8")
            code_a1b, _, _ = _run_cli(
                ["archive", str(p1), "--dir", str(archive_dir)]
            )
            self.assertEqual(code_a1b, 0)

            # Archive second distinct slug
            d2 = _sample_valid_payload()
            d2["slug"] = "rust-ffi-port"
            d2["title"] = "C 库到 Rust FFI 安全封装工作流"
            d2["what"]["domain"] = "系统编程 / Rust FFI"
            p2 = tmp_path / "b.json"
            p2.write_text(json.dumps(d2, ensure_ascii=False), encoding="utf-8")
            code_a2, _, _ = _run_cli(["archive", str(p2), "--dir", str(archive_dir)])
            self.assertEqual(code_a2, 0)

            # List JSON should contain exactly 2 entries
            code_list, out_list, _ = _run_cli(
                ["list", "--dir", str(archive_dir), "--json"]
            )
            self.assertEqual(code_list, 0)
            entries = json.loads(out_list)
            self.assertEqual(len(entries), 2)
            by_slug = {e["slug"]: e for e in entries}
            self.assertEqual(
                by_slug["rag-eval-tuning"]["title"],
                "企业级 RAG 知识库问答评测与调优（修订版）",
            )
            self.assertEqual(by_slug["rust-ffi-port"]["domain"], "系统编程 / Rust FFI")

            # List text output
            code_txt, out_txt, _ = _run_cli(["list", "--dir", str(archive_dir)])
            self.assertEqual(code_txt, 0)
            self.assertIn("共 2 条", out_txt)
            self.assertIn("rust-ffi-port", out_txt)

    def test_archive_rejects_invalid_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text(json.dumps({"title": "only title"}), encoding="utf-8")
            code, _, err = _run_cli(["archive", str(bad), "--dir", str(Path(tmp) / "arch")])
            self.assertEqual(code, 1)
            self.assertIn("拒绝归档", err)


class TestConcurrentVerifyAndErrorCategories(unittest.TestCase):
    def test_video_verifiers_registry_contains_core_platforms(self) -> None:
        for key in ("search_link", "youtube", "bilibili", "generic_http"):
            self.assertIn(key, answer_tool.VIDEO_VERIFIERS)

    @mock.patch("answer_tool.urllib.request.urlopen")
    def test_concurrent_verify_preserves_order_deduplicates_and_uses_multiple_workers(
        self, mock_urlopen: mock.MagicMock
    ) -> None:
        call_counts: dict[str, int] = {}
        seen_threads: set[int] = set()
        lock = threading.Lock()
        # Synchronize 3 distinct URLs on a barrier so multi-worker execution is proven
        barrier = threading.Barrier(3, timeout=3.0)

        def _fake_urlopen(req, timeout=8.0):
            url = req.full_url
            with lock:
                call_counts[url] = call_counts.get(url, 0) + 1
                seen_threads.add(threading.get_ident())
            barrier.wait()
            if "slow.example.org" in url:
                time.sleep(0.04)
                body = b"<html><head><title>Slow Page</title></head></html>"
            elif "mid.example.org" in url:
                time.sleep(0.015)
                body = b"<html><head><title>Mid Page</title></head></html>"
            else:
                body = b"<html><head><title>Fast Page</title></head></html>"
            return _FakeHTTPResponse(body, status=200)

        mock_urlopen.side_effect = _fake_urlopen

        payload = _sample_valid_payload()
        payload["video_resources"] = [
            {
                "title": "慢速站点-首次",
                "platform": "Official",
                "kind": "direct_video",
                "url": "https://slow.example.org/a",
                "why_watch": "测试慢速节点保序。",
                "verified": False,
                "verified_title": "",
            },
            {
                "title": "中速站点",
                "platform": "Official",
                "kind": "direct_video",
                "url": "https://mid.example.org/b",
                "why_watch": "测试中速节点。",
                "verified": False,
                "verified_title": "",
            },
            {
                "title": "慢速站点-重复URL",
                "platform": "Official",
                "kind": "direct_video",
                "url": "https://slow.example.org/a",
                "why_watch": "应复用首次核验结果，不重复请求。",
                "verified": False,
                "verified_title": "",
            },
            {
                "title": "快速站点",
                "platform": "Official",
                "kind": "direct_video",
                "url": "https://fast.example.org/c",
                "why_watch": "测试快速节点保序。",
                "verified": False,
                "verified_title": "",
            },
        ]

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "batch.json"
            p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

            code, out, err = _run_cli(
                [
                    "verify-videos",
                    str(p),
                    "--workers",
                    "4",
                    "--write-back",
                    "--json",
                ]
            )
            self.assertEqual(code, 0, msg=err)
            rep = json.loads(out)
            self.assertEqual(rep["total"], 4)
            self.assertTrue(rep["all_verified"])
            self.assertTrue(rep["wrote_back"])

            # Strictly preserve input order and independent per-item metadata
            self.assertEqual(
                [r["url"] for r in rep["results"]],
                [
                    "https://slow.example.org/a",
                    "https://mid.example.org/b",
                    "https://slow.example.org/a",
                    "https://fast.example.org/c",
                ],
            )
            self.assertEqual([r["index"] for r in rep["results"]], [0, 1, 2, 3])
            self.assertEqual(
                [r["title"] for r in rep["results"]],
                ["慢速站点-首次", "中速站点", "慢速站点-重复URL", "快速站点"],
            )
            self.assertEqual(
                [r["verified_title"] for r in rep["results"]],
                ["Slow Page", "Mid Page", "Slow Page", "Fast Page"],
            )
            self.assertTrue(all(r["error_category"] == "none" for r in rep["results"]))

            # Deduplication: 4 entries with 3 unique URLs -> exactly 3 network calls
            self.assertEqual(sum(call_counts.values()), 3)
            self.assertEqual(call_counts["https://slow.example.org/a"], 1)
            # Multi-worker concurrency proven
            self.assertGreaterEqual(len(seen_threads), 2)

            # Write-back preserves order and updates both duplicate entries
            written = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(
                [v["verified_title"] for v in written["video_resources"]],
                ["Slow Page", "Mid Page", "Slow Page", "Fast Page"],
            )
            self.assertTrue(all(v["verified"] is True for v in written["video_resources"]))

    @mock.patch("answer_tool.urllib.request.urlopen")
    def test_workers_one_runs_serially_and_invalid_workers_rejected(
        self, mock_urlopen: mock.MagicMock
    ) -> None:
        seen_threads: set[int] = set()

        def _fake_urlopen(req, timeout=8.0):
            seen_threads.add(threading.get_ident())
            return _FakeHTTPResponse(b"<html><head><title>Serial OK</title></head></html>")

        mock_urlopen.side_effect = _fake_urlopen
        code, out, err = _run_cli(
            [
                "verify-videos",
                "--url",
                "https://example.org/1",
                "--url",
                "https://example.org/2",
                "--workers",
                "1",
                "--json",
            ]
        )
        self.assertEqual(code, 0, msg=err)
        self.assertEqual(len(seen_threads), 1)
        self.assertIn(threading.get_ident(), seen_threads)
        rep = json.loads(out)
        self.assertEqual(rep["verified_count"], 2)

        # Invalid --workers < 1
        bad_code, _, bad_err = _run_cli(
            ["verify-videos", "--url", "https://example.org/1", "--workers", "0"]
        )
        self.assertEqual(bad_code, 2)
        self.assertIn("--workers", bad_err)

    @mock.patch("answer_tool.urllib.request.urlopen")
    def test_error_category_classification_coverage(self, mock_urlopen: mock.MagicMock) -> None:
        # 1. invalid_url
        res_invalid = answer_tool.verify_single_video("not-a-valid-url")
        self.assertFalse(res_invalid["verified"])
        self.assertEqual(res_invalid["error_category"], "invalid_url")

        # 2. http_404 (YouTube oEmbed)
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://www.youtube.com/oembed", code=404, msg="Not Found", hdrs=None, fp=None
        )
        res_404 = answer_tool.verify_single_video("https://youtu.be/missing12345")
        self.assertEqual(res_404["error_category"], "http_404")
        self.assertEqual(res_404["http_status"], 404)

        # 3. http_412_rate_limited (Bilibili API 412 + page 412)
        err_412 = urllib.error.HTTPError(
            url="https://www.bilibili.com/video/BV1ab411c7mD/",
            code=412,
            msg="Precondition Failed",
            hdrs=None,
            fp=None,
        )
        mock_urlopen.side_effect = [err_412, err_412]
        res_412 = answer_tool.verify_single_video(
            "https://www.bilibili.com/video/BV1ab411c7mD/"
        )
        self.assertEqual(res_412["error_category"], "http_412_rate_limited")
        self.assertEqual(res_412["http_status"], 412)

        # 4. http_5xx (Generic HTTP 503)
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://docs.example.org/down",
            code=503,
            msg="Service Unavailable",
            hdrs=None,
            fp=None,
        )
        res_5xx = answer_tool.verify_single_video("https://docs.example.org/down")
        self.assertEqual(res_5xx["error_category"], "http_5xx")
        self.assertEqual(res_5xx["http_status"], 503)

        # 5. timeout (socket.timeout and URLError wrapping TimeoutError)
        mock_urlopen.side_effect = socket.timeout("read timed out")
        res_to1 = answer_tool.verify_single_video("https://docs.example.org/slow")
        self.assertEqual(res_to1["error_category"], "timeout")

        mock_urlopen.side_effect = urllib.error.URLError(TimeoutError("connect timed out"))
        res_to2 = answer_tool.verify_single_video("https://youtu.be/timeout1234")
        self.assertEqual(res_to2["error_category"], "timeout")

        # 6. network_error (non-timeout URLError)
        mock_urlopen.side_effect = urllib.error.URLError("Connection refused")
        res_net = answer_tool.verify_single_video("https://docs.example.org/refused")
        self.assertEqual(res_net["error_category"], "network_error")

        # 7. platform_unavailable (Bilibili API non-zero code)
        mock_urlopen.side_effect = None
        mock_urlopen.return_value = _FakeHTTPResponse(
            json.dumps({"code": -404, "message": "啥都木有"}).encode("utf-8"), status=200
        )
        res_plat = answer_tool.verify_single_video(
            "https://www.bilibili.com/video/BV1gone000000/"
        )
        self.assertEqual(res_plat["error_category"], "platform_unavailable")

        # 8. none (verified ok)
        res_ok = answer_tool.verify_single_video(
            "https://search.bilibili.com/all?keyword=Python"
        )
        self.assertTrue(res_ok["verified"])
        self.assertEqual(res_ok["error_category"], "none")


class TestTimestampsAndMermaidDiagram(unittest.TestCase):
    def test_timestamps_validation_valid_and_invalid(self) -> None:
        # Omitted timestamps -> valid
        p_omit = _sample_valid_payload()
        errors, _ = answer_tool.validate_data(p_omit, strict=True)
        self.assertEqual(errors, [])

        # Empty timestamps list -> valid
        p_empty = _sample_valid_payload()
        p_empty["video_resources"][0]["timestamps"] = []
        errors, _ = answer_tool.validate_data(p_empty, strict=True)
        self.assertEqual(errors, [])

        # Valid MM:SS and H:MM:SS timestamps -> valid
        p_ok = _sample_valid_payload()
        p_ok["video_resources"][0]["timestamps"] = [
            {"time": "03:45", "topic": "混合检索核心架构"},
            {"time": "1:05:20", "topic": "生产级 Reranker 延迟优化"},
        ]
        errors, _ = answer_tool.validate_data(p_ok, strict=True)
        self.assertEqual(errors, [])

        # Invalid: timestamps is not a list
        p_not_list = _sample_valid_payload()
        p_not_list["video_resources"][0]["timestamps"] = "03:45"
        errors, _ = answer_tool.validate_data(p_not_list)
        self.assertTrue(any("timestamps 必须为数组" in e for e in errors))

        # Invalid: element not dict, bad time format, empty topic
        p_bad_items = _sample_valid_payload()
        p_bad_items["video_resources"][0]["timestamps"] = [
            "not-a-dict",
            {"time": "3分45秒", "topic": "非法时间格式"},
            {"time": "123:45", "topic": "超长分钟格式"},
            {"time": "08:10", "topic": "   "},
        ]
        errors, _ = answer_tool.validate_data(p_bad_items)
        self.assertTrue(any("timestamps[0] 必须为对象" in e for e in errors))
        self.assertTrue(any("timestamps[1].time" in e for e in errors))
        self.assertTrue(any("timestamps[2].time" in e for e in errors))
        self.assertTrue(any("timestamps[3].topic" in e for e in errors))

    def test_timestamps_render_markdown_subitems(self) -> None:
        payload = _sample_valid_payload()
        payload["video_resources"][0]["timestamps"] = [
            {"time": "03:45", "topic": "重点内容 A"},
            {"time": "1:12:08", "topic": "重点内容 B"},
        ]
        md = answer_tool.render_markdown(payload)
        self.assertIn("   - **关键时间戳**：\n", md)
        self.assertIn("     - `03:45` 重点内容 A\n", md)
        self.assertIn("     - `1:12:08` 重点内容 B\n", md)

        # Without timestamps -> no timestamp block rendered
        md_plain = answer_tool.render_markdown(_sample_valid_payload())
        self.assertNotIn("关键时间戳", md_plain)

    def test_render_include_diagram_lr_td_and_sanitization(self) -> None:
        # Default render does NOT include mermaid diagram
        payload = _sample_valid_payload()
        payload["how"]["workflow_stages"][0]["stage"] = '构建 "黄金" [评测集]\n含换行'
        md_default = answer_tool.render_markdown(payload)
        self.assertNotIn("```mermaid", md_default)

        # 3 stages (<= 4) -> flowchart LR + sanitized special characters
        with tempfile.TemporaryDirectory() as tmp:
            jpath = Path(tmp) / "lr.json"
            jpath.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            code, md_lr, err = _run_cli(["render", str(jpath), "--include-diagram", "--strict"])
            self.assertEqual(code, 0, msg=err)

        how_idx = md_lr.index("## 二、做什么（小白进阶版可复用工作流）")
        mermaid_idx = md_lr.index("```mermaid")
        stage1_idx = md_lr.index("### 阶段 1：")
        self.assertLess(how_idx, mermaid_idx)
        self.assertLess(mermaid_idx, stage1_idx)
        self.assertIn("```mermaid\nflowchart LR\n", md_lr)
        self.assertIn(
            'S1["阶段 1：构建 \'黄金\' (评测集) 含换行"] --> S2["阶段 2：混合检索与重排基线"]',
            md_lr,
        )
        self.assertIn('S2 --> S3["阶段 3：生成护栏与回归验收"]', md_lr)

        # Extract mermaid block and verify no unescaped quotes/brackets/newlines inside labels
        block = md_lr.split("```mermaid\n", 1)[1].split("\n```", 1)[0]
        self.assertNotIn("\n含换行", block)

        # 5 stages (>= 5) -> flowchart TD
        p5 = _sample_valid_payload()
        base_stage = copy.deepcopy(p5["how"]["workflow_stages"][0])
        p5["how"]["workflow_stages"] = [
            {**copy.deepcopy(base_stage), "stage": f"阶段{i}：步骤{i}"} for i in range(1, 6)
        ]
        md_td = answer_tool.render_markdown(p5, include_diagram=True)
        self.assertIn("```mermaid\nflowchart TD\n", md_td)
        self.assertIn('S1["阶段 1：步骤1"] --> S2["阶段 2：步骤2"]', md_td)
        self.assertIn('S4 --> S5["阶段 5：步骤5"]', md_td)


class TestCLISubprocessEndToEnd(unittest.TestCase):
    def _run_subprocess(self, *cli_args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT_PATH), *cli_args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )

    def test_full_cli_pipeline_in_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            draft_json = tmp_path / "workflow.json"
            rendered_md = tmp_path / "workflow.md"
            archive_dir = tmp_path / "archive_store"

            # 1. template -> write skeleton JSON
            r_tpl = self._run_subprocess("template", "--output", str(draft_json))
            self.assertEqual(r_tpl.returncode, 0, msg=r_tpl.stderr)
            self.assertTrue(draft_json.exists())

            # 2. build-search-links -> generate strict-valid search links
            r_links = self._run_subprocess(
                "build-search-links",
                "--topic",
                "Python 并发工程",
                "--keywords",
                "ThreadPoolExecutor,AST",
                "--json",
            )
            self.assertEqual(r_links.returncode, 0, msg=r_links.stderr)
            links = json.loads(r_links.stdout)
            self.assertEqual(len(links), 3)
            links[0]["timestamps"] = [{"time": "04:20", "topic": "线程池保序模式"}]

            # Populate draft JSON with generated search links
            data = json.loads(draft_json.read_text(encoding="utf-8"))
            data["slug"] = "python-concurrency-e2e"
            data["title"] = "Python 并发工程端到端测试"
            data["video_resources"] = links
            draft_json.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )

            # 3. validate --strict
            r_val = self._run_subprocess("validate", str(draft_json), "--strict", "--json")
            self.assertEqual(r_val.returncode, 0, msg=r_val.stderr)
            val_report = json.loads(r_val.stdout)
            self.assertTrue(val_report["valid"])
            self.assertEqual(val_report["errors"], [])

            # 4. render --include-diagram --strict
            r_ren = self._run_subprocess(
                "render",
                str(draft_json),
                "--output",
                str(rendered_md),
                "--strict",
                "--include-diagram",
            )
            self.assertEqual(r_ren.returncode, 0, msg=r_ren.stderr)
            md_text = rendered_md.read_text(encoding="utf-8")
            self.assertIn("```mermaid\nflowchart LR\n", md_text)
            self.assertIn("   - **关键时间戳**：", md_text)
            self.assertIn("     - `04:20` 线程池保序模式", md_text)

            # 5. archive --strict
            r_arch = self._run_subprocess(
                "archive",
                str(draft_json),
                "--dir",
                str(archive_dir),
                "--strict",
                "--json",
            )
            self.assertEqual(r_arch.returncode, 0, msg=r_arch.stderr)
            arch_report = json.loads(r_arch.stdout)
            self.assertEqual(arch_report["entry"]["slug"], "python-concurrency-e2e")
            self.assertTrue(Path(arch_report["entry"]["markdown_path"]).exists())

            # 6. list
            r_list = self._run_subprocess("list", "--dir", str(archive_dir), "--json")
            self.assertEqual(r_list.returncode, 0, msg=r_list.stderr)
            entries = json.loads(r_list.stdout)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["slug"], "python-concurrency-e2e")
            self.assertEqual(entries[0]["title"], "Python 并发工程端到端测试")


if __name__ == "__main__":
    unittest.main()
