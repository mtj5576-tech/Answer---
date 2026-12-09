#!/usr/bin/env python3
"""CLI tool for the `answer` skill: template, validate, verify-videos,
build-search-links, render, archive, and list.

Pure Python 3.10+ standard library implementation, UTF-8 safe on Windows PowerShell.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import copy
import datetime as dt
import gzip
import html
import json
import re
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable


def _configure_stdio() -> None:
    """Force UTF-8 stdout/stderr on Windows PowerShell without breaking StringIO."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


_configure_stdio()

ALLOWED_PLATFORMS = ("Bilibili", "YouTube", "Official", "Other")
ALLOWED_KINDS = ("direct_video", "search_link")
ERROR_CATEGORIES = (
    "none",
    "invalid_url",
    "http_404",
    "http_412_rate_limited",
    "http_5xx",
    "timeout",
    "network_error",
    "platform_unavailable",
)
LONG_TEXT_WARNING_LIMIT = 300
MAX_HTML_READ_BYTES = 65536  # 64 KB
DEFAULT_TIMEOUT = 8.0
DEFAULT_MAX_WORKERS = 8
DEFAULT_ARCHIVE_DIR = Path(__file__).resolve().parent.parent / "archive"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

BILIBILI_DEAD_MARKERS = ("视频不见了", "啥都木有", "404")
BILIBILI_RETRYABLE_CODES = (-412, -352, -509, -500, -503)
BILIBILI_BVID_RE = re.compile(r"(BV[0-9A-Za-z]+)")
TITLE_TAG_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
CHARSET_RE = re.compile(r"charset=([A-Za-z0-9._-]+)", re.IGNORECASE)
SLUG_RECOMMENDED_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
INVALID_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
TIMESTAMP_RE = re.compile(r"^\d{1,2}:\d{2}(?::\d{2})?$")
STAGE_PREFIX_RE = re.compile(r"^\s*(?:阶段\s*)?\d+\s*[\.、:：)\）]\s*")


def build_template() -> dict[str, Any]:
    """Return a standard JSON skeleton adhering to the unified answer data contract."""
    return {
        "title": "项目或主题标题",
        "slug": "short-english-or-pinyin-slug",
        "what": {
            "domain": "所属专业领域与细分方向",
            "project_type": "项目或任务类型",
            "top15_edge": "前50%做到什么 vs 前15%真正死磕的核心胜负手",
            "anti_cheat_redline": "容易骗过外行的虚假跑分/指标，以及真实达标红线",
        },
        "how": {
            "workflow_stages": [
                {
                    "stage": "阶段1：问题定义与基线建立",
                    "goal": "本阶段目标",
                    "artifact": "关键产出物",
                    "pass_signal": "过关信号/验证方式",
                    "demo": "具体直观的步骤微演示（如命令示例、最小输入输出样例或关键操作片段）",
                },
                {
                    "stage": "阶段2：核心实现与高杠杆优化",
                    "goal": "本阶段目标",
                    "artifact": "关键产出物",
                    "pass_signal": "过关信号/验证方式",
                    "demo": "具体直观的步骤微演示（如命令示例、最小输入输出样例或关键操作片段）",
                },
                {
                    "stage": "阶段3：真实场景验收与交付",
                    "goal": "本阶段目标",
                    "artifact": "关键产出物",
                    "pass_signal": "过关信号/验证方式",
                    "demo": "具体直观的步骤微演示（如命令示例、最小输入输出样例或关键操作片段）",
                },
            ],
            "modern_shortcuts": [
                {
                    "name": "前沿方案名称",
                    "traditional": "传统笨办法",
                    "modern": "现代前沿高杠杆做法",
                    "gain": "省掉了什么成本或拉高了什么质量上限",
                }
            ],
        },
        "why": {
            "tool_choices": [
                {
                    "tool": "核心工具或框架",
                    "reason": "为什么选它而不是传统/默认方案",
                    "risk_if_skipped": "不这么做会踩什么坑",
                }
            ],
            "delegate_to_agent": ["可以放心交给 Agent 的底层细节1"],
            "must_learn_20pct": ["必须由用户掌握的20%核心认知1"],
            "expert_checks": [
                "内行验收拷问1（用来检查 Agent 是否跑偏或刷假分）",
                "内行验收拷问2（核查真实边界条件或可复现证据）",
            ],
            "reusable_prompt": "下次遇到同类项目可直接复用的专家级需求约束句",
        },
        "glossary": [
            {
                "term": "专业名词1",
                "plain_meaning": "一句话大白话解释",
                "role_in_project": "在本项目里起什么作用",
            },
            {
                "term": "专业名词2",
                "plain_meaning": "一句话大白话解释",
                "role_in_project": "在本项目里起什么作用",
            },
        ],
        "video_resources": [
            {
                "title": "视频或检索主题标题",
                "platform": "Bilibili",
                "kind": "search_link",
                "url": "https://search.bilibili.com/all?keyword=example",
                "why_watch": "解决什么认知盲区 / 建议重点看哪部分",
                "verified": False,
                "verified_title": "",
            }
        ],
    }


# ---------------------------------------------------------------------------
# Validation helpers & schema validator
# ---------------------------------------------------------------------------


def _is_non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_valid_http_url(url: Any) -> bool:
    if not isinstance(url, str):
        return False
    stripped = url.strip()
    if not stripped or any(ch.isspace() for ch in stripped):
        return False
    try:
        parsed = urllib.parse.urlparse(stripped)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _check_text_length(
    value: str, field_path: str, warnings: list[str], limit: int = LONG_TEXT_WARNING_LIMIT
) -> None:
    length = len(value.strip())
    if length > limit:
        warnings.append(
            f"{field_path} 文案共 {length} 字（超过 {limit} 字），建议精简以符合 1 分钟速读原则。"
        )


def _require_non_empty_str(
    mapping: dict[str, Any],
    key: str,
    field_path: str,
    errors: list[str],
    warnings: list[str],
    *,
    check_length: bool = True,
) -> str | None:
    value = mapping.get(key)
    if not _is_non_empty_str(value):
        errors.append(f"{field_path} 必须为非空字符串。")
        return None
    if check_length:
        _check_text_length(value, field_path, warnings)
    return value


def _validate_dict_list(
    items: Any,
    field_path: str,
    required_keys: tuple[str, ...],
    errors: list[str],
    warnings: list[str],
    *,
    min_len: int = 1,
    max_len: int | None = None,
    unit: str = "条",
) -> None:
    if not isinstance(items, list):
        errors.append(f"{field_path} 必须为数组（list）。")
        return
    if max_len is not None:
        if not (min_len <= len(items) <= max_len):
            errors.append(
                f"{field_path} 必须包含 {min_len} 到 {max_len} {unit}，当前为 {len(items)} {unit}。"
            )
    elif len(items) < min_len:
        if min_len == 1:
            errors.append(f"{field_path} 至少包含 1 {unit}。")
        else:
            errors.append(
                f"{field_path} 至少包含 {min_len} {unit}，当前为 {len(items)} {unit}。"
            )
    for idx, item in enumerate(items):
        prefix = f"{field_path}[{idx}]"
        if not isinstance(item, dict):
            errors.append(f"{prefix} 必须为对象（dict）。")
            continue
        for key in required_keys:
            _require_non_empty_str(item, key, f"{prefix}.{key}", errors, warnings)


