#!/usr/bin/env python3
"""
AI Radar Daily Pipeline (v3)

目标：让人每天花 10 分钟就能看懂 AI 前沿在发生什么，并能顺手学到东西。

流程：
1. 多源抓取（GitHub Trending / Hacker News / 官方博客 / 深度博客 / 中文媒体 /
   HF 论文 / HF 热门模型 / 关注项目 Release），并补抓 README、原文、HN 评论作为真实上下文
2. 时间窗口过滤 + 跨天去重（data/seen.json），避免旧文和连续多天重复
3. 大模型三阶段处理（兼容 OpenAI 格式 API）：
   - 阶段 1 分批解读：中文标题 / 一句话 / 是什么 / 场景 / 启发 / 主题分类 / 初评分
   - 阶段 2 全局排序：从全部条目中挑出「必看」「推荐」，生成今日速览与要点
   - 阶段 3 深度解读：只对必看/推荐条目生成 痛点 / 核心思路 / 上手实战 / 同类对比 / 前置概念 / 值不值得
4. 输出静态 JSON 供 Android App 消费，并滚动更新周报 / 月报（period_digest.py）
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import feedparser
import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
ARCHIVE_DIR = DATA_DIR / "archive"
SEEN_PATH = DATA_DIR / "seen.json"
WATCHLIST_PATH = Path(__file__).resolve().parent / "watchlist.txt"

TZ_BJ = dt.timezone(dt.timedelta(hours=8))
NOW_UTC = dt.datetime.now(dt.timezone.utc)

SEEN_KEEP_DAYS = 30
BATCH_CONTEXT_CHARS = 2000
DEEP_CONTEXT_CHARS = 6000
MAX_MUST_READ = 3
MAX_RECOMMENDED = 6
MAX_TEAM_PICKS = 3
MAX_DEEP_DIVES = 12

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
HEADERS = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8"}

CATEGORIES = ["模型发布", "Agent", "编程工具", "推理部署", "研究论文", "工程实践", "行业观点", "安全政策"]

AI_KEYWORDS = [
    "ai", "llm", "agent", "mcp", "claude", "codex", "gemini", "openai",
    "anthropic", "deepseek", "qwen", "llama", "rag", "embedding", "vector",
    "transformer", "copilot", "cursor", "worktree", "prompt", "skill",
    "inference", "vllm", "ollama", "diffusion", "multimodal", "reasoning",
    "model", "neural", "gpt", "workflow", "automation", "benchmark",
    "fine-tune", "finetune", "rlhf", "lora", "gguf", "mlx", "coding", "ide",
    "大模型", "智能体", "模型", "推理", "算力", "具身",
]

# AI 原生工具的特征词：用于在「GitHub 新星」里优先挑出 Agent 开发/协作类工具
AI_NATIVE_HINTS = [
    "agent", "mcp", "skill", "claude code", "codex", "cursor", "coding assistant", "copilot",
    "worktree", "workflow", "multi-agent", "subagent", "context engineering", "memory", "harness",
]

# ---------------------------------------------------------------------------
# 信息源配置：max_age_hours 控制时效窗口；周更类博客放宽到 7 天（配合 seen.json 只推一次）
# ---------------------------------------------------------------------------
RSS_SOURCES: list[dict[str, Any]] = [
    # 官方一手发布
    {"url": "https://openai.com/news/rss.xml", "key": "official", "name": "OpenAI", "limit": 3, "max_age_hours": 72},
    {"url": "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_news.xml",
     "key": "official", "name": "Anthropic", "limit": 2, "max_age_hours": 96},
    {"url": "https://deepmind.google/blog/rss.xml", "key": "official", "name": "Google DeepMind", "limit": 2, "max_age_hours": 72},
    {"url": "https://blog.google/technology/ai/rss/", "key": "official", "name": "Google AI", "limit": 2, "max_age_hours": 72},
    {"url": "https://huggingface.co/blog/feed.xml", "key": "official", "name": "Hugging Face", "limit": 2, "max_age_hours": 72},
    # 深度博客 / 周报
    {"url": "https://simonwillison.net/atom/everything/", "key": "blog", "name": "Simon Willison", "limit": 3, "max_age_hours": 48},
    {"url": "https://www.latent.space/feed", "key": "blog", "name": "Latent Space", "limit": 2, "max_age_hours": 168},
    {"url": "https://magazine.sebastianraschka.com/feed", "key": "blog", "name": "Ahead of AI", "limit": 1, "max_age_hours": 168},
    {"url": "https://www.interconnects.ai/feed", "key": "blog", "name": "Interconnects", "limit": 1, "max_age_hours": 168},
    {"url": "https://jack-clark.net/feed/", "key": "blog", "name": "Import AI", "limit": 1, "max_age_hours": 168},
    # 中文
    {"url": "https://www.qbitai.com/feed", "key": "cn", "name": "量子位", "limit": 3, "max_age_hours": 48, "ai_filter": True},
    {"url": "https://baoyu.io/feed.xml", "key": "cn", "name": "宝玉", "limit": 1, "max_age_hours": 168},
]

_session = requests.Session()
_session.headers.update(HEADERS)
_session.mount("https://", HTTPAdapter(max_retries=Retry(total=2, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])))

source_stats: dict[str, int] = {}
failed_sources: list[str] = []


def record_source(name: str, items: list[dict[str, Any]], error: Exception | None = None) -> list[dict[str, Any]]:
    source_stats[name] = source_stats.get(name, 0) + len(items)
    if error is not None:
        failed_sources.append(name)
        print(f"[WARN] {name} fetch failed: {error}", file=sys.stderr)
    return items


def is_ai_related(text: str) -> bool:
    lower = text.lower()
    for kw in AI_KEYWORDS:
        if len(kw) <= 3 and kw.isascii():
            if re.search(rf"\b{re.escape(kw)}\b", lower):
                return True
        elif kw in lower:
            return True
    return False


def make_id(source: str, url: str) -> str:
    return hashlib.sha1(f"{source}:{url}".encode("utf-8")).hexdigest()[:12]


def clean_html(raw: str, max_len: int = 3000) -> str:
    if not raw:
        return ""
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "img", "figure"]):
        tag.decompose()
    text = soup.get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text).strip()[:max_len]


def fmt_published(ts: dt.datetime | None) -> str:
    return ts.astimezone(TZ_BJ).strftime("%m-%d %H:%M") if ts else ""


def entry_time(entry: Any) -> dt.datetime | None:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    return dt.datetime(*parsed[:6], tzinfo=dt.timezone.utc)


# ---------------------------------------------------------------------------
# 上下文补充
# ---------------------------------------------------------------------------
_PRIORITY_HEADING = re.compile(
    r"(install|quick ?start|getting started|usage|how it works|architecture|overview|features|why|example|"
    r"安装|快速|上手|使用|原理|架构|特性|功能|示例)",
    re.I,
)


def condense_markdown(md: str, max_len: int) -> str:
    """保留 README 开头介绍 + 安装/上手/原理/架构等关键章节（含代码块），去掉徽章和 HTML 噪音"""
    md = re.sub(r"^---\n.*?\n---\n", "", md, flags=re.S)  # YAML front matter（HF model card）
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md)
    md = re.sub(r"<(img|picture|source|br|hr)[^>]*>", "", md, flags=re.I)
    md = re.sub(r"</?(p|div|a|h\d|sup|sub|details|summary|picture|span|b|strong|em|table|tr|td|th)[^>]*>", " ", md, flags=re.I)
    md = re.sub(r"\[\]\([^)]*\)", "", md)
    md = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", md)
    md = re.sub(r"^[ \t]+$", "", md, flags=re.M)
    md = re.sub(r"\n{3,}", "\n\n", md)

    sections = re.split(r"\n(?=#{1,3} )", md)
    intro = sections[0].strip() if sections else ""
    picked = [intro[:1500]]
    used = len(picked[0])
    for sec in sections[1:]:
        heading = sec.split("\n", 1)[0]
        if _PRIORITY_HEADING.search(heading):
            chunk = sec.strip()[:1500]
            if used + len(chunk) > max_len:
                break
            picked.append(chunk)
            used += len(chunk)
    if used < max_len // 2:
        for sec in sections[1:]:
            if sec.strip()[:1500] in picked:
                continue
            chunk = sec.strip()[:800]
            if used + len(chunk) > max_len:
                break
            picked.append(chunk)
            used += len(chunk)
    text = "\n\n".join(p for p in picked if p)
    return re.sub(r"[ \t]+", " ", text).strip()[:max_len]


def fetch_github_readme(repo_path: str, max_len: int = DEEP_CONTEXT_CHARS) -> str:
    for branch in ("HEAD", "main", "master"):
        for filename in ("README.md", "readme.md", "README_EN.md"):
            try:
                r = _session.get(f"https://raw.githubusercontent.com/{repo_path}/{branch}/{filename}", timeout=8)
                if r.status_code == 200 and r.text.strip():
                    return condense_markdown(r.text, max_len)
            except Exception:
                continue
    return ""


def fetch_webpage_text(url: str, max_len: int = 3500) -> str:
    if not url or "news.ycombinator.com" in url:
        return ""
    m = re.match(r"https?://github\.com/([^/]+/[^/?#]+)/?$", url)
    if m:
        readme = fetch_github_readme(m.group(1), max_len=max_len)
        if readme:
            return readme
    try:
        r = _session.get(url, timeout=10)
        if r.status_code != 200 or "text/html" not in r.headers.get("Content-Type", ""):
            return ""
        soup = BeautifulSoup(r.text[:300000], "html.parser")
        meta = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", attrs={"property": "og:description"})
        meta_desc = (meta.get("content") or "").strip() if meta else ""
        root = soup.find("article") or soup.find("main") or soup
        paragraphs = [p.get_text(" ", strip=True) for p in root.find_all(["p", "li", "pre"])[:60]]
        body_text = " ".join(p for p in paragraphs if len(p) > 30)
        return re.sub(r"\s+", " ", f"{meta_desc} {body_text}").strip()[:max_len]
    except Exception:
        return ""


def fetch_hn_top_comments(story_id: str, max_comments: int = 4) -> str:
    try:
        r = _session.get(f"https://hn.algolia.com/api/v1/items/{story_id}", timeout=10)
        r.raise_for_status()
        children = [c for c in r.json().get("children", []) if c.get("text")]
        snippets = [clean_html(c["text"], max_len=350) for c in children[:max_comments]]
        return "\n".join(f"- {s}" for s in snippets if s)
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# 各信息源抓取
# ---------------------------------------------------------------------------
def fetch_github_trending(since: str = "daily", limit: int = 5) -> list[dict[str, Any]]:
    name = "GitHub Trending" if since == "daily" else "GitHub 周榜"
    items: list[dict[str, Any]] = []
    try:
        resp = _session.get(f"https://github.com/trending?since={since}", timeout=20)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for art in soup.select("article.Box-row"):
            h2 = art.select_one("h2 a")
            if not h2:
                continue
            repo_path = h2.get("href", "").strip().lstrip("/")
            if not repo_path:
                continue
            desc_el = art.select_one("p")
            desc = desc_el.get_text(" ", strip=True) if desc_el else ""
            if not is_ai_related(f"{repo_path} {desc}"):
                continue
            lang_el = art.select_one('[itemprop="programmingLanguage"]')
            lang = lang_el.get_text(strip=True) if lang_el else ""
            stars_period = next(
                (s.get_text(" ", strip=True) for s in art.select("span")
                 if re.search(r"stars (today|this week)", s.get_text(" ", strip=True), re.I)),
                "",
            )
            star_link = art.select_one(f'a[href="/{repo_path}/stargazers"]')
            total_stars = star_link.get_text(" ", strip=True) if star_link else ""
            url = f"https://github.com/{repo_path}"
            items.append({
                "id": make_id("github", url),
                "source": "github",
                "sourceName": name,
                "originalTitle": repo_path,
                "originalSummary": desc,
                "url": url,
                "metrics": " · ".join(p for p in [f"★ {total_stars}" if total_stars else "", stars_period, lang] if p),
                "_repoPath": repo_path,
            })
    except Exception as e:
        return record_source(name, [], e)
    return record_source(name, items[: limit * 2])  # 去重后再截断，多留候选


def fetch_github_rising(limit: int = 4, days: int = 21, min_stars: int = 150) -> list[dict[str, Any]]:
    """GitHub 新星：近 3 周新建、涨星快的 AI 仓库。multica 这类 AI 原生工具往往先在这里冒头，之后才上 Trending"""
    name = "GitHub 新星"
    items: list[dict[str, Any]] = []
    since = (NOW_UTC - dt.timedelta(days=days)).date().isoformat()
    headers = {"Accept": "application/vnd.github+json"}
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    params = {"q": f"created:>{since} stars:>{min_stars}", "sort": "stars", "order": "desc", "per_page": 100}
    api = requests.Session()
    api.trust_env = False  # 不读取 ~/.netrc 等本机凭据，只用显式传入的 token
    api.headers.update(HEADERS)
    try:
        resp = api.get("https://api.github.com/search/repositories", params=params, headers=headers, timeout=20)
        if resp.status_code == 401 and token:
            headers.pop("Authorization")
            resp = api.get("https://api.github.com/search/repositories", params=params, headers=headers, timeout=20)
        resp.raise_for_status()
        repos = []
        for repo in resp.json().get("items", []):
            name_desc = f"{repo['full_name']} {repo.get('description') or ''}".lower()
            if repo.get("fork") or not is_ai_related(f"{name_desc} {' '.join(repo.get('topics') or [])}"):
                continue
            # topics 常被堆砌关键词，特征词只匹配仓库名和简介
            native_hits = sum(1 for kw in AI_NATIVE_HINTS if re.search(rf"\b{re.escape(kw)}", name_desc))
            repos.append((min(native_hits, 3), repo.get("stargazers_count", 0), repo))
        repos.sort(key=lambda x: (x[0], x[1]), reverse=True)
        for _, _, repo in repos:
            desc = repo.get("description") or ""
            url = repo["html_url"]
            items.append({
                "id": make_id("github", url),
                "source": "github",
                "sourceName": name,
                "originalTitle": repo["full_name"],
                "originalSummary": desc,
                "url": url,
                "metrics": " · ".join(p for p in [
                    f"★ {repo.get('stargazers_count', 0):,}", f"{repo.get('created_at', '')[:10]} 创建", repo.get("language") or ""
                ] if p),
                "_repoPath": repo["full_name"],
            })
            if len(items) >= limit * 2:
                break
    except Exception as e:
        return record_source(name, [], e)
    return record_source(name, items)


def enrich_github(items: list[dict[str, Any]]) -> None:
    def work(it: dict[str, Any]) -> None:
        readme = fetch_github_readme(it.pop("_repoPath", ""))
        it["_context"] = f"Repo description: {it['originalSummary']}\nREADME:\n{readme}" if readme else it["originalSummary"]

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(work, items))


def fetch_hacker_news(limit: int = 6) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    since_ts = int((NOW_UTC - dt.timedelta(hours=36)).timestamp())
    queries = [
        f"https://hn.algolia.com/api/v1/search?tags=show_hn&numericFilters=created_at_i>{since_ts},points>25&hitsPerPage=20",
        f"https://hn.algolia.com/api/v1/search?tags=story&numericFilters=created_at_i>{since_ts},points>80&hitsPerPage=40",
    ]
    error: Exception | None = None
    for api_url in queries:
        try:
            resp = _session.get(api_url, timeout=15)
            resp.raise_for_status()
            for hit in resp.json().get("hits", []):
                title = (hit.get("title") or "").strip()
                obj_id = hit.get("objectID", "")
                hn_url = f"https://news.ycombinator.com/item?id={obj_id}"
                target_url = (hit.get("url") or hn_url).strip()
                if not title or target_url in seen_urls or not is_ai_related(title):
                    continue
                seen_urls.add(target_url)
                points = hit.get("points") or 0
                comments = hit.get("num_comments") or 0
                items.append({
                    "id": make_id("hn", target_url),
                    "source": "hackernews",
                    "sourceName": "Hacker News",
                    "originalTitle": title,
                    "originalSummary": "",
                    "url": target_url,
                    "discussionUrl": hn_url,
                    "metrics": f"▲ {points} · 💬 {comments}",
                    "_hnId": obj_id,
                    "_storyText": clean_html(hit.get("story_text") or ""),
                    "_points": points,
                })
        except Exception as e:
            error = e
    items.sort(key=lambda x: x["_points"], reverse=True)
    return record_source("Hacker News", items[: limit * 2], error)


def enrich_hn(items: list[dict[str, Any]]) -> None:
    def work(it: dict[str, Any]) -> None:
        body = it.pop("_storyText", "") or fetch_webpage_text(it["url"])
        comments = fetch_hn_top_comments(it.pop("_hnId", ""))
        it.pop("_points", None)
        it["originalSummary"] = body[:240]
        parts = [f"Article:\n{body}" if body else f"HN title only: {it['originalTitle']}"]
        if comments:
            parts.append(f"Top HN comments (community reaction):\n{comments}")
        it["_context"] = "\n\n".join(parts)

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(work, items))


def fetch_hf_daily_papers(limit: int = 3) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        resp = _session.get("https://huggingface.co/api/daily_papers", timeout=20)
        resp.raise_for_status()
        papers = resp.json()
        papers = sorted(papers, key=lambda x: (x.get("paper") or {}).get("upvotes", 0), reverse=True)
        for entry in papers[: limit * 2]:
            paper = entry.get("paper") or {}
            paper_id = paper.get("id", "")
            title = (paper.get("title") or entry.get("title") or "").strip()
            summary = (paper.get("summary") or "").strip().replace("\n", " ")
            if not title or not paper_id:
                continue
            url = f"https://huggingface.co/papers/{paper_id}"
            items.append({
                "id": make_id("paper", url),
                "source": "paper",
                "sourceName": "HF Daily Papers",
                "originalTitle": title,
                "originalSummary": summary[:240],
                "_context": f"Paper abstract:\n{summary}",
                "url": url,
                "metrics": f"🔥 {paper.get('upvotes') or 0} upvotes",
            })
    except Exception as e:
        return record_source("HF Daily Papers", [], e)
    return record_source("HF Daily Papers", items)


def fetch_hf_trending_models(limit: int = 3) -> list[dict[str, Any]]:
    """HF 热门模型：新模型发布最直接的信号；跳过量化/微调等衍生版本"""
    items: list[dict[str, Any]] = []
    try:
        resp = _session.get("https://huggingface.co/api/models?sort=trendingScore&limit=30", timeout=20)
        resp.raise_for_status()
        for m in resp.json():
            model_id = m.get("id", "")
            tags = m.get("tags") or []
            if any(t.startswith(("base_model:quantized", "base_model:finetune", "base_model:adapter", "base_model:merge")) for t in tags):
                continue
            if "gguf" in tags:
                continue
            created = m.get("createdAt") or ""
            try:
                created_at = dt.datetime.fromisoformat(created.replace("Z", "+00:00"))
                if NOW_UTC - created_at > dt.timedelta(days=30):
                    continue
            except ValueError:
                pass
            url = f"https://huggingface.co/{model_id}"
            items.append({
                "id": make_id("model", url),
                "source": "model",
                "sourceName": "HF 热门模型",
                "originalTitle": model_id,
                "originalSummary": m.get("pipeline_tag") or "",
                "url": url,
                "metrics": f"❤ {m.get('likes', 0)} · ⬇ {m.get('downloads', 0):,} · {m.get('pipeline_tag') or ''}".rstrip(" ·"),
                "_modelId": model_id,
            })
            if len(items) >= limit * 2:
                break
    except Exception as e:
        return record_source("HF 热门模型", [], e)
    return record_source("HF 热门模型", items)


def enrich_models(items: list[dict[str, Any]]) -> None:
    def work(it: dict[str, Any]) -> None:
        model_id = it.pop("_modelId", "")
        card = ""
        try:
            r = _session.get(f"https://huggingface.co/{model_id}/raw/main/README.md", timeout=10)
            if r.status_code == 200:
                card = condense_markdown(r.text, DEEP_CONTEXT_CHARS)
        except Exception:
            pass
        it["originalSummary"] = card[:240] or it["originalSummary"]
        it["_context"] = f"Model card:\n{card}" if card else f"Model id: {model_id}, task: {it['originalSummary']}"

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(work, items))


def fetch_rss_source(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    max_age = dt.timedelta(hours=cfg.get("max_age_hours", 72))
    try:
        resp = _session.get(cfg["url"], timeout=20)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.content)
        for entry in parsed.entries:
            title = (entry.get("title") or "").strip()
            link = (entry.get("link") or "").strip()
            if not title or not link:
                continue
            published = entry_time(entry)
            if published and NOW_UTC - published > max_age:
                continue
            content = (entry.get("content") or [{}])[0].get("value", "")
            summary = clean_html(content or entry.get("summary") or entry.get("description") or "", max_len=DEEP_CONTEXT_CHARS)
            if cfg.get("ai_filter") and not is_ai_related(f"{title} {summary[:500]}"):
                continue
            items.append({
                "id": make_id(cfg["key"], link),
                "source": cfg["key"],
                "sourceName": cfg["name"],
                "originalTitle": title,
                "originalSummary": summary[:240],
                "_context": summary,
                "url": link,
                "metrics": fmt_published(published),
                "publishedAt": published.isoformat() if published else "",
            })
            if len(items) >= cfg.get("limit", 3):
                break
    except Exception as e:
        return record_source(cfg["name"], [], e)
    return record_source(cfg["name"], items)


def enrich_thin_rss(items: list[dict[str, Any]]) -> None:
    """RSS 只给了一两句摘要时，补抓原文正文"""
    thin = [it for it in items if it["source"] in ("official", "blog", "cn") and len(it.get("_context", "")) < 600]

    def work(it: dict[str, Any]) -> None:
        page = fetch_webpage_text(it["url"], max_len=DEEP_CONTEXT_CHARS)
        if len(page) > len(it.get("_context", "")):
            it["_context"] = page
            it["originalSummary"] = it["originalSummary"] or page[:240]

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(work, thin))


def load_watchlist() -> list[str]:
    if not WATCHLIST_PATH.exists():
        return []
    repos = []
    for line in WATCHLIST_PATH.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if re.fullmatch(r"[\w.-]+/[\w.-]+", line):
            repos.append(line)
    return repos


_PRERELEASE = re.compile(r"(nightly|alpha|beta|\brc\d*\b|-rc|preview|canary|dev\d*$)", re.I)


def fetch_watchlist_releases(max_age_hours: int = 72) -> list[dict[str, Any]]:
    """关注项目的新版本（watchlist.txt），一发版就推送，并附带 Release Notes 让大模型讲清更新了什么"""
    items: list[dict[str, Any]] = []
    error: Exception | None = None
    for repo in load_watchlist():
        try:
            resp = _session.get(f"https://github.com/{repo}/releases.atom", timeout=15)
            resp.raise_for_status()
            parsed = feedparser.parse(resp.content)
            stable = [e for e in parsed.entries if not _PRERELEASE.search(e.get("title", ""))]
            for entry in stable[:1]:
                published = entry_time(entry)
                if not published or NOW_UTC - published > dt.timedelta(hours=max_age_hours):
                    continue
                link = (entry.get("link") or "").strip()
                content = (entry.get("content") or [{}])[0].get("value", "") or entry.get("summary", "")
                notes = clean_html(content, max_len=DEEP_CONTEXT_CHARS)
                items.append({
                    "id": make_id("release", link),
                    "source": "release",
                    "sourceName": "关注项目更新",
                    "originalTitle": f"{repo} {entry.get('title', '').strip()}",
                    "originalSummary": notes[:240],
                    "_context": f"This is a new release of the GitHub project {repo}.\nRelease notes:\n{notes}",
                    "url": link,
                    "metrics": fmt_published(published),
                    "publishedAt": published.isoformat(),
                })
        except Exception as e:
            error = e
    return record_source("关注项目更新", items, error)


# ---------------------------------------------------------------------------
# 跨天去重
# ---------------------------------------------------------------------------
def load_seen() -> dict[str, str]:
    if SEEN_PATH.exists():
        try:
            return json.loads(SEEN_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    seen: dict[str, str] = {}
    for path in sorted(ARCHIVE_DIR.glob("*.json")):
        try:
            for it in json.loads(path.read_text(encoding="utf-8")).get("items", []):
                seen.setdefault(it["url"].rstrip("/"), path.stem)
        except Exception:
            continue
    return seen


def save_seen(seen: dict[str, str], today: str) -> None:
    cutoff = (dt.date.fromisoformat(today) - dt.timedelta(days=SEEN_KEEP_DAYS)).isoformat()
    pruned = {k: v for k, v in seen.items() if v >= cutoff}
    SEEN_PATH.write_text(json.dumps(pruned, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")


def dedupe(items: list[dict[str, Any]], seen: dict[str, str], today: str, caps: dict[str, int]) -> list[dict[str, Any]]:
    """去掉往期推送过的 URL（当天重跑不受影响），并按来源上限截断"""
    result: list[dict[str, Any]] = []
    in_run: set[str] = set()
    per_source: dict[str, int] = {}
    for it in items:
        url = it["url"].rstrip("/")
        if url in in_run or (url in seen and seen[url] != today):
            continue
        cap = caps.get(it["sourceName"])
        if cap is not None and per_source.get(it["sourceName"], 0) >= cap:
            continue
        in_run.add(url)
        per_source[it["sourceName"]] = per_source.get(it["sourceName"], 0) + 1
        result.append(it)
    return result


# ---------------------------------------------------------------------------
# LLM
# ---------------------------------------------------------------------------
def llm_config() -> tuple[str, str, str]:
    api_key = (os.getenv("LLM_API_KEY") or "").strip()
    base_url = (os.getenv("LLM_BASE_URL") or "https://tokenhub.tencentmaas.com/plan/v3").strip().rstrip("/")
    model = (os.getenv("LLM_MODEL") or "deepseek/deepseek-v4-pro").strip()
    return api_key, base_url, model


def call_llm_json(system_prompt: str, user_content: str, timeout: int = 120, retries: int = 2) -> dict[str, Any]:
    api_key, base_url, model = llm_config()
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload: dict[str, Any] = {
        "model": model,
        "temperature": 0.3,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
    }
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = requests.post(f"{base_url}/chat/completions", headers=headers, json=payload, timeout=timeout)
            if resp.status_code == 400 and "response_format" in payload:
                payload.pop("response_format", None)
                resp = requests.post(f"{base_url}/chat/completions", headers=headers, json=payload, timeout=timeout)
            if resp.status_code >= 400:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")
            content = resp.json()["choices"][0]["message"]["content"].strip()
            content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content)
            return json.loads(content)
        except Exception as e:
            last_err = e
            if attempt < retries:
                time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"LLM failed after {retries + 1} attempts: {last_err}")


_BRACKET_PREFIX = re.compile(r"^\s*【[^】]{1,12}】\s*")


def clean_text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return _BRACKET_PREFIX.sub("", value).strip()


def to_int(value: Any, default: int = 3) -> int:
    try:
        v = int(value)
        return v if 1 <= v <= 5 else default
    except (TypeError, ValueError):
        return default


STAGE1_PROMPT = f"""你是一位擅长把前沿技术讲透的资深 AI 技术主编，读者是想快速跟上 AI 前沿的中文工程师。
请仔细阅读每条资讯的 context（README / 原文 / 论文摘要 / Release Notes / HN 评论），整理为中文情报卡片。只能依据 context，严禁编造。

