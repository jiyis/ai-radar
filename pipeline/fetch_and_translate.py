#!/usr/bin/env python3
"""
AI Radar Daily Pipeline (v2)
每日自动抓取高信噪比的前沿 AI 工具、社区讨论、深度博客与论文风向，
先补充抓取 GitHub README / 原文页面摘要作为真实上下文（拒绝看标题瞎猜），
再分批调用兼容 OpenAI 格式的大模型 API（默认适配腾讯云 TokenPlan deepseek/deepseek-v4-pro）：
1. 自动过滤低价值水帖，按重要程度（1-5分）排序
2. 为每条资讯生成准确、有深度的 3 段式中文解读：
   - 「这是做啥的」(summaryZh)
   - 「使用场景」(useCaseZh)
   - 「启发与思考」(insightZh)
3. 生成静态 JSON 供 Android App 消费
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


def clean_html(raw: str, max_len: int = 600) -> str:
    if not raw:
        return ""
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    text = soup.get_text(" ", strip=True)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_len]


def fetch_github_readme_snippet(repo_path: str, max_len: int = 900) -> str:
    """快速拉取 GitHub README 前 900 字，让大模型真正读懂项目是干啥的"""
    for branch in ("HEAD", "main", "master"):
        for filename in ("README.md", "readme.md"):
            raw_url = f"https://raw.githubusercontent.com/{repo_path}/{branch}/{filename}"
            try:
                r = requests.get(raw_url, headers=HEADERS, timeout=6)
                if r.status_code == 200 and r.text.strip():
                    # 去掉图片/徽章 Markdown 语法，保留纯文字说明
                    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", r.text)
                    text = re.sub(r"<[^>]+>", " ", text)
                    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
                    text = re.sub(r"\s+", " ", text).strip()
                    return text[:max_len]
            except Exception:
                continue
    return ""


def fetch_webpage_snippet(url: str, max_len: int = 700) -> str:
    """快速抓取文章/项目主页的 meta description 与正文开头，避免看标题瞎猜"""
    if not url or "news.ycombinator.com" in url or "reddit.com" in url:
        return ""
    if "github.com/" in url:
        m = re.match(r"https?://github\.com/([^/]+/[^/?#]+)", url)
        if m:
            snippet = fetch_github_readme_snippet(m.group(1), max_len=max_len)
            if snippet:
                return snippet
    try:
        r = requests.get(url, headers=HEADERS, timeout=6)
        if r.status_code != 200 or "text/html" not in r.headers.get("Content-Type", ""):
            return ""
        soup = BeautifulSoup(r.text[:40000], "html.parser")
        meta = soup.find("meta", attrs={"name": "description"}) or soup.find(
            "meta", attrs={"property": "og:description"}
        )
        meta_desc = (meta.get("content") or "").strip() if meta else ""
        paragraphs = [p.get_text(" ", strip=True) for p in soup.find_all("p")[:8]]
        body_text = " ".join(p for p in paragraphs if len(p) > 30)
        combined = f"{meta_desc} {body_text}".strip()
        combined = re.sub(r"\s+", " ", combined)
        return combined[:max_len]
    except Exception:
        return ""


def fetch_github_trending(since: str = "daily", limit: int = 5) -> list[dict[str, Any]]:
    """抓取 GitHub Trending（daily / weekly）并补充 README 上下文"""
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
                "_repoPath": repo_path,
            }
            if is_ai_related(f"{repo_path} {desc}"):
                ai_candidates.append(item)
            else:
                fallback_candidates.append(item)

        items = (ai_candidates + fallback_candidates)[:limit]
        for it in items:
            readme = fetch_github_readme_snippet(it.pop("_repoPath", ""))
            if readme:
                it["_context"] = f"Repo description: {it['originalSummary']}\nREADME excerpt: {readme}"
            else:
                it["_context"] = it["originalSummary"]
    except Exception as e:
        print(f"[WARN] GitHub Trending ({since}) fetch failed: {e}", file=sys.stderr)
    return items


def fetch_hacker_news(limit: int = 6) -> list[dict[str, Any]]:
    """抓取过去 48 小时高赞 Show HN 与 AI 讨论，并抓原文页面摘要"""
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
                story_text = clean_html(hit.get("story_text") or "", max_len=600)
                page_snippet = story_text or fetch_webpage_snippet(target_url, max_len=700)
                items.append(
                    {
                        "id": make_id("hn", target_url),
                        "source": "hackernews",
                        "sourceName": "Hacker News",
                        "originalTitle": title,
                        "originalSummary": page_snippet[:240] or f"Hacker News 热门讨论（{points} 赞 / {comments} 评论）",
                        "_context": page_snippet or f"HN title: {title} ({points} points, {comments} comments)",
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


def fetch_hf_daily_papers(limit: int = 3) -> list[dict[str, Any]]:
    """抓取 Hugging Face Daily Papers 高赞前沿论文"""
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
            summary = (paper.get("summary") or "").strip().replace("\n", " ")[:700]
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
                    "originalSummary": summary[:260] or title,
                    "_context": summary or title,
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
    """通用 RSS 抓取器（Simon Willison / Latent Space / Ahead of AI / Reddit）"""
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
            summary = clean_html(summary_raw, max_len=700)
            if require_ai_filter and not is_ai_related(f"{title} {summary}"):
                continue
            published = entry.get("published") or entry.get("updated") or ""
            items.append(
                {
                    "id": make_id(source_key, link),
                    "source": source_key,
                    "sourceName": source_name,
                    "originalTitle": title,
                    "originalSummary": summary[:260] or title,
                    "_context": summary or title,
                    "url": link,
                    "metrics": published[:16] if published else "最新更新",
                }
            )
            if len(items) >= limit:
                break
    except Exception as e:
        print(f"[WARN] RSS fetch failed ({source_name}): {e}", file=sys.stderr)
    return items


def _call_llm_json(
    base_url: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_content: str,
    timeout: int = 90,
) -> dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload: dict[str, Any] = {
        "model": model,
        "temperature": 0.3,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
    }
    resp = requests.post(
        f"{base_url}/chat/completions",
        headers=headers,
        json=payload,
        timeout=timeout,
    )
    if resp.status_code == 400 and "response_format" in payload:
        payload.pop("response_format", None)
        resp = requests.post(
            f"{base_url}/chat/completions",
            headers=headers,
            json=payload,
            timeout=timeout,
        )
    if resp.status_code >= 400:
        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")
    content = resp.json()["choices"][0]["message"]["content"].strip()
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*", "", content)
        content = re.sub(r"\s*```$", "", content)
    return json.loads(content)


def call_llm_translate_and_summarize(items: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    """
    分批调用大模型（每批 6 条，防超时与截断），为每条真实内容生成：
    - titleZh    : 直白中文标题（保留项目名/专有名词）
    - summaryZh  : 「这是做啥的」准确、通俗的功能/内容介绍
    - useCaseZh  : 「使用场景」具体适用场景与解决的痛点
    - insightZh  : 「启发与思考」技术亮点、对比传统做法的突破或 AI 趋势判断
    """
    api_key = (os.getenv("LLM_API_KEY") or "").strip()
    base_url = (os.getenv("LLM_BASE_URL") or "https://tokenhub.tencentmaas.com/plan/v3").strip().rstrip("/")
    model = (os.getenv("LLM_MODEL") or "deepseek/deepseek-v4-pro").strip()

    print(f"[INFO] LLM config -> base_url={base_url}, model={model}, api_key_set={bool(api_key)}")

    if not api_key or not items:
        fallback_brief = f"今日共收录 {len(items)} 条前沿 AI 动态（未检测到 LLM_API_KEY，保留原文）。"
        for item in items:
            item.pop("_context", None)
            item["titleZh"] = item["originalTitle"]
            item["summaryZh"] = item["originalSummary"]
            item["useCaseZh"] = ""
            item["insightZh"] = ""
            item["importance"] = 3
            item["tags"] = [item["sourceName"]]
        return fallback_brief, items

    batch_prompt = (
        "你是一位眼光毒辣、擅长把前沿技术讲透的资深 AI 技术主编。\n"
        "请仔细阅读每条资讯提供的原文摘要/README 内容（切忌只看标题瞎猜！），将其整理为通俗、准确、有思考深度的中文情报卡片。\n\n"
        "严格输出合法 JSON，不要包含 Markdown 代码块或多余文字：\n"
        "{\n"
        '  "items": [\n'
        "    {\n"
        '      "id": "原样返回输入 id",\n'
        '      "keep": true,\n'
        '      "importance": 4,\n'
        '      "titleZh": "清晰直白的中文标题（保留知名开源项目名/专有名词）",\n'
        '      "summaryZh": "【这是做啥的】基于真实内容，用 2 句大白话准确说明它是什么工具/论文/观点、核心能力或原理是什么，拒绝生硬机翻",\n'
        '      "useCaseZh": "【使用场景】具体说明在什么工作/开发场景下能用上它、解决什么实际痛点、适合哪类人",\n'
        '      "insightZh": "【启发与思考】用 1-2 句有含金量的话点评：它比传统做法强在哪？反映了什么 AI 发展方向？或有哪些值得借鉴的工程思路/局限性？",\n'
        '      "tags": ["标签1", "标签2"]\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        "要求：\n"
        "1. importance 为 1~5 整数（5=必看教科书级工具/重磅发布，4=高价值值得关注，3=常规有价值动态，1-2=水帖/无关内容设 keep=false 过滤）。\n"
        "2. 严格忠于输入的 context 内容，如果原文信息有限，如实说明，不要编造不存在的功能。\n"
        "3. 标签 2-4 字短标签，如：开源神器、Agent编排、MCP/Skill、模型前沿、编程助手、推理优化、工程实践、深度长文。"
    )

    batch_size = 6
    enriched: list[dict[str, Any]] = []
    success_batches = 0

    for start in range(0, len(items), batch_size):
        batch = items[start : start + batch_size]
        compact_input = [
            {
                "id": it["id"],
                "source": it["sourceName"],
                "title": it["originalTitle"],
                "context": (it.get("_context") or it["originalSummary"])[:800],
            }
            for it in batch
        ]
        try:
            parsed = _call_llm_json(
                base_url=base_url,
                api_key=api_key,
                model=model,
                system_prompt=batch_prompt,
                user_content=json.dumps(compact_input, ensure_ascii=False),
                timeout=90,
            )
            translated_map = {it["id"]: it for it in parsed.get("items", []) if "id" in it}
            success_batches += 1
            for item in batch:
                item.pop("_context", None)
                tr = translated_map.get(item["id"])
                if tr is not None and tr.get("keep") is False:
                    continue
                tr = tr or {}
                item["titleZh"] = tr.get("titleZh") or item["originalTitle"]
                item["summaryZh"] = tr.get("summaryZh") or item["originalSummary"]
                item["useCaseZh"] = tr.get("useCaseZh") or ""
                item["insightZh"] = tr.get("insightZh") or ""
                imp = tr.get("importance", 3)
                item["importance"] = imp if isinstance(imp, int) and 1 <= imp <= 5 else 3
                tags = tr.get("tags")
                item["tags"] = tags[:3] if isinstance(tags, list) and tags else [item["sourceName"]]
                enriched.append(item)
            print(f"[INFO] Batch {start // batch_size + 1} translated successfully ({len(batch)} items).")
        except Exception as e:
            print(f"[WARN] Batch {start // batch_size + 1} failed: {e}", file=sys.stderr)
            for item in batch:
                item.pop("_context", None)
                item["titleZh"] = item["originalTitle"]
                item["summaryZh"] = item["originalSummary"]
                item["useCaseZh"] = ""
                item["insightZh"] = ""
                item["importance"] = 3
                item["tags"] = [item["sourceName"]]
                enriched.append(item)

    enriched.sort(key=lambda x: x.get("importance", 3), reverse=True)

    # 单独生成今日趋势总览（短输入、极快）
    daily_brief = f"今日共精选 {len(enriched)} 条前沿 AI 工具、开源项目与深度思考。"
    if success_batches > 0 and enriched:
        try:
            top_titles = [
                f"- [{it['sourceName']}] {it['titleZh']}：{it['summaryZh'][:80]}"
                for it in enriched[:10]
            ]
            brief_res = _call_llm_json(
                base_url=base_url,
                api_key=api_key,
                model=model,
                system_prompt='请根据以下今日精选 AI 资讯，输出 JSON：{"dailyBrief": "用 2-3 句凝练的大白话概括今日最核心的 2-3 个 AI 趋势与必看亮点"}',
                user_content="\n".join(top_titles),
                timeout=45,
            )
            if brief_res.get("dailyBrief"):
                daily_brief = brief_res["dailyBrief"].strip()
        except Exception as e:
            print(f"[WARN] Daily brief generation failed: {e}", file=sys.stderr)

    return daily_brief, enriched


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)

    tz_bj = dt.timezone(dt.timedelta(hours=8))
    now_bj = dt.datetime.now(tz_bj)
    today_str = now_bj.strftime("%Y-%m-%d")
    updated_at = now_bj.strftime("%Y-%m-%d %H:%M CST")

    print(f"[INFO] Starting AI Radar v2 fetch for {today_str}...")

    all_items: list[dict[str, Any]] = []
    all_items.extend(fetch_github_trending(since="daily", limit=5))
    all_items.extend(fetch_github_trending(since="weekly", limit=3))
    all_items.extend(fetch_hacker_news(limit=6))
    all_items.extend(
        fetch_rss_source("https://simonwillison.net/atom/everything/", "blog", "Simon Willison", limit=3)
    )
    all_items.extend(
        fetch_rss_source("https://www.latent.space/feed", "blog", "Latent Space", limit=2)
    )
    all_items.extend(
        fetch_rss_source("https://magazine.sebastianraschka.com/feed", "blog", "Ahead of AI", limit=2)
    )
    all_items.extend(fetch_hf_daily_papers(limit=3))
    all_items.extend(
        fetch_rss_source("https://www.reddit.com/r/LocalLLaMA/hot/.rss", "reddit", "Reddit r/LocalLLaMA", limit=2)
    )
    all_items.extend(
        fetch_rss_source("https://www.reddit.com/r/AI_Agents/hot/.rss", "reddit", "Reddit r/AI_Agents", limit=2)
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

    print(f"[INFO] Fetched {len(deduped)} unique items with real context. Running batched LLM analysis...")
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

    dates = sorted([p.stem for p in ARCHIVE_DIR.glob("*.json")], reverse=True)[:30]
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