def _validate_str_list(
    items: Any,
    field_path: str,
    errors: list[str],
    warnings: list[str],
    *,
    min_len: int = 1,
    max_len: int | None = None,
) -> None:
    if not isinstance(items, list):
        errors.append(f"{field_path} 必须为数组（list）。")
        return
    if max_len is not None:
        if not (min_len <= len(items) <= max_len):
            errors.append(
                f"{field_path} 必须包含 {min_len} 到 {max_len} 条，当前为 {len(items)} 条。"
            )
    elif len(items) < min_len:
        if min_len == 1:
            errors.append(f"{field_path} 至少包含 1 条。")
        else:
            errors.append(f"{field_path} 至少包含 {min_len} 条，当前为 {len(items)} 条。")
    for idx, item in enumerate(items):
        item_path = f"{field_path}[{idx}]"
        if not _is_non_empty_str(item):
            errors.append(f"{item_path} 必须为非空字符串。")
        else:
            _check_text_length(item, item_path, warnings)


def _validate_top_level(data: dict[str, Any], errors: list[str], warnings: list[str]) -> None:
    _require_non_empty_str(data, "title", "title", errors, warnings)
    slug = _require_non_empty_str(data, "slug", "slug", errors, warnings, check_length=False)
    if slug is None:
        return
    if INVALID_FILENAME_CHARS_RE.search(slug):
        errors.append("slug 包含非法路径或文件名字符。")
    elif not SLUG_RECOMMENDED_RE.match(slug.strip()):
        warnings.append(
            f"slug '{slug}' 建议使用小写英文/拼音加连字符格式（例如 rag-eval-pipeline）。"
        )


def _validate_what(what: Any, errors: list[str], warnings: list[str]) -> None:
    if not isinstance(what, dict):
        errors.append("what 必须为对象（dict）。")
        return
    for key in ("domain", "project_type", "top15_edge", "anti_cheat_redline"):
        _require_non_empty_str(what, key, f"what.{key}", errors, warnings)


def _validate_how(how: Any, errors: list[str], warnings: list[str]) -> None:
    if not isinstance(how, dict):
        errors.append("how 必须为对象（dict）。")
        return
    _validate_dict_list(
        how.get("workflow_stages"),
        "how.workflow_stages",
        ("stage", "goal", "artifact", "pass_signal", "demo"),
        errors,
        warnings,
        min_len=3,
        max_len=6,
        unit="个阶段",
    )
    _validate_dict_list(
        how.get("modern_shortcuts"),
        "how.modern_shortcuts",
        ("name", "traditional", "modern", "gain"),
        errors,
        warnings,
        min_len=1,
        max_len=3,
    )


def _validate_why(why: Any, errors: list[str], warnings: list[str]) -> None:
    if not isinstance(why, dict):
        errors.append("why 必须为对象（dict）。")
        return
    _validate_dict_list(
        why.get("tool_choices"),
        "why.tool_choices",
        ("tool", "reason", "risk_if_skipped"),
        errors,
        warnings,
        min_len=1,
    )
    _validate_str_list(why.get("delegate_to_agent"), "why.delegate_to_agent", errors, warnings, min_len=1)
    _validate_str_list(
        why.get("must_learn_20pct"), "why.must_learn_20pct", errors, warnings, min_len=1, max_len=3
    )
    _validate_str_list(why.get("expert_checks"), "why.expert_checks", errors, warnings, min_len=2)
    _require_non_empty_str(why, "reusable_prompt", "why.reusable_prompt", errors, warnings)


def _validate_video_timestamps(
    item: dict[str, Any], prefix: str, errors: list[str], warnings: list[str]
) -> None:
    if "timestamps" not in item:
        return
    timestamps = item["timestamps"]
    if not isinstance(timestamps, list):
        errors.append(f"{prefix}.timestamps 必须为数组（list）。")
        return
    for ts_idx, ts in enumerate(timestamps):
        ts_prefix = f"{prefix}.timestamps[{ts_idx}]"
        if not isinstance(ts, dict):
            errors.append(f"{ts_prefix} 必须为对象（dict）。")
            continue
        raw_time = ts.get("time")
        if not _is_non_empty_str(raw_time) or not TIMESTAMP_RE.match(raw_time.strip()):
            errors.append(
                f"{ts_prefix}.time 必须为合法时间戳字符串（格式如 03:45 或 1:02:30）。"
            )
        _require_non_empty_str(ts, "topic", f"{ts_prefix}.topic", errors, warnings)


def _validate_single_video_entry(
    item: Any,
    prefix: str,
    errors: list[str],
    warnings: list[str],
    *,
    strict: bool,
) -> None:
    if not isinstance(item, dict):
        errors.append(f"{prefix} 必须为对象（dict）。")
        return

    _require_non_empty_str(item, "title", f"{prefix}.title", errors, warnings)
    platform = item.get("platform")
    if not isinstance(platform, str) or platform not in ALLOWED_PLATFORMS:
        errors.append(f"{prefix}.platform 必须为 {' / '.join(ALLOWED_PLATFORMS)} 之一。")

    kind = item.get("kind")
    if not isinstance(kind, str) or kind not in ALLOWED_KINDS:
        errors.append(f"{prefix}.kind 必须为 {' / '.join(ALLOWED_KINDS)} 之一。")

    url = item.get("url")
    if not _is_valid_http_url(url):
        errors.append(f"{prefix}.url 必须为合法的 http(s) URL。")
    elif kind == "search_link":
        params = urllib.parse.parse_qs(urllib.parse.urlparse(url.strip()).query)
        if not any(any(val.strip() for val in vals) for vals in params.values()):
            warnings.append(f"{prefix}.url 为检索链接但缺少非空查询参数。")

    _require_non_empty_str(item, "why_watch", f"{prefix}.why_watch", errors, warnings)

    verified = item.get("verified", False)
    if not isinstance(verified, bool):
        errors.append(f"{prefix}.verified 必须为布尔值（true/false）。")
        verified_bool = False
    else:
        verified_bool = verified

    if "verified_title" in item and not isinstance(item["verified_title"], str):
        errors.append(f"{prefix}.verified_title 必须为字符串。")

    _validate_video_timestamps(item, prefix, errors, warnings)

    if kind == "direct_video" and verified_bool is not True:
        msg = (
            f"{prefix} 是 direct_video 但未通过核验（verified != true），"
            "请先运行 verify-videos --write-back 核验或降级为 search_link。"
        )
        (errors if strict else warnings).append(msg)


def _validate_videos(
    videos: Any, errors: list[str], warnings: list[str], *, strict: bool
) -> None:
    if not isinstance(videos, list):
        errors.append("video_resources 必须为数组（list）。")
        return
    if len(videos) < 1:
        errors.append("video_resources 至少包含 1 条。")
    for idx, item in enumerate(videos):
        _validate_single_video_entry(
            item, f"video_resources[{idx}]", errors, warnings, strict=strict
        )


def validate_data(data: Any, *, strict: bool = False) -> tuple[list[str], list[str]]:
    """Validate an answer JSON payload against the unified contract.

    Returns (errors, warnings).
    """
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(data, dict):
        return (["顶层 JSON 必须是一个对象（dict）。"], warnings)

    _validate_top_level(data, errors, warnings)
    _validate_what(data.get("what"), errors, warnings)
    _validate_how(data.get("how"), errors, warnings)
    _validate_why(data.get("why"), errors, warnings)
    _validate_dict_list(
        data.get("glossary"),
        "glossary",
        ("term", "plain_meaning", "role_in_project"),
        errors,
        warnings,
        min_len=2,
    )
    _validate_videos(data.get("video_resources"), errors, warnings, strict=strict)
    return errors, warnings