严格输出 JSON：
{{
  "items": [
    {{
      "id": "原样返回",
      "keep": true,
      "importance": 3,
      "category": "{'/'.join(CATEGORIES)} 之一",
      "titleZh": "直白的中文标题，保留项目名/专有名词，不超过 30 字",
      "oneLiner": "一句话说清它是什么，不超过 30 字，给列表页扫读用",
      "summaryZh": "它是什么、核心能力或原理，2-3 句大白话",
      "useCaseZh": "什么人在什么场景下用得上，解决什么具体痛点",
      "insightZh": "1-2 句有含金量的点评：比传统做法强在哪、反映什么趋势、有什么局限；有 HN 评论时结合社区观点",
      "tags": ["2-4 字短标签", "最多 3 个"],
      "aiNative": false,
      "teamFit": 1
    }}
  ]
}}

规则：
1. importance 1-5：5=行业级重磅（头部模型/框架发布、范式变化），4=值得花 10 分钟了解，3=常规动态，1-2=水帖或与 AI 无关，此时 keep=false。
2. 宁可打低分也不要全给 4 分；同一批里要拉开差距。
3. context 信息不足时如实写"原文信息有限"，不要猜。
4. 字段值是纯文本，不要带【】前缀或 Markdown。
5. 「关注项目更新」类条目：summaryZh 讲清这一版新增/改变了什么；只有 bug 修复或零碎小改动时 importance=2、keep=false。
6. aiNative：是否为「AI 原生工具/工作流」——以 Agent/大模型为核心重新设计的开发、协作或工作方式，而不是给老工具加个 AI 按钮。
   典型：把编程 Agent 当队友放进看板派活（multica）、用 Git Worktree 并行跑多个 Agent（orca）、多 Agent 分角色协作、
   Agent 技能/规范体系（SKILL.md、MCP 生态工具）、Agent 记忆与上下文管理、面向 Agent 设计的 CLI/DSL。模型发布、论文、新闻观点一般为 false。
