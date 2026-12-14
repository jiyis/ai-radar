#!/usr/bin/env python3
"""
AI Radar Daily Pipeline
每日自动抓取高信噪比的前沿 AI 工具、社区讨论、深度博客与论文风向，
并调用兼容 OpenAI 格式的大模型 API（默认适配腾讯云 TokenPlan）：
1. 自动过滤低价值噪音，按重要程度（1-5分）排序
2. 翻译为自然易懂的中文，结构化提炼「这是啥」+「解决啥问题 / 为什么值得看」
3. 生成静态 JSON 供 Android App 消费

覆盖信息源：
1. GitHub Trending（每日 + 每周双榜，聚焦 AI / Agent / 开源神器）
2. Hacker News（Show HN 硬核开源首发 + AI 高赞讨论，附直达评论区链接）
3. 深度博客：Simon Willison's Weblog、Latent Space、Ahead of AI (Sebastian Raschka)
4. 前沿模型与论文：Hugging Face Daily Papers（高赞热门）
5. 一线实测社区：Reddit r/LocalLLaMA、r/AI_Agents、r/ClaudeAI
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import feedparser
import requests
from bs4 import BeautifulSoup

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
ARCHIVE_DIR = DATA_DIR / "archive"

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
HEADERS = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}

AI_KEYWORDS = [
    "ai", "llm", "agent", "mcp", "claude", "codex", "gemini", "openai",
    "anthropic", "deepseek", "qwen", "llama", "rag", "embedding", "vector",
    "transformer", "copilot", "cursor", "worktree", "prompt", "skill",
    "inference", "vllm", "ollama", "diffusion", "multimodal", "reasoning",
    "model", "neural", "gpt", "o1", "o3", "workflow", "automation", "benchmark",
    "fine-tune", "finetune", "rlhf", "lora", "gguf", "mlx", "coding", "ide",
]


def is_ai_related(text: str) -> bool:
    lower = text.lower()
    for kw in AI_KEYWORDS:
        if len(kw) <= 3:
            if re.search(rf"\b{re.escape(kw)}\b", lower):
                return True
        elif kw in lower:
            return True
    return False


def make_id(source: str, url: str) -> str:
    return hashlib.sha1(f"{source}:{url}".encode("utf-8")).hexdigest()[:12]


def clean_html(raw: str, max_len: int = 420) -> str:
    if not raw:
        return ""
    text = BeautifulSoup(raw, "html.parser").get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_len]


def fetch_github_trending(since: str = "daily", limit: int = 6) -> list[dict[str, Any]]:
    """抓取 GitHub Trending（支持 daily / weekly）并优先筛选 AI/Agent 相关开源工具"""
    items: list[dict[str, Any]] = []
    label_tag = "今日上榜" if since == "daily" else "本周热榜"
    try:
        resp = requests.get(
            f"https://github.com/trending?since={since}",
            headers=HEADERS,
            timeout=20,
        )
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        articles = soup.select("article.Box-row")

        ai_candidates: list[dict[str, Any]] = []
        fallback_candidates: list[dict[str, Any]] = []

        for art in articles:
            h2 = art.select_one("h2 a")
            if not h2:
                continue
            repo_path = h2.get("href", "").strip().lstrip("/")
            if not repo_path:
                continue
            url = f"https://github.com/{repo_path}"
            desc_el = art.select_one("p")
            desc = desc_el.get_text(" ", strip=True) if desc_el else ""
            lang_el = art.select_one('[itemprop="programmingLanguage"]')
            lang = lang_el.get_text(strip=True) if lang_el else ""

            stars_period = ""
            for span in art.select("span"):
                txt = span.get_text(" ", strip=True)
                if "stars today" in txt.lower() or "stars this week" in txt.lower():
                    stars_period = txt
                    break

            total_stars = ""
            star_link = art.select_one(f'a[href="/{repo_path}/stargazers"]')
            if star_link:
                total_stars = star_link.get_text(" ", strip=True)

            score_parts = [p for p in [f"★ {total_stars}" if total_stars else "", stars_period or label_tag, lang] if p]
            item = {
                "id": make_id("github", url),
                "source": "github",
                "sourceName": "GitHub Trending",
                "originalTitle": repo_path,
                "originalSummary": desc or f"GitHub 热门开源仓库 ({lang or '多语言'})",
                "url": url,
                "metrics": " · ".join(score_parts),
            }
            if is_ai_related(f"{repo_path} {desc}"):
                ai_candidates.append(item)
            else:
                fallback_candidates.append(item)

        items = (ai_candidates + fallback_candidates)[:limit]
    except Exception as e:
        print(f"[WARN] GitHub Trending ({since}) fetch failed: {e}", file=sys.stderr)
    return items


def fetch_hacker_news(limit: int = 8) -> list[dict[str, Any]]:
    """通过 HN Algolia API 抓取过去 48 小时高赞 Show HN 与 AI 讨论"""
    items: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    since_ts = int((dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=48)).timestamp())

    queries = [
        f"https://hn.algolia.com/api/v1/search?tags=show_hn&numericFilters=created_at_i>{since_ts},points>25&hitsPerPage=15",
        f"https://hn.algolia.com/api/v1/search?tags=story&numericFilters=created_at_i>{since_ts},points>80&hitsPerPage=25",
    ]

    for api_url in queries:
        try:
            resp = requests.get(api_url, headers=HEADERS, timeout=15)
            resp.raise_for_status()
            hits = resp.json().get("hits", [])
            for hit in hits:
                title = (hit.get("title") or "").strip()
                obj_id = hit.get("objectID", "")
                hn_url = f"https://news.ycombinator.com/item?id={obj_id}"
                target_url = (hit.get("url") or hn_url).strip()
                if not title or target_url in seen_urls:
                    continue
                if not is_ai_related(title):
                    continue
                seen_urls.add(target_url)
                points = hit.get("points") or 0
                comments = hit.get("num_comments") or 0
                items.append(
                    {
                        "id": make_id("hn", target_url),
                        "source": "hackernews",
                        "sourceName": "Hacker News",
                        "originalTitle": title,
                        "originalSummary": f"Hacker News 热门讨论（{points} 赞 / {comments} 条评论）。",
                        "url": target_url,
                        "discussionUrl": hn_url,
                        "metrics": f"▲ {points} · 💬 {comments}",
                    }
                )
                if len(items) >= limit:
                    return items
        except Exception as e:
            print(f"[WARN] Hacker News fetch failed ({api_url}): {e}", file=sys.stderr)
    return items[:limit]


def fetch_hf_daily_papers(limit: int = 4) -> list[dict[str, Any]]:
    """抓取 Hugging Face Daily Papers 高赞前沿论文/新模型"""
    items: list[dict[str, Any]] = []
    try:
        resp = requests.get(
            "https://huggingface.co/api/daily_papers",
            headers=HEADERS,
            timeout=20,
        )
        resp.raise_for_status()
        papers = resp.json()
        if not isinstance(papers, list):
            return items
        papers_sorted = sorted(
            papers,
            key=lambda x: (x.get("paper") or {}).get("upvotes", 0),
            reverse=True,
        )
        for entry in papers_sorted[:limit]:
            paper = entry.get("paper") or {}
            paper_id = paper.get("id", "")
            title = (paper.get("title") or entry.get("title") or "").strip()
            summary = (paper.get("summary") or "").strip().replace("\n", " ")[:420]
            upvotes = paper.get("upvotes") or 0
            if not title or not paper_id:
                continue
            url = f"https://huggingface.co/papers/{paper_id}"
            items.append(
                {
                    "id": make_id("paper", url),
                    "source": "paper",
                    "sourceName": "HF Daily Papers",
                    "originalTitle": title,
                    "originalSummary": summary or title,
                    "url": url,
                    "metrics": f"🔥 {upvotes} upvotes",
                }
            )
    except Exception as e:
        print(f"[WARN] Hugging Face Daily Papers fetch failed: {e}", file=sys.stderr)
    return items


def fetch_rss_source(
    feed_url: str,
    source_key: str,
    source_name: str,
    limit: int = 3,
    require_ai_filter: bool = False,
) -> list[dict[str, Any]]:
    """通用 RSS 抓取器（适用于 Simon Willison / Latent Space / Ahead of AI / Reddit）"""
    items: list[dict[str, Any]] = []
    try:
        resp = requests.get(feed_url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.text)
        for entry in parsed.entries:
            title = (entry.get("title") or "").strip()
            link = (entry.get("link") or "").strip()
            if not title or not link:
                continue
            summary_raw = entry.get("summary") or entry.get("description") or ""
            summary = clean_html(summary_raw, max_len=380)
            if require_ai_filter and not is_ai_related(f"{title} {summary}"):
                continue
            published = entry.get("published") or entry.get("updated") or ""
            items.append(
                {
                    "id": make_id(source_key, link),
                    "source": source_key,
                    "sourceName": source_name,
                    "originalTitle": title,
                    "originalSummary": summary or title,
                    "url": link,
                    "metrics": published[:16] if published else "最新更新",
                }
            )
            if len(items) >= limit:
                break
    except Exception as e:
        print(f"[WARN] RSS fetch failed ({source_name}): {e}", file=sys.stderr)
    return items


def call_llm_translate_and_summarize(items: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """
    调用兼容 OpenAI 格式的大模型 API（默认适配腾讯云 TokenPlan），批量完成：
    1. 今日 3 条核心前沿趋势总览（dailyBrief）
    2. 过滤低价值水帖，按重要程度 importance (1-5) 打分排序
    3. 输出自然易懂的大白话中文：标题 + 「这是啥」(summaryZh) + 「解决啥问题 / 为什么值得看」(useCaseZh) + 标签
    """
    api_key = (os.getenv("LLM_API_KEY") or "").strip()
    base_url = (os.getenv("LLM_BASE_URL") or "https://tokenhub.tencentmaas.com/plan/v3").strip().rstrip("/")
    model = (os.getenv("LLM_MODEL") or "deepseek/deepseek-v4-pro").strip()

    if not api_key or not items:
        fallback_brief = (
            f"今日共收录 {len(items)} 条来自 GitHub、Hacker News、技术博客、前沿论文与社区的 AI 动态。"
            "（配置 LLM_API_KEY 后将自动翻译为大白话中文并提炼核心场景。）"
        )
        for item in items:
            item["titleZh"] = item["originalTitle"]
            item["summaryZh"] = item["originalSummary"]
            item["useCaseZh"] = ""
            item["importance"] = 3
            item["tags"] = [item["sourceName"]]
        return fallback_brief, items

    compact_input = [
        {
            "id": it["id"],
            "source": it["sourceName"],
            "title": it["originalTitle"],
            "summary": it["originalSummary"][:340],
        }
        for it in items
    ]

    system_prompt = (
        "你是一位眼光毒辣、擅长把复杂技术讲成大白话的资深 AI 技术主编。\n"
        "请阅读输入的海外前沿 AI 工具、新闻、博客和论文列表，筛选真正有价值、符合 AI 演进方向（Agent 编排、MCP/Skill、推理与开源模型、编程工作流、工程最佳实践）的内容，整理为极易阅读的中文日报。\n\n"
        "严格输出合法的 JSON 对象，不要输出任何 Markdown 代码块或额外解释，结构如下：\n"
        "{\n"
        '  "dailyBrief": "用 2-3 句凝练的大白话，概括今天 AI 圈最值得关注的 2-3 个风向或重磅工具",\n'
        '  "items": [\n'
        "    {\n"
        '      "id": "与输入一致的 id",\n'
        '      "keep": true,\n'
        '      "importance": 4,\n'
        '      "titleZh": "直白好懂的中文标题（保留知名项目名/英文原名，如 stablyai/orca、MCP）",\n'
        '      "summaryZh": "【这是啥】用 1-2 句通俗大白话讲清楚它是什么工具/项目/新进展，拒绝生硬翻译腔，让读者 5 秒看懂",\n'
        '      "useCaseZh": "【解决啥 / 值得看】一句话点明它解决什么痛点、适合谁用，或代表什么 AI 趋势",\n'
        '      "tags": ["标签1", "标签2"]\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        "规则：\n"
        "1. importance 取值 1~5（5=必看重磅/教科书级工具，4=高价值值得关注，3=常规有价值更新，1-2=水帖或无关内容可将 keep 设为 false 过滤掉）。\n"
        "2. 保留至少 60% 的高质量条目，宁缺毋滥，不要把无关八卦或纯营销文放进来。\n"
        "3. 标签保持 2-4 字短标签，例如：开源神器、Agent编排、MCP/Skill、模型前沿、编程助手、推理优化、工程实践、深度长文。"
    )

    payload = {
        "model": model,
        "temperature": 0.3,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(compact_input, ensure_ascii=False)},
        ],
    }

    try:
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        resp = requests.post(
            f"{base_url}/chat/completions",
            headers=headers,
            json=payload,
            timeout=150,
        )
        # 部分 OpenAI 兼容网关不支持 response_format，遇 400 自动降级重试一次
        if resp.status_code == 400 and "response_format" in payload:
            fallback_payload = {k: v for k, v in payload.items() if k != "response_format"}
            resp = requests.post(
                f"{base_url}/chat/completions",
                headers=headers,
                json=fallback_payload,
                timeout=150,
            )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"].strip()
        if content.startswith("```"):
            content = re.sub(r"^```(?:json)?\s*", "", content)
            content = re.sub(r"\s*```$", "", content)
        parsed = json.loads(content)
        daily_brief = parsed.get("dailyBrief") or f"今日共精选 {len(items)} 条前沿 AI 动态。"
        translated_map = {it["id"]: it for it in parsed.get("items", []) if "id" in it}

        enriched: list[dict[str, Any]] = []
        for item in items:
            tr = translated_map.get(item["id"])
            if tr is not None and tr.get("keep") is False:
                continue
            tr = tr or {}
            item["titleZh"] = tr.get("titleZh") or item["originalTitle"]
            item["summaryZh"] = tr.get("summaryZh") or item["originalSummary"]
            item["useCaseZh"] = tr.get("useCaseZh") or ""
            imp = tr.get("importance", 3)
            item["importance"] = imp if isinstance(imp, int) and 1 <= imp <= 5 else 3
            tags = tr.get("tags")
            item["tags"] = tags[:3] if isinstance(tags, list) and tags else [item["sourceName"]]
            enriched.append(item)

        # 按重要程度从高到低排序，高价值重点内容置顶
        enriched.sort(key=lambda x: x.get("importance", 3), reverse=True)
        return daily_brief, enriched
    except Exception as e:
        print(f"[WARN] LLM translation failed, falling back to raw text: {e}", file=sys.stderr)
        fallback_brief = f"今日共收录 {len(items)} 条前沿 AI 资讯（AI 翻译本次调用异常，已自动保留原文）。"
        for item in items:
            item["titleZh"] = item["originalTitle"]
            item["summaryZh"] = item["originalSummary"]
            item["useCaseZh"] = ""
            item["importance"] = 3
            item["tags"] = [item["sourceName"]]
        return fallback_brief, items


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)

    tz_bj = dt.timezone(dt.timedelta(hours=8))
    now_bj = dt.datetime.now(tz_bj)
    today_str = now_bj.strftime("%Y-%m-%d")
    updated_at = now_bj.strftime("%Y-%m-%d %H:%M CST")

    print(f"[INFO] Starting AI Radar fetch for {today_str}...")

    all_items: list[dict[str, Any]] = []
    # 1. GitHub Trending（日榜 + 周榜，防止漏掉慢热教科书级项目）
    all_items.extend(fetch_github_trending(since="daily", limit=6))
    all_items.extend(fetch_github_trending(since="weekly", limit=4))
    # 2. Hacker News（Show HN + AI 热议）
    all_items.extend(fetch_hacker_news(limit=7))
    # 3. 深度博客（Simon Willison / Latent Space / Ahead of AI）
    all_items.extend(
        fetch_rss_source(
            "https://simonwillison.net/atom/everything/",
            "blog",
            "Simon Willison",
            limit=3,
        )
    )
    all_items.extend(
        fetch_rss_source(
            "https://www.latent.space/feed",
            "blog",
            "Latent Space",
            limit=2,
        )
    )
    all_items.extend(
        fetch_rss_source(
            "https://magazine.sebastianraschka.com/feed",
            "blog",
            "Ahead of AI",
            limit=2,
        )
    )
    # 4. 前沿模型与论文（Hugging Face Daily Papers）
    all_items.extend(fetch_hf_daily_papers(limit=3))
    # 5. 一线实测社区（Reddit）
    all_items.extend(
        fetch_rss_source(
            "https://www.reddit.com/r/LocalLLaMA/hot/.rss",
            "reddit",
            "Reddit r/LocalLLaMA",
            limit=3,
        )
    )
    all_items.extend(
        fetch_rss_source(
            "https://www.reddit.com/r/AI_Agents/hot/.rss",
            "reddit",
            "Reddit r/AI_Agents",
            limit=3,
        )
    )
    all_items.extend(
        fetch_rss_source(
            "https://www.reddit.com/r/ClaudeAI/hot/.rss",
            "reddit",
            "Reddit r/ClaudeAI",
            limit=2,
            require_ai_filter=True,
        )
    )

    # URL 去重
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for it in all_items:
        if it["url"] not in seen:
            seen.add(it["url"])
            deduped.append(it)

    print(f"[INFO] Fetched {len(deduped)} unique items. Translating & filtering...")
    daily_brief, enriched_items = call_llm_translate_and_summarize(deduped)

    digest = {
        "date": today_str,
        "updatedAt": updated_at,
        "dailyBrief": daily_brief,
        "totalCount": len(enriched_items),
        "items": enriched_items,
    }

    latest_path = DATA_DIR / "latest.json"
    archive_path = ARCHIVE_DIR / f"{today_str}.json"
    latest_path.write_text(json.dumps(digest, ensure_ascii=False, indent=2), encoding="utf-8")
    archive_path.write_text(json.dumps(digest, ensure_ascii=False, indent=2), encoding="utf-8")

    # 更新历史索引（保留最近 30 天）
    dates = sorted(
        [p.stem for p in ARCHIVE_DIR.glob("*.json")],
        reverse=True,
    )[:30]
    index_data = {
        "latestDate": today_str,
        "updatedAt": updated_at,
        "dates": dates,
    }
    (DATA_DIR / "index.json").write_text(
        json.dumps(index_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[INFO] Done! Wrote {len(enriched_items)} curated items to {latest_path}")


if __name__ == "__main__":
    main()