# ---------------------------------------------------------------------------
# Search links & video verification
# ---------------------------------------------------------------------------


def _parse_keywords(raw_keywords: str | None) -> list[str]:
    if not raw_keywords:
        return []
    parts = re.split(r"[,，]+", raw_keywords)
    result: list[str] = []
    seen: set[str] = set()
    for part in parts:
        cleaned = part.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def build_search_links(
    topic: str, keywords: list[str] | None = None
) -> list[dict[str, Any]]:
    """Build standard video_resources entries for Bilibili, YouTube, and GitHub/Official search."""
    cleaned_topic = topic.strip()
    if not cleaned_topic:
        raise ValueError("topic 不能为空。")

    kw_list = [kw.strip() for kw in (keywords or []) if kw and kw.strip()]
    query_tokens = [cleaned_topic] + [kw for kw in kw_list if kw != cleaned_topic]
    query_text = " ".join(query_tokens)

    bili_url = "https://search.bilibili.com/all?" + urllib.parse.urlencode({"keyword": query_text})
    yt_url = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": query_text})
    gh_url = "https://github.com/search?" + urllib.parse.urlencode(
        {"q": query_text, "type": "repositories"}
    )

    kw_hint = f"（关键词：{'、'.join(kw_list)}）" if kw_list else ""
    return [
        {
            "title": f"Bilibili 精准检索：{cleaned_topic}{kw_hint}",
            "platform": "Bilibili",
            "kind": "search_link",
            "url": bili_url,
            "why_watch": f"快速浏览中文实战讲解与避坑复盘，优先筛选播放量与近期更新的 {cleaned_topic} 实操视频。",
            "verified": True,
            "verified_title": f"Bilibili 检索：{query_text}",
        },
        {
            "title": f"YouTube 精准检索：{cleaned_topic}{kw_hint}",
            "platform": "YouTube",
            "kind": "search_link",
            "url": yt_url,
            "why_watch": f"查看英文一手架构拆解、官方 Keynote 与工程深潜，补齐 {cleaned_topic} 前沿视角。",
            "verified": True,
            "verified_title": f"YouTube 检索：{query_text}",
        },
        {
            "title": f"GitHub / 官方实践检索：{cleaned_topic}{kw_hint}",
            "platform": "Official",
            "kind": "search_link",
            "url": gh_url,
            "why_watch": f"查找 {cleaned_topic} 高星开源样板、官方示例仓库与最新最佳实践代码。",
            "verified": True,
            "verified_title": f"GitHub 检索：{query_text}",
        },
    ]


def _build_fallback_search_links(query_hint: str) -> list[dict[str, Any]]:
    hint = query_hint.strip() or "tutorial"
    all_links = build_search_links(hint)
    return [item for item in all_links if item["platform"] in ("Bilibili", "YouTube")]


def _is_search_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path.lower()
    if (host == "youtube.com" or host.endswith(".youtube.com")) and path.startswith("/results"):
        return True
    return host == "search.bilibili.com"


def _is_youtube_direct_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path or ""
    if host == "youtu.be" and len(path.strip("/")) > 0:
        return True
    if host == "youtube.com" or host.endswith(".youtube.com"):
        if path.startswith("/watch"):
            qs = urllib.parse.parse_qs(parsed.query)
            return bool(qs.get("v") and qs["v"][0].strip())
        if path.startswith("/shorts/") or path.startswith("/live/") or path.startswith("/embed/"):
            return len(path.strip("/").split("/")) >= 2
    return False


def _extract_bilibili_bvid(url: str) -> str | None:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if not (host == "bilibili.com" or host.endswith(".bilibili.com")):
        return None
    if host == "search.bilibili.com":
        return None
    match = BILIBILI_BVID_RE.search(parsed.path)
    return match.group(1) if match else None


def _decode_response_bytes(raw: bytes, headers: Any) -> str:
    content_encoding = ""
    content_type = ""
    if headers is not None:
        get_header = getattr(headers, "get", None)
        if callable(get_header):
            content_encoding = (get_header("Content-Encoding") or "").lower()
            content_type = get_header("Content-Type") or ""

    data = raw
    if "gzip" in content_encoding:
        try:
            data = gzip.decompress(raw)
        except Exception:
            data = raw

    charset = "utf-8"
    match = CHARSET_RE.search(content_type)
    if match:
        charset = match.group(1).strip()

    try:
        return data.decode(charset, errors="replace")
    except LookupError:
        return data.decode("utf-8", errors="replace")


def _extract_html_title(html_text: str) -> str:
    match = TITLE_TAG_RE.search(html_text)
    if not match:
        return ""
    raw_title = html.unescape(match.group(1))
    return re.sub(r"\s+", " ", raw_title).strip()