7. teamFit 1-5：一个中文研发团队（10-30 人，已在用 Cursor/Claude Code 等）拿来试点的价值与可行性。
   5=开源/可自托管、上手快、能直接改善团队协作或研发流程；3=有启发但需要较多改造；1=与团队落地无关。"""

STAGE2_PROMPT = f"""你是 AI 情报日报主编。下面是今天全部候选条目（已初评）。读者是一位研发团队负责人：既要跟上 AI 前沿，
更要发现能在团队里试点的 AI 原生工具和新工作方式（aiNative=true、teamFit 高的条目）。请站在"今天只有 10 分钟"的角度做全局取舍。

输出 JSON：
{{
  "teamPicks": ["最多 {MAX_TEAM_PICKS} 个 id：最值得在团队里动手试一试的 AI 原生工具/做法；没有就给空数组"],
  "mustRead": ["最多 {MAX_MUST_READ} 个 id：今天不看会错过行业重要变化的"],
  "recommended": ["最多 {MAX_RECOMMENDED} 个 id：值得花时间了解的，不与 mustRead 重复"],
  "dailyBrief": "2-3 句大白话概括今天最核心的趋势",
  "takeaways": ["3 条今日要点，每条不超过 40 字，带上具体项目/模型名"],
  "duplicates": ["报道同一事件的重复条目 id：同一事件只保留信息最全的那条，其余放这里"]
}}

宁缺毋滥：没有真正重磅的内容时 mustRead 可以少于 {MAX_MUST_READ} 个甚至为空。"""

STAGE3_PROMPT = """你是一位擅长教学的资深 AI 工程师。读者看完卡片后想真正搞懂这条内容并能上手。
只依据提供的 context，context 没提到的写"原文未提及"，严禁编造命令、参数或数据。

输出 JSON：
{
  "problem": "解决什么痛点：以前大家怎么做、哪里难受（2-3 句）",
  "howItWorks": "核心思路：关键设计/原理/架构是什么，为什么这样做有效（3-5 句，讲到机制层面）",
  "quickStart": "上手实战：工具类给出安装命令和最小用法（命令必须来自 context，可用换行分步）；论文/观点类写如何在自己的工作中验证或借鉴",
  "comparison": "同类对比：和已知的同类方案/上一版本相比的差异与取舍",
  "concepts": [{"term": "读懂这条需要的前置概念", "explain": "一句话解释"}],
  "verdict": "值不值得投入时间：适合谁、不适合谁、主要局限",
  "teamPilot": {
    "scenario": "在团队里最适合先拿来试的一个具体场景",
    "steps": ["2-4 步可执行的试点步骤，从安装/部署到跑通第一个真实任务"],
    "cost": "投入估计：部署方式、需要的账号/模型额度、大约几人天",
    "risks": "风险与前提：代码/数据安全、对现有流程的侵入、项目成熟度",
    "successMetric": "怎么判断试点有效：可观察的指标"
  }
}
concepts 给 2-4 个。只有输入里 aiNative 为 true 时才输出 teamPilot，否则省略该字段。
所有字段为纯文本中文，不要 Markdown 标题。"""


def apply_fallback(item: dict[str, Any]) -> dict[str, Any]:
    item.pop("_context", None)
    item.setdefault("titleZh", item["originalTitle"])
    item.setdefault("oneLiner", "")
    item.setdefault("summaryZh", item["originalSummary"])
    item.setdefault("useCaseZh", "")
    item.setdefault("insightZh", "")
    item.setdefault("importance", 3)
    item.setdefault("category", "")
    item.setdefault("tags", [item["sourceName"]])
    item.setdefault("aiNative", False)
    item.setdefault("teamFit", 1)
    item.setdefault("teamPick", False)
    return item


def stage1_batch(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    batch_size = 5
    result: list[dict[str, Any]] = []

    def run(batch: list[dict[str, Any]]) -> list[dict[str, Any]]:
        compact = [
            {"id": it["id"], "source": it["sourceName"], "metrics": it.get("metrics", ""),
             "title": it["originalTitle"], "context": (it.get("_context") or it["originalSummary"])[:BATCH_CONTEXT_CHARS]}
            for it in batch
        ]
        try:
            parsed = call_llm_json(STAGE1_PROMPT, json.dumps(compact, ensure_ascii=False))
        except Exception as e:
            print(f"[WARN] Stage1 batch failed, keep raw text: {e}", file=sys.stderr)
            return [dict(it, _rawFallback=True) for it in batch]
        by_id = {x.get("id"): x for x in parsed.get("items", []) if isinstance(x, dict)}
        out = []
        for it in batch:
            tr = by_id.get(it["id"])
            if tr is None:
                out.append(dict(it, _rawFallback=True))
                continue
            if tr.get("keep") is False:
                continue
            category = clean_text(tr.get("category"))
            tags = [clean_text(t) for t in (tr.get("tags") or []) if clean_text(t)][:3]
            out.append(dict(
                it,
                titleZh=clean_text(tr.get("titleZh")) or it["originalTitle"],
                oneLiner=clean_text(tr.get("oneLiner")),
                summaryZh=clean_text(tr.get("summaryZh")) or it["originalSummary"],
                useCaseZh=clean_text(tr.get("useCaseZh")),
                insightZh=clean_text(tr.get("insightZh")),
                importance=to_int(tr.get("importance")),
                category=category if category in CATEGORIES else "",
                tags=tags or [it["sourceName"]],
                aiNative=tr.get("aiNative") is True,
                teamFit=to_int(tr.get("teamFit"), default=1),
            ))
        return out

    batches = [items[i: i + batch_size] for i in range(0, len(items), batch_size)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for out in pool.map(run, batches):
            result.extend(out)
    return result


def filter_rising(items: list[dict[str, Any]], keep: int = 6) -> list[dict[str, Any]]:
    """GitHub 新星候选较杂：只保留 AI 原生工具或本身足够重要的，按 teamFit 取前 keep 个"""
    rising = [it for it in items if it["sourceName"] == "GitHub 新星"]
    good = [it for it in rising if it.get("aiNative") or it.get("importance", 3) >= 4]
    good.sort(key=lambda x: (x.get("teamFit", 1), x.get("importance", 3)), reverse=True)
    allowed = {it["id"] for it in good[:keep]}
    return [it for it in items if it["sourceName"] != "GitHub 新星" or it["id"] in allowed]


def merge_duplicates(items: list[dict[str, Any]], dup_ids: set[str]) -> list[dict[str, Any]]:
    """同一事件的重复条目并入同主题的保留条目，作为「其他来源」链接保留下来"""
    dups = [it for it in items if it["id"] in dup_ids]
    kept = [it for it in items if it["id"] not in dup_ids]
    if not dups or not kept:
        return items
    for d in dups:
        d_words = set(re.findall(r"[\w.-]{3,}", f"{d['originalTitle']} {d.get('titleZh', '')}".lower()))
        host = max(kept, key=lambda k: len(d_words & set(re.findall(r"[\w.-]{3,}", f"{k['originalTitle']} {k.get('titleZh', '')}".lower()))))
        host.setdefault("relatedLinks", []).append({"sourceName": d["sourceName"], "title": d.get("titleZh") or d["originalTitle"], "url": d["url"]})
    return kept


def stage2_rank(items: list[dict[str, Any]]) -> tuple[str, list[str], list[dict[str, Any]]]:
    lines = [
        {"id": it["id"], "source": it["sourceName"], "metrics": it.get("metrics", ""), "score": it.get("importance", 3),
         "aiNative": it.get("aiNative", False), "teamFit": it.get("teamFit", 1),
         "title": it.get("titleZh", ""), "oneLiner": it.get("oneLiner") or it.get("summaryZh", "")[:80]}
        for it in items
    ]
    brief = f"今日共精选 {len(items)} 条前沿 AI 动态。"
    takeaways: list[str] = []
    team_picks: list[str] = []
    try:
        res = call_llm_json(STAGE2_PROMPT, json.dumps(lines, ensure_ascii=False), timeout=90)
        dup_ids = {i for i in res.get("duplicates", []) if isinstance(i, str)}
        team_picks = [i for i in res.get("teamPicks", []) if isinstance(i, str) and i not in dup_ids][:MAX_TEAM_PICKS]
        must = [i for i in res.get("mustRead", []) if isinstance(i, str) and i not in dup_ids][:MAX_MUST_READ]
        rec = [i for i in res.get("recommended", []) if isinstance(i, str) and i not in must and i not in dup_ids][:MAX_RECOMMENDED]
        brief = clean_text(res.get("dailyBrief")) or brief
        takeaways = [clean_text(t) for t in res.get("takeaways", []) if clean_text(t)][:3]
        items = merge_duplicates(items, dup_ids)
    except Exception as e:
        print(f"[WARN] Stage2 rank failed, fallback to stage1 scores: {e}", file=sys.stderr)
        ordered = sorted(items, key=lambda x: x.get("importance", 3), reverse=True)
        must = [it["id"] for it in ordered if it.get("importance", 3) >= 5][:MAX_MUST_READ]
        rec = [it["id"] for it in ordered if it.get("importance", 3) == 4][:MAX_RECOMMENDED]

    if not team_picks:
        native = sorted((it for it in items if it.get("aiNative") and it.get("teamFit", 1) >= 4),
                        key=lambda x: x.get("teamFit", 1), reverse=True)
        team_picks = [it["id"] for it in native][:MAX_TEAM_PICKS]

    for it in items:
        it["teamPick"] = it["id"] in team_picks
        it["_rawScore"] = it.get("importance", 3)
        if it["id"] in must:
            it["importance"] = 5
        elif it["id"] in rec:
            it["importance"] = 4
        else:
            it["importance"] = min(it.get("importance", 3), 3)
    items.sort(key=lambda x: (x["importance"], x["_rawScore"]), reverse=True)
    for it in items:
        it.pop("_rawScore", None)
    return brief, takeaways, items


def stage3_deep_dive(items: list[dict[str, Any]]) -> None:
    """必看/推荐 + 团队可试 + 高 teamFit 的 AI 原生工具都做深度解读；AI 原生工具优先，不受总排名挤压"""
    def priority(it: dict[str, Any]) -> tuple[int, int]:
        if it.get("teamPick"):
            return 0, 0
        if it.get("aiNative") and it.get("teamFit", 1) >= 4:
            return 1, -it.get("teamFit", 1)
        return 2, -it.get("importance", 3)

    eligible = [
        it for it in items
        if not it.get("_rawFallback")
        and (it.get("importance", 3) >= 4 or it.get("teamPick") or (it.get("aiNative") and it.get("teamFit", 1) >= 4))
    ]
    targets = sorted(eligible, key=priority)[:MAX_DEEP_DIVES]

    def work(it: dict[str, Any]) -> None:
        payload = {
            "title": it["originalTitle"],
            "source": it["sourceName"],
            "url": it["url"],
            "aiNative": bool(it.get("aiNative")),
            "summaryZh": it.get("summaryZh", ""),
            "context": (it.get("_context") or "")[:DEEP_CONTEXT_CHARS],
        }
        try:
            res = call_llm_json(STAGE3_PROMPT, json.dumps(payload, ensure_ascii=False), timeout=150)
        except Exception as e:
            print(f"[WARN] Deep dive failed for {it['originalTitle']}: {e}", file=sys.stderr)
            return
        concepts = [
            {"term": clean_text(c.get("term")), "explain": clean_text(c.get("explain"))}
            for c in res.get("concepts", []) if isinstance(c, dict) and clean_text(c.get("term"))
        ][:4]
        it["deepDive"] = {
            "problem": clean_text(res.get("problem")),
            "howItWorks": clean_text(res.get("howItWorks")),
            "quickStart": clean_text(res.get("quickStart")),
            "comparison": clean_text(res.get("comparison")),
            "concepts": concepts,
            "verdict": clean_text(res.get("verdict")),
        }
        pilot = res.get("teamPilot")
        if it.get("aiNative") and isinstance(pilot, dict) and clean_text(pilot.get("scenario")):
            it["deepDive"]["teamPilot"] = {
                "scenario": clean_text(pilot.get("scenario")),
                "steps": [clean_text(s) for s in pilot.get("steps", []) if clean_text(s)][:4],
                "cost": clean_text(pilot.get("cost")),
                "risks": clean_text(pilot.get("risks")),
                "successMetric": clean_text(pilot.get("successMetric")),
            }

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(work, targets))
    print(f"[INFO] Deep dive generated for {sum(1 for t in targets if t.get('deepDive'))}/{len(targets)} items.")


def analyze(items: list[dict[str, Any]]) -> tuple[str, list[str], list[dict[str, Any]]]:
    api_key, base_url, model = llm_config()
    print(f"[INFO] LLM config -> base_url={base_url}, model={model}, api_key_set={bool(api_key)}")
    if not api_key or not items:
        return f"今日共收录 {len(items)} 条前沿 AI 动态（未配置 LLM_API_KEY，保留原文）。", [], [apply_fallback(it) for it in items]

    enriched = filter_rising(stage1_batch(items))
    brief, takeaways, enriched = stage2_rank(enriched)
    stage3_deep_dive(enriched)
    for it in enriched:
        it.pop("_rawFallback", None)
        apply_fallback(it)
    return brief, takeaways, enriched


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)

    now_bj = NOW_UTC.astimezone(TZ_BJ)
    today = now_bj.strftime("%Y-%m-%d")
    updated_at = now_bj.strftime("%Y-%m-%d %H:%M CST")
    print(f"[INFO] Starting AI Radar v3 fetch for {today}...")

    raw: list[dict[str, Any]] = []
    raw += fetch_watchlist_releases()
    raw += fetch_github_trending("daily", limit=5)
    raw += fetch_github_trending("weekly", limit=3)
    raw += fetch_github_rising(limit=6)  # 返回 12 个候选，解读后由 filter_rising 收窄
    raw += fetch_hacker_news(limit=6)
    raw += fetch_hf_trending_models(limit=3)
    raw += fetch_hf_daily_papers(limit=3)
    for cfg in RSS_SOURCES:
        raw += fetch_rss_source(cfg)

    seen = load_seen()
    caps = {"关注项目更新": 4, "GitHub Trending": 5, "GitHub 周榜": 3, "GitHub 新星": 12, "Hacker News": 6, "HF 热门模型": 3, "HF Daily Papers": 3}
    items = dedupe(raw, seen, today, caps)
    print(f"[INFO] {len(raw)} raw -> {len(items)} after cross-day dedupe. Enriching context...")

    enrich_github([it for it in items if "_repoPath" in it])
    enrich_hn([it for it in items if "_hnId" in it])
    enrich_models([it for it in items if "_modelId" in it])
    enrich_thin_rss(items)

    daily_brief, takeaways, enriched = analyze(items)

    for it in enriched:
        seen[it["url"].rstrip("/")] = today
    save_seen(seen, today)

    digest = {
        "date": today,
        "updatedAt": updated_at,
        "dailyBrief": daily_brief,
        "takeaways": takeaways,
        "totalCount": len(enriched),
        "sourceStats": source_stats,
        "failedSources": failed_sources,
        "items": enriched,
    }
    body = json.dumps(digest, ensure_ascii=False, indent=2)
    (DATA_DIR / "latest.json").write_text(body, encoding="utf-8")
    (ARCHIVE_DIR / f"{today}.json").write_text(body, encoding="utf-8")

    dates = sorted((p.stem for p in ARCHIVE_DIR.glob("*.json")), reverse=True)[:30]
    (DATA_DIR / "index.json").write_text(
        json.dumps({"latestDate": today, "updatedAt": updated_at, "dates": dates}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    from period_digest import update_period_digests

    update_period_digests(now_bj.date(), updated_at)

    print(f"[INFO] Source stats: {source_stats}")
    if failed_sources:
        print(f"[WARN] Failed sources: {failed_sources}", file=sys.stderr)
    print(f"[INFO] Done! Wrote {len(enriched)} items to data/latest.json")


if __name__ == "__main__":
    main()