def _http_get(
    url: str,
    *,
    timeout: float = DEFAULT_TIMEOUT,
    headers: dict[str, str] | None = None,
    max_bytes: int | None = MAX_HTML_READ_BYTES,
) -> tuple[int, bytes, Any]:
    req_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/json,application/xhtml+xml;q=0.9,*/*;q=0.8",
        "Accept-Encoding": "identity",
    }
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        status = getattr(resp, "status", None)
        if status is None:
            getcode = getattr(resp, "getcode", None)
            status = getcode() if callable(getcode) else 200
        body = resp.read(max_bytes) if max_bytes is not None else resp.read()
        resp_headers = getattr(resp, "headers", None)
        return int(status), body, resp_headers


def _derive_fallback_hint(url: str, title: str = "", context_topic: str = "") -> str:
    if title.strip():
        return title.strip()
    if context_topic.strip():
        return context_topic.strip()
    parsed = urllib.parse.urlparse(url)
    path_words = [seg for seg in re.split(r"[/\-_]+", parsed.path) if seg]
    if path_words:
        return " ".join(path_words[-2:])
    return parsed.hostname or "tutorial"


def _classify_http_status(http_status: int) -> str:
    if http_status == 404:
        return "http_404"
    if http_status in (412, 429):
        return "http_412_rate_limited"
    if 500 <= http_status <= 599:
        return "http_5xx"
    return "platform_unavailable"


def _classify_exception(exc: BaseException) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return _classify_http_status(int(exc.code))
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "timeout"
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", None)
        if isinstance(reason, (TimeoutError, socket.timeout)):
            return "timeout"
        reason_text = str(reason or exc).lower()
        if "timed out" in reason_text or "timeout" in reason_text:
            return "timeout"
        return "network_error"
    if isinstance(exc, json.JSONDecodeError):
        return "platform_unavailable"
    exc_text = str(exc).lower()
    if "timed out" in exc_text or "timeout" in exc_text:
        return "timeout"
    return "network_error"


def _make_verify_failure(
    raw_url: str,
    *,
    kind: str | None,
    status: str,
    error: str,
    error_category: str,
    fallback_hint: str,
    http_status: int | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "url": raw_url,
        "kind": kind or "direct_video",
        "verified": False,
        "verified_title": "",
        "status": status,
        "error_category": error_category,
        "error": error,
        "fallback_search_links": _build_fallback_search_links(fallback_hint),
    }
    if http_status is not None:
        result["http_status"] = http_status
    return result


def _verify_search_link(
    raw_url: str,
    kind: str | None,
    title: str,
    fallback_hint: str,
    timeout: float,
) -> dict[str, Any]:
    del timeout
    params = urllib.parse.parse_qs(urllib.parse.urlparse(raw_url).query)
    non_empty_values = [v.strip() for vals in params.values() for v in vals if v.strip()]
    if not non_empty_values:
        return _make_verify_failure(
            raw_url,
            kind=kind,
            status="search_link_missing_query",
            error="检索链接缺少非空查询参数。",
            error_category="invalid_url",
            fallback_hint=fallback_hint,
        )
    return {
        "url": raw_url,
        "kind": "search_link",
        "verified": True,
        "verified_title": title.strip() or f"检索：{' '.join(non_empty_values)}",
        "status": "search_link_valid",
        "error_category": "none",
    }


def _verify_youtube_oembed(
    raw_url: str,
    kind: str | None,
    title: str,
    fallback_hint: str,
    timeout: float,
) -> dict[str, Any]:
    del title
    oembed_url = "https://www.youtube.com/oembed?" + urllib.parse.urlencode(
        {"url": raw_url, "format": "json"}
    )
    try:
        http_status, body, resp_headers = _http_get(
            oembed_url, timeout=timeout, max_bytes=MAX_HTML_READ_BYTES
        )
        if http_status == 200:
            payload = json.loads(_decode_response_bytes(body, resp_headers))
            return {
                "url": raw_url,
                "kind": kind or "direct_video",
                "verified": True,
                "verified_title": str(payload.get("title") or "").strip(),
                "author_name": str(payload.get("author_name") or "").strip(),
                "http_status": http_status,
                "status": "youtube_oembed_ok",
                "error_category": "none",
            }
        return _make_verify_failure(
            raw_url,
            kind=kind,
            status="youtube_oembed_failed",
            error=f"YouTube oEmbed 返回非 200 状态码：{http_status}",
            error_category=_classify_http_status(http_status),
            fallback_hint=fallback_hint,
            http_status=http_status,
        )
    except urllib.error.HTTPError as exc:
        return _make_verify_failure(
            raw_url,
            kind=kind,
            status="youtube_oembed_failed",
            error=f"YouTube oEmbed 请求失败：HTTP {exc.code}",
            error_category=_classify_http_status(int(exc.code)),
            fallback_hint=fallback_hint,
            http_status=int(exc.code),
        )
    except Exception as exc:
        return _make_verify_failure(
            raw_url,
            kind=kind,
            status="youtube_oembed_failed",
            error=f"YouTube oEmbed 请求异常：{exc}",
            error_category=_classify_exception(exc),
            fallback_hint=fallback_hint,
        )


def _verify_bilibili_api(
    raw_url: str,
    bvid: str,
    kind: str | None,
    fallback_hint: str,
    timeout: float,
) -> tuple[dict[str, Any] | None, str]:
    api_url = "https://api.bilibili.com/x/web-interface/view?" + urllib.parse.urlencode(
        {"bvid": bvid}
    )
    try:
        http_status, body, resp_headers = _http_get(
            api_url,
            timeout=timeout,
            headers={"Referer": "https://www.bilibili.com/"},
            max_bytes=MAX_HTML_READ_BYTES,
        )
        if http_status != 200:
            return None, f"Bilibili API 返回 HTTP {http_status}"
        payload = json.loads(_decode_response_bytes(body, resp_headers))
        code = payload.get("code")
        if code == 0:
            data_obj = payload.get("data") or {}
            owner = (data_obj.get("owner") or {}).get("name") or ""
            return (
                {
                    "url": raw_url,
                    "kind": kind or "direct_video",
                    "verified": True,
                    "verified_title": str(data_obj.get("title") or "").strip(),
                    "author_name": str(owner).strip(),
                    "bvid": bvid,
                    "http_status": http_status,
                    "status": "bilibili_api_ok",
                    "error_category": "none",
                },
                "",
            )
        msg = str(payload.get("message") or "").strip()
        detail = f"Bilibili API 返回 code={code} ({msg})"
        if code in BILIBILI_RETRYABLE_CODES:
            return None, detail
        return (
            _make_verify_failure(
                raw_url,
                kind=kind,
                status="bilibili_api_not_found",
                error=detail,
                error_category="platform_unavailable",
                fallback_hint=fallback_hint,
                http_status=200,
            ),
            detail,
        )
    except urllib.error.HTTPError as exc:
        return None, f"Bilibili API HTTP {exc.code}"
    except Exception as exc:
        return None, f"Bilibili API 异常：{exc}"


def _verify_bilibili_page(
    raw_url: str,
    bvid: str,
    kind: str | None,
    fallback_hint: str,
    api_error_detail: str,
    timeout: float,
) -> dict[str, Any]:
    try:
        p_status, p_body, p_headers = _http_get(
            raw_url,
            timeout=timeout,
            headers={"Referer": "https://www.bilibili.com/"},
            max_bytes=MAX_HTML_READ_BYTES,
        )
        if 200 <= p_status < 400:
            html_text = _decode_response_bytes(p_body, p_headers)
            page_title = _extract_html_title(html_text)
            dead_in_title = any(marker in page_title for marker in BILIBILI_DEAD_MARKERS)
            dead_in_body = any(marker in html_text for marker in ("视频不见了", "啥都木有"))
            if page_title and not dead_in_title and not dead_in_body:
                return {
                    "url": raw_url,
                    "kind": kind or "direct_video",
                    "verified": True,
                    "verified_title": page_title,
                    "bvid": bvid,
                    "http_status": p_status,
                    "status": "bilibili_page_ok",
                    "error_category": "none",
                }
            return _make_verify_failure(
                raw_url,
                kind=kind,
                status="bilibili_page_dead",
                error=f"Bilibili 页面疑似失效（title={page_title!r}；前序接口：{api_error_detail}）",
                error_category="platform_unavailable",
                fallback_hint=fallback_hint,
                http_status=p_status,
            )
        return _make_verify_failure(
            raw_url,
            kind=kind,
            status="bilibili_page_failed",
            error=f"Bilibili 页面返回 HTTP {p_status}（前序接口：{api_error_detail}）",
            error_category=_classify_http_status(p_status),
            fallback_hint=fallback_hint,
            http_status=p_status,
        )
    except urllib.error.HTTPError as exc:
        return _make_verify_failure(
            raw_url,
            kind=kind,
            status="bilibili_page_failed",
            error=f"Bilibili 页面请求失败 HTTP {exc.code}（前序接口：{api_error_detail}）",
            error_category=_classify_http_status(int(exc.code)),
            fallback_hint=fallback_hint,
            http_status=int(exc.code),
        )
    except Exception as exc:
        return _make_verify_failure(
            raw_url,
            kind=kind,
            status="bilibili_page_failed",
            error=f"Bilibili 页面请求异常：{exc}（前序接口：{api_error_detail}）",
            error_category=_classify_exception(exc),
            fallback_hint=fallback_hint,
        )


def _verify_bilibili_video(
    raw_url: str,
    kind: str | None,
    title: str,
    fallback_hint: str,
    timeout: float,
) -> dict[str, Any]:
    del title
    bvid = _extract_bilibili_bvid(raw_url) or ""
    api_result, api_error_detail = _verify_bilibili_api(
        raw_url, bvid, kind, fallback_hint, timeout
    )
    if api_result is not None:
        return api_result
    return _verify_bilibili_page(
        raw_url, bvid, kind, fallback_hint, api_error_detail, timeout
    )


def _verify_generic_http(
    raw_url: str,
    kind: str | None,
    title: str,
    fallback_hint: str,
    timeout: float,
) -> dict[str, Any]:
    del title
    try:
        http_status, body, resp_headers = _http_get(
            raw_url, timeout=timeout, max_bytes=MAX_HTML_READ_BYTES
        )
        if 200 <= http_status < 400:
            html_text = _decode_response_bytes(body, resp_headers)
            return {
                "url": raw_url,
                "kind": kind or "direct_video",
                "verified": True,
                "verified_title": _extract_html_title(html_text),
                "http_status": http_status,
                "status": "http_ok",
                "error_category": "none",
            }
        return _make_verify_failure(
            raw_url,
            kind=kind,
            status="http_error",
            error=f"目标页面返回 HTTP {http_status}",
            error_category=_classify_http_status(http_status),
            fallback_hint=fallback_hint,
            http_status=http_status,
        )
    except urllib.error.HTTPError as exc:
        return _make_verify_failure(
            raw_url,
            kind=kind,
            status="http_error",
            error=f"HTTP 请求失败：{exc.code}",
            error_category=_classify_http_status(int(exc.code)),
            fallback_hint=fallback_hint,
            http_status=int(exc.code),
        )
    except Exception as exc:
        return _make_verify_failure(
            raw_url,
            kind=kind,
            status="network_error",
            error=f"网络请求异常：{exc}",
            error_category=_classify_exception(exc),
            fallback_hint=fallback_hint,
        )


VerifierMatcher = Callable[[str, str | None], bool]
VerifierHandler = Callable[[str, str | None, str, str, float], dict[str, Any]]

VIDEO_VERIFIERS: dict[str, tuple[VerifierMatcher, VerifierHandler]] = {
    "search_link": (
        lambda url, kind: kind == "search_link" or _is_search_url(url),
        _verify_search_link,
    ),
    "youtube": (
        lambda url, _kind: _is_youtube_direct_url(url),
        _verify_youtube_oembed,
    ),
    "bilibili": (
        lambda url, _kind: _extract_bilibili_bvid(url) is not None,
        _verify_bilibili_video,
    ),
    "generic_http": (
        lambda _url, _kind: True,
        _verify_generic_http,
    ),
}


def verify_single_video(
    url: str,
    *,
    kind: str | None = None,
    title: str = "",
    context_topic: str = "",
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """Verify a single video or search URL and return a structured verification record."""
    raw_url = (url or "").strip()
    fallback_hint = _derive_fallback_hint(raw_url, title=title, context_topic=context_topic)

    if not _is_valid_http_url(raw_url):
        return _make_verify_failure(
            raw_url,
            kind=kind,
            status="invalid_url",
            error="URL 格式不合法，必须为有效的 http(s) 地址。",
            error_category="invalid_url",
            fallback_hint=fallback_hint,
        )

    for matcher, handler in VIDEO_VERIFIERS.values():
        if matcher(raw_url, kind):
            return handler(raw_url, kind, title, fallback_hint, timeout)

    return _verify_generic_http(raw_url, kind, title, fallback_hint, timeout)


def verify_videos_batch(
    targets: list[dict[str, Any]],
    *,
    timeout: float = DEFAULT_TIMEOUT,
    workers: int | None = None,
) -> list[dict[str, Any]]:
    """Verify multiple video targets concurrently with URL deduplication and stable ordering."""
    if workers is not None and workers < 1:
        raise ValueError("workers 必须为大于等于 1 的整数。")
    if not targets:
        return []

    unique_tasks: list[tuple[tuple[str, bool], dict[str, Any]]] = []
    seen_keys: set[tuple[str, bool]] = set()
    for target in targets:
        if not target.get("is_valid_entry", True):
            continue
        raw_url = str(target.get("url") or "").strip()
        dedup_key = (raw_url, target.get("kind") == "search_link")
        if dedup_key not in seen_keys:
            seen_keys.add(dedup_key)
            unique_tasks.append((dedup_key, target))

    effective_workers = (
        min(DEFAULT_MAX_WORKERS, max(1, len(targets))) if workers is None else workers
    )
    cache: dict[tuple[str, bool], dict[str, Any]] = {}

    def _run_one(target: dict[str, Any]) -> dict[str, Any]:
        return verify_single_video(
            str(target.get("url") or ""),
            kind=target.get("kind") if isinstance(target.get("kind"), str) else None,
            title=str(target.get("title") or ""),
            context_topic=str(target.get("context_topic") or ""),
            timeout=timeout,
        )

    if effective_workers == 1 or len(unique_tasks) <= 1:
        for key, target in unique_tasks:
            cache[key] = _run_one(target)
    else:
        pool_size = min(effective_workers, len(unique_tasks))
        with concurrent.futures.ThreadPoolExecutor(max_workers=pool_size) as executor:
            future_map = {
                key: executor.submit(_run_one, target) for key, target in unique_tasks
            }
            for key, future in future_map.items():
                cache[key] = future.result()

    results: list[dict[str, Any]] = []
    for target in targets:
        if not target.get("is_valid_entry", True):
            results.append(
                {
                    "index": target.get("index"),
                    "url": "",
                    "verified": False,
                    "verified_title": "",
                    "status": "invalid_entry",
                    "error_category": "invalid_url",
                    "error": "video_resources 条目必须为对象。",
                    "fallback_search_links": _build_fallback_search_links(
                        str(target.get("context_topic") or "")
                    ),
                }
            )
            continue
        raw_url = str(target.get("url") or "").strip()
        dedup_key = (raw_url, target.get("kind") == "search_link")
        res = copy.deepcopy(cache[dedup_key])
        if target.get("index") is not None:
            res["index"] = target["index"]
            res["title"] = str(target.get("title") or "")
        results.append(res)
    return results


# ---------------------------------------------------------------------------
# Markdown rendering
# ---------------------------------------------------------------------------


def _escape_md_cell(text: str) -> str:
    cleaned = text.strip().replace("|", r"\|")
    cleaned = re.sub(r"\r\n|\r|\n", "<br>", cleaned)
    return cleaned


def _format_demo_block(demo: str) -> str:
    text = demo.strip()
    fence = "````" if "```" in text else "```"
    return f"{fence}text\n{text}\n{fence}"


def _video_status_badge(item: dict[str, Any]) -> str:
    kind = item.get("kind")
    verified = item.get("verified") is True
    if kind == "search_link":
        return "[平台精准检索]"
    if kind == "direct_video" and verified:
        return "[已核验直链]"
    return "[待核验]"


def _clean_stage_name(raw_stage: str) -> str:
    stripped = raw_stage.strip()
    return STAGE_PREFIX_RE.sub("", stripped) or stripped


def _sanitize_mermaid_label(text: str) -> str:
    cleaned = re.sub(r"\r\n|\r|\n", " ", text)
    cleaned = cleaned.replace('"', "'")
    cleaned = cleaned.replace("[", "(").replace("]", ")")
    cleaned = cleaned.replace("`", "").replace("<", "").replace(">", "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or "未命名阶段"


def _render_workflow_diagram(stages: list[dict[str, Any]]) -> list[str]:
    if not stages:
        return []
    direction = "flowchart LR" if len(stages) <= 4 else "flowchart TD"
    nodes: list[tuple[str, str]] = []
    for idx, stage in enumerate(stages, start=1):
        clean_stage = _clean_stage_name(stage["stage"])
        label = _sanitize_mermaid_label(f"阶段 {idx}：{clean_stage}")
        nodes.append((f"S{idx}", f'S{idx}["{label}"]'))

    lines = ["```mermaid", direction]
    if len(nodes) == 1:
        lines.append(f"    {nodes[0][1]}")
    else:
        lines.append(f"    {nodes[0][1]} --> {nodes[1][1]}")
        for idx in range(1, len(nodes) - 1):
            lines.append(f"    {nodes[idx][0]} --> {nodes[idx + 1][1]}")
    lines.extend(["```", ""])
    return lines


def _render_what_section(title: str, slug: str, what: dict[str, Any]) -> list[str]:
    return [
        f"# {title}",
        "",
        f"> 领域：`{what['domain'].strip()}` | 类型：`{what['project_type'].strip()}` | 标识：`{slug}`",
        "",
        "## 一、是什么（领域坐标与真实胜负手）",
        "",
        f"- **所属领域**：{what['domain'].strip()}",
        f"- **项目类型**：{what['project_type'].strip()}",
        f"- **前50% vs 前15%核心胜负手**：{what['top15_edge'].strip()}",
        f"- **防骗红线与真实达标标准**：{what['anti_cheat_redline'].strip()}",
        "",
    ]


def _render_how_section(how: dict[str, Any], *, include_diagram: bool) -> list[str]:
    lines = ["## 二、做什么（小白进阶版可复用工作流）", ""]
    stages = how["workflow_stages"]
    if include_diagram:
        lines.extend(_render_workflow_diagram(stages))

    for idx, stage in enumerate(stages, start=1):
        clean_stage = _clean_stage_name(stage["stage"])
        lines.extend(
            [
                f"### 阶段 {idx}：{clean_stage}",
                "",
                f"- **本阶段目标**：{stage['goal'].strip()}",
                f"- **关键产出物**：{stage['artifact'].strip()}",
                f"- **过关信号**：{stage['pass_signal'].strip()}",
                "- **步骤微演示**：",
                "",
                _format_demo_block(stage["demo"]),
                "",
            ]
        )

    lines.extend(
        [
            "### 前沿捷径对比",
            "",
            "| 前沿方案 | 传统笨办法 | 现代前沿高杠杆做法 | 收益 / 质量上限 |",
            "| --- | --- | --- | --- |",
        ]
    )
    for shortcut in how["modern_shortcuts"]:
        cells = [
            _escape_md_cell(shortcut["name"]),
            _escape_md_cell(shortcut["traditional"]),
            _escape_md_cell(shortcut["modern"]),
            _escape_md_cell(shortcut["gain"]),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def _render_why_section(why: dict[str, Any]) -> list[str]:
    lines = [
        "",
        "## 三、为什么（工具取舍、二八学习与内行验收）",
        "",
        "### 核心工具与方案取舍",
        "",
        "| 工具 / 框架 | 为什么选它 | 不这么做的风险 |",
        "| --- | --- | --- |",
    ]
    for choice in why["tool_choices"]:
        cells = [
            _escape_md_cell(choice["tool"]),
            _escape_md_cell(choice["reason"]),
            _escape_md_cell(choice["risk_if_skipped"]),
        ]
        lines.append("| " + " | ".join(cells) + " |")

    lines.extend(["", "### 二八学习清单", "", "**放心交给 Agent 的底层细节（80%）**", ""])
    lines.extend(f"- {item.strip()}" for item in why["delegate_to_agent"])

    lines.extend(["", "**必须由你亲自掌握的核心认知（20%）**", ""])
    lines.extend(f"- {item.strip()}" for item in why["must_learn_20pct"])

    lines.extend(["", "### 内行验收拷问", ""])
    lines.extend(
        f"{idx}. {check.strip()}" for idx, check in enumerate(why["expert_checks"], start=1)
    )

    lines.extend(["", "### 下次复用专家指令", ""])
    for prompt_line in why["reusable_prompt"].strip().splitlines():
        lines.append(f"> {prompt_line}" if prompt_line.strip() else ">")
    return lines


def _render_glossary_section(glossary: list[dict[str, Any]]) -> list[str]:
    lines = [
        "",
        "## 四、关键名词解释",
        "",
        "| 专业名词 | 一句话大白话 | 在本项目中的作用 |",
        "| --- | --- | --- |",
    ]
    for term in glossary:
        cells = [
            _escape_md_cell(term["term"]),
            _escape_md_cell(term["plain_meaning"]),
            _escape_md_cell(term["role_in_project"]),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def _render_videos_section(videos: list[dict[str, Any]]) -> list[str]:
    lines = ["", "## 五、推荐视频学习地址", ""]
    for idx, video in enumerate(videos, start=1):
        badge = _video_status_badge(video)
        platform = video["platform"].strip()
        v_title = video["title"].strip()
        v_url = video["url"].strip()
        why_watch = video["why_watch"].strip()
        verified_title = (video.get("verified_title") or "").strip()

        lines.append(f"{idx}. {badge} **[{platform}]** [{v_title}]({v_url})")
        if verified_title and verified_title != v_title:
            lines.append(f"   - **核验标题**：{verified_title}")
        lines.append(f"   - **观看重点**：{why_watch}")

        timestamps = video.get("timestamps")
        if isinstance(timestamps, list) and timestamps:
            lines.append("   - **关键时间戳**：")
            for ts in timestamps:
                if isinstance(ts, dict):
                    ts_time = str(ts.get("time") or "").strip()
                    ts_topic = str(ts.get("topic") or "").strip()
                    if ts_time and ts_topic:
                        lines.append(f"     - `{ts_time}` {ts_topic}")
    lines.append("")
    return lines


def render_markdown(data: dict[str, Any], *, include_diagram: bool = False) -> str:
    """Deterministically render validated JSON data into a Chinese Markdown card."""
    lines: list[str] = []
    lines.extend(_render_what_section(data["title"].strip(), data["slug"].strip(), data["what"]))
    lines.extend(_render_how_section(data["how"], include_diagram=include_diagram))
    lines.extend(_render_why_section(data["why"]))
    lines.extend(_render_glossary_section(data["glossary"]))
    lines.extend(_render_videos_section(data["video_resources"]))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# File I/O & archive helpers
# ---------------------------------------------------------------------------


def _load_json_file(path: Path) -> Any:
    text = path.read_text(encoding="utf-8-sig")
    return json.loads(text)


def _write_json_file(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _write_text_file(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _safe_slug(slug: str) -> str:
    cleaned = INVALID_FILENAME_CHARS_RE.sub("-", slug.strip())
    cleaned = re.sub(r"\s+", "-", cleaned)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-.")
    return cleaned or "untitled"


def archive_payload(
    data: dict[str, Any],
    archive_dir: Path,
    *,
    strict: bool = False,
    archive_date: str | None = None,
) -> dict[str, Any]:
    """Validate, render, and archive JSON + Markdown + update index.json."""
    errors, warnings = validate_data(data, strict=strict)
    if errors:
        raise ValueError("校验未通过，拒绝归档：\n" + "\n".join(f"- {e}" for e in errors))

    date_str = archive_date or dt.date.today().isoformat()
    slug = _safe_slug(data["slug"])
    base_name = f"{date_str}_{slug}"

    archive_dir.mkdir(parents=True, exist_ok=True)
    json_dest = (archive_dir / f"{base_name}.json").resolve()
    md_dest = (archive_dir / f"{base_name}.md").resolve()
    index_path = (archive_dir / "index.json").resolve()

    markdown_text = render_markdown(data)
    _write_json_file(json_dest, data)
    _write_text_file(md_dest, markdown_text)

    index_entries: list[dict[str, Any]] = []
    if index_path.exists():
        loaded = _load_json_file(index_path)
        if isinstance(loaded, list):
            index_entries = [item for item in loaded if isinstance(item, dict)]

    new_entry = {
        "date": date_str,
        "slug": data["slug"].strip(),
        "title": data["title"].strip(),
        "domain": data["what"]["domain"].strip(),
        "markdown_path": str(md_dest),
        "json_path": str(json_dest),
    }

    index_entries = [
        item
        for item in index_entries
        if not (item.get("date") == new_entry["date"] and item.get("slug") == new_entry["slug"])
    ]
    index_entries.append(new_entry)
    index_entries.sort(
        key=lambda item: (str(item.get("date", "")), str(item.get("slug", ""))),
        reverse=True,
    )
    _write_json_file(index_path, index_entries)

    return {
        "entry": new_entry,
        "index_path": str(index_path),
        "warnings": warnings,
    }


def list_archive(archive_dir: Path) -> list[dict[str, Any]]:
    index_path = archive_dir / "index.json"
    if not index_path.exists():
        return []
    loaded = _load_json_file(index_path)
    if not isinstance(loaded, list):
        return []
    return [item for item in loaded if isinstance(item, dict)]


# ---------------------------------------------------------------------------
# CLI subcommand handlers
# ---------------------------------------------------------------------------


def cmd_template(args: argparse.Namespace) -> int:
    tpl = build_template()
    rendered = json.dumps(tpl, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        out_path = Path(args.output)
        _write_text_file(out_path, rendered)
        print(f"模板已写入：{out_path}")
    else:
        sys.stdout.write(rendered)
    return 0


def _emit_validate_load_error(
    json_path: Path, err_msg: str, *, strict: bool, as_json: bool
) -> int:
    if as_json:
        print(
            json.dumps(
                {
                    "valid": False,
                    "strict": strict,
                    "path": str(json_path),
                    "errors": [err_msg],
                    "warnings": [],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(f"[FAIL] {err_msg}", file=sys.stderr)
    return 1


def cmd_validate(args: argparse.Namespace) -> int:
    json_path = Path(args.json_path)
    try:
        data = _load_json_file(json_path)
    except FileNotFoundError:
        return _emit_validate_load_error(
            json_path, f"文件不存在：{json_path}", strict=bool(args.strict), as_json=bool(args.json)
        )
    except json.JSONDecodeError as exc:
        return _emit_validate_load_error(
            json_path, f"JSON 解析失败：{exc}", strict=bool(args.strict), as_json=bool(args.json)
        )

    errors, warnings = validate_data(data, strict=bool(args.strict))
    valid = len(errors) == 0

    if args.json:
        print(
            json.dumps(
                {
                    "valid": valid,
                    "strict": bool(args.strict),
                    "path": str(json_path),
                    "errors": errors,
                    "warnings": warnings,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        status = "PASS" if valid else "FAIL"
        mode = "strict" if args.strict else "standard"
        print(
            f"[{status}] {json_path} (mode={mode}, errors={len(errors)}, warnings={len(warnings)})"
        )
        if errors:
            print("Errors:")
            for err in errors:
                print(f"  - {err}")
        if warnings:
            print("Warnings:")
            for warn in warnings:
                print(f"  - {warn}")

    return 0 if valid else 1


def _collect_verify_targets(
    args: argparse.Namespace,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, Path | None]:
    targets: list[dict[str, Any]] = []
    loaded_data: dict[str, Any] | None = None
    json_path: Path | None = None

    if args.json_path:
        json_path = Path(args.json_path)
        data = _load_json_file(json_path)
        if not isinstance(data, dict) or not isinstance(data.get("video_resources"), list):
            raise ValueError("JSON 缺少合法的 video_resources 数组。")
        loaded_data = data
        context_topic = data["title"] if isinstance(data.get("title"), str) else ""
        for idx, item in enumerate(data["video_resources"]):
            if not isinstance(item, dict):
                targets.append(
                    {
                        "index": idx,
                        "is_valid_entry": False,
                        "context_topic": context_topic,
                    }
                )
                continue
            targets.append(
                {
                    "index": idx,
                    "is_valid_entry": True,
                    "url": str(item.get("url") or ""),
                    "kind": item.get("kind") if isinstance(item.get("kind"), str) else None,
                    "title": str(item.get("title") or ""),
                    "context_topic": context_topic,
                }
            )

    if args.urls:
        for url in args.urls:
            targets.append({"is_valid_entry": True, "url": str(url)})

    return targets, loaded_data, json_path


def _print_verify_report(report: dict[str, Any], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    suffix = "（已写回 JSON）" if report["wrote_back"] else ""
    print(
        f"核验完成：共 {report['total']} 条，通过 {report['verified_count']} 条，"
        f"失败 {report['failed_count']} 条{suffix}"
    )
    for idx, res in enumerate(report["results"], start=1):
        mark = "OK" if res.get("verified") else "FAIL"
        title_info = f" | 标题: {res['verified_title']}" if res.get("verified_title") else ""
        print(f"  {idx}. [{mark}] ({res.get('status')}) {res.get('url')}{title_info}")
        if not res.get("verified"):
            if res.get("error"):
                category = res.get("error_category", "unknown")
                print(f"     原因 [{category}]: {res['error']}")
            for fb in res.get("fallback_search_links", []):
                print(f"     降级检索 [{fb['platform']}]: {fb['url']}")


def cmd_verify_videos(args: argparse.Namespace) -> int:
    if not args.json_path and not args.urls:
        print("错误：必须提供 <json_path> 或至少一个 --url 参数。", file=sys.stderr)
        return 2
    if args.write_back and not args.json_path:
        print("错误：--write-back 仅在提供 <json_path> 时可用。", file=sys.stderr)
        return 2
    if args.workers is not None and args.workers < 1:
        print("错误：--workers 必须为大于等于 1 的整数。", file=sys.stderr)
        return 2

    try:
        targets, loaded_data, json_path = _collect_verify_targets(args)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"读取 JSON 失败：{exc}", file=sys.stderr)
        return 1

    results = verify_videos_batch(
        targets, timeout=float(args.timeout), workers=args.workers
    )

    wrote_back = False
    if args.write_back and loaded_data is not None and json_path is not None:
        videos = loaded_data["video_resources"]
        for res in results:
            idx = res.get("index")
            if isinstance(idx, int) and 0 <= idx < len(videos) and isinstance(videos[idx], dict):
                videos[idx]["verified"] = bool(res["verified"])
                videos[idx]["verified_title"] = str(res.get("verified_title") or "")
        _write_json_file(json_path, loaded_data)
        wrote_back = True

    verified_count = sum(1 for r in results if r.get("verified") is True)
    failed_count = len(results) - verified_count
    report = {
        "total": len(results),
        "verified_count": verified_count,
        "failed_count": failed_count,
        "all_verified": failed_count == 0,
        "wrote_back": wrote_back,
        "results": results,
    }
    _print_verify_report(report, as_json=bool(args.json))
    return 0


def cmd_build_search_links(args: argparse.Namespace) -> int:
    keywords = _parse_keywords(args.keywords)
    try:
        items = build_search_links(args.topic, keywords)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
    else:
        for idx, item in enumerate(items, start=1):
            print(f"{idx}. [{item['platform']}] {item['title']}")
            print(f"   URL: {item['url']}")
            print(f"   说明: {item['why_watch']}")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    json_path = Path(args.json_path)
    try:
        data = _load_json_file(json_path)
    except Exception as exc:
        print(f"读取 JSON 失败：{exc}", file=sys.stderr)
        return 1

    errors, warnings = validate_data(data, strict=bool(args.strict))
    if errors:
        print("校验未通过，拒绝渲染：", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    for warn in warnings:
        print(f"[WARNING] {warn}", file=sys.stderr)

    markdown = render_markdown(data, include_diagram=bool(args.include_diagram))
    if args.output:
        out_path = Path(args.output)
        _write_text_file(out_path, markdown)
        print(f"Markdown 已渲染至：{out_path}")
    else:
        sys.stdout.write(markdown)
    return 0


def cmd_archive(args: argparse.Namespace) -> int:
    json_path = Path(args.json_path)
    try:
        data = _load_json_file(json_path)
    except Exception as exc:
        print(f"读取 JSON 失败：{exc}", file=sys.stderr)
        return 1

    archive_dir = Path(args.dir) if args.dir else DEFAULT_ARCHIVE_DIR
    try:
        result = archive_payload(data, archive_dir, strict=bool(args.strict))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        entry = result["entry"]
        print(f"归档成功：{entry['title']} ({entry['date']} / {entry['slug']})")
        print(f"  JSON:     {entry['json_path']}")
        print(f"  Markdown: {entry['markdown_path']}")
        print(f"  Index:    {result['index_path']}")
        for warn in result["warnings"]:
            print(f"  [WARNING] {warn}", file=sys.stderr)
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    archive_dir = Path(args.dir) if args.dir else DEFAULT_ARCHIVE_DIR
    try:
        entries = list_archive(archive_dir)
    except Exception as exc:
        print(f"读取归档索引失败：{exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(entries, ensure_ascii=False, indent=2))
    else:
        if not entries:
            print(f"归档目录暂无记录：{archive_dir}")
            return 0
        print(f"已归档领域工作流（共 {len(entries)} 条，目录：{archive_dir}）：")
        for idx, entry in enumerate(entries, start=1):
            print(
                f"  {idx}. [{entry.get('date', '')}] {entry.get('title', '')} "
                f"(slug={entry.get('slug', '')}, domain={entry.get('domain', '')})"
            )
            print(f"     MD:   {entry.get('markdown_path', '')}")
            print(f"     JSON: {entry.get('json_path', '')}")
    return 0


def _register_verify_parser(subparsers: Any) -> None:
    p_ver = subparsers.add_parser("verify-videos", help="核验 JSON 中的视频资源或单独 URL。")
    p_ver.add_argument("json_path", nargs="?", help="包含 video_resources 的 JSON 文件路径。")
    p_ver.add_argument("--url", dest="urls", action="append", help="单独核验指定 URL（可重复传入多个）。")
    p_ver.add_argument(
        "--write-back", action="store_true", help="将 verified 与 verified_title 写回原 JSON 文件。"
    )
    p_ver.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"单次 HTTP 请求超时时间（秒），默认 {int(DEFAULT_TIMEOUT)}。",
    )
    p_ver.add_argument(
        "--workers",
        type=int,
        default=None,
        help=f"并发核验线程数（默认 min({DEFAULT_MAX_WORKERS}, max(1, 任务数))，传 1 时串行）。",
    )
    p_ver.add_argument("--json", action="store_true", help="以 JSON 格式输出核验报告。")
    p_ver.set_defaults(func=cmd_verify_videos)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="answer_tool.py",
        description="answer 技能确定性工具：模板生成、Schema 校验、视频链接核验、检索链接生成、Markdown 渲染与归档管理。",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_tpl = subparsers.add_parser("template", help="输出标准 JSON 模板骨架。")
    p_tpl.add_argument("--output", "-o", help="输出文件路径（省略则打印到 stdout）。")
    p_tpl.set_defaults(func=cmd_template)

    p_val = subparsers.add_parser("validate", help="校验 JSON 是否符合统一数据契约。")
    p_val.add_argument("json_path", help="待校验的 JSON 文件路径。")
    p_val.add_argument(
        "--strict", action="store_true", help="严格模式：阻断未核验的 direct_video（verified != true）。"
    )
    p_val.add_argument("--json", action="store_true", help="以 JSON 格式输出结果。")
    p_val.set_defaults(func=cmd_validate)

    _register_verify_parser(subparsers)

    p_search = subparsers.add_parser(
        "build-search-links", help="生成 Bilibili、YouTube、GitHub/官方文档精准检索条目。"
    )
    p_search.add_argument("--topic", required=True, help="检索主题。")
    p_search.add_argument("--keywords", default="", help="补充关键词，逗号分隔。")
    p_search.add_argument("--json", action="store_true", help="以 JSON 数组输出可直接粘贴的条目。")
    p_search.set_defaults(func=cmd_build_search_links)

    p_render = subparsers.add_parser("render", help="校验并渲染 JSON 为简体中文 Markdown 蒸馏卡片。")
    p_render.add_argument("json_path", help="输入 JSON 文件路径。")
    p_render.add_argument("--output", "-o", help="输出 Markdown 文件路径（省略则输出到 stdout）。")
    p_render.add_argument(
        "--strict", action="store_true", help="严格模式校验后再渲染（阻断未核验直链）。"
    )
    p_render.add_argument(
        "--include-diagram",
        action="store_true",
        help="在「二、做什么」标题下方插入工作流 Mermaid 流程图。",
    )
    p_render.set_defaults(func=cmd_render)

    p_arch = subparsers.add_parser("archive", help="归档 JSON 与渲染后的 Markdown 并更新 index.json。")
    p_arch.add_argument("json_path", help="输入 JSON 文件路径。")
    p_arch.add_argument("--dir", help=f"归档目录，默认 {DEFAULT_ARCHIVE_DIR}。")
    p_arch.add_argument("--strict", action="store_true", help="严格模式校验后再归档。")
    p_arch.add_argument("--json", action="store_true", help="以 JSON 格式输出归档结果。")
    p_arch.set_defaults(func=cmd_archive)

    p_list = subparsers.add_parser("list", help="列出已归档的所有领域工作流。")
    p_list.add_argument("--dir", help=f"归档目录，默认 {DEFAULT_ARCHIVE_DIR}。")
    p_list.add_argument("--json", action="store_true", help="以 JSON 格式输出列表。")
    p_list.set_defaults(func=cmd_list)

    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
