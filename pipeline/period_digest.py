#!/usr/bin/env python3
"""
周报 / 月报：把一段时间内的日报汇总成「这段时间 AI 圈发生了什么」，防止哪天忘了看就错过。

- 每天日报生成后滚动更新「本周」「本月」（周一到今天 / 1 号到今天），过去的周期保持不变
- 从该周期全部日报条目中挑候选，交给大模型做一次全局取舍：
  归纳 3-5 条主线趋势（每条关联具体条目）、选出周期内必看/推荐、写周期速览与要点
- 条目沿用日报里的完整内容（含深度解读），App 直接复用详情页
- 候选集合没变化时跳过大模型调用

也可单独运行补生成：python pipeline/period_digest.py [YYYY-MM-DD]
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_and_translate import ARCHIVE_DIR, DATA_DIR, TZ_BJ, call_llm_json, clean_text, llm_config  # noqa: E402

WEEKLY_DIR = DATA_DIR / "weekly"
MONTHLY_DIR = DATA_DIR / "monthly"

PERIODS = {
    "weekly": {"dir": WEEKLY_DIR, "name": "本周", "max_items": 20, "must": 5, "rec": 10, "team": 4, "keep": 26},
    "monthly": {"dir": MONTHLY_DIR, "name": "本月", "max_items": 40, "must": 8, "rec": 16, "team": 6, "keep": 12},
}

PERIOD_PROMPT = """你是 AI 情报主编，正在给一位"这段时间没顾上看日报"的研发团队负责人写{name}回顾。
下面是{name}每日日报里的候选条目（已按日内重要度初排；aiNative=AI 原生工具/工作流，teamFit=团队试点价值 1-5）。
请做全局取舍，帮他用 5 分钟补上这段时间的 AI 前沿，并挑出最值得在团队里试点的 AI 原生工具。

输出 JSON：
{{
  "teamPicks": ["最多 {team} 个 id：{name}最值得在团队里动手试的 AI 原生工具/做法"],
  "brief": "3-4 句大白话概括{name} AI 圈最重要的变化",
  "takeaways": ["5 条要点，每条不超过 45 字，带具体项目/模型名"],
  "themes": [
    {{"title": "主线趋势标题，不超过 16 字", "summary": "2-3 句说明这条主线发生了什么、为什么重要", "itemIds": ["相关条目 id"]}}
  ],
  "mustRead": ["最多 {must} 个 id：{name}最不能错过的"],
  "recommended": ["最多 {rec} 个 id：值得补看的，不与 mustRead 重复"]
}}

themes 给 3-5 条，每条关联 1-6 个条目；同一事件在不同天重复出现时只选信息最全的那条。只依据输入内容，不要编造。"""


def week_id(d: dt.date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def week_range(d: dt.date) -> tuple[dt.date, dt.date]:
    start = d - dt.timedelta(days=d.weekday())
    return start, start + dt.timedelta(days=6)


def month_range(d: dt.date) -> tuple[dt.date, dt.date]:
    start = d.replace(day=1)
    nxt = (start + dt.timedelta(days=32)).replace(day=1)
    return start, nxt - dt.timedelta(days=1)


def load_items_between(start: dt.date, end: dt.date) -> tuple[list[dict[str, Any]], list[str]]:
    items: list[dict[str, Any]] = []
    days: list[str] = []
    seen_urls: set[str] = set()
    for path in sorted(ARCHIVE_DIR.glob("*.json")):
        try:
            day = dt.date.fromisoformat(path.stem)
        except ValueError:
            continue
        if not (start <= day <= end):
            continue
        try:
            digest = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        days.append(path.stem)
        for it in digest.get("items", []):
            url = (it.get("url") or "").rstrip("/")
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            items.append(dict(it, digestDate=path.stem))
    return items, days


def pick_candidates(items: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    """按重要度取候选，但 AI 原生工具单独保底，不会被模型新闻挤出候选集"""
    by_importance = sorted(
        items,
        key=lambda x: (x.get("importance", 3), x.get("deepDive") is not None, x.get("digestDate", "")),
        reverse=True,
    )
    native = sorted(
        (it for it in items if it.get("aiNative") or it.get("teamPick")),
        key=lambda x: (x.get("teamPick", False), x.get("teamFit", 1)),
        reverse=True,
    )[:20]
    chosen = list({it["id"]: it for it in native + by_importance}.values())
    return chosen[:limit]


def build_period(kind: str, period_id: str, label: str, start: dt.date, end: dt.date, updated_at: str) -> dict[str, Any] | None:
    cfg = PERIODS[kind]
    items, days = load_items_between(start, end)
    if not items:
        return None
    candidates = pick_candidates(items, 60)
    input_hash = hashlib.sha1(
        "|".join(f"{c['id']}:{c.get('importance', 3)}:{c.get('teamFit', 1)}" for c in candidates).encode()
    ).hexdigest()[:16]

    out_path = cfg["dir"] / f"{period_id}.json"
    if out_path.exists():
        try:
            existing = json.loads(out_path.read_text(encoding="utf-8"))
            if existing.get("inputHash") == input_hash:
                print(f"[INFO] {kind} {period_id} unchanged, skip LLM.")
                return existing
        except Exception:
            pass

    by_id = {c["id"]: c for c in candidates}
    brief = f"{label} 共 {len(days)} 期日报、{len(items)} 条动态。"
    takeaways: list[str] = []
    themes: list[dict[str, Any]] = []
    must: list[str] = []
    rec: list[str] = []
    team: list[str] = []

    api_key, _, _ = llm_config()
    if api_key:
        lines = [
            {"id": c["id"], "date": c.get("digestDate", ""), "source": c.get("sourceName", ""),
             "score": c.get("importance", 3), "category": c.get("category", ""),
             "aiNative": c.get("aiNative", False), "teamFit": c.get("teamFit", 1),
             "title": c.get("titleZh") or c.get("originalTitle", ""),
             "oneLiner": c.get("oneLiner") or (c.get("summaryZh") or "")[:80]}
            for c in candidates
        ]
        try:
            res = call_llm_json(
                PERIOD_PROMPT.format(name=cfg["name"], must=cfg["must"], rec=cfg["rec"], team=cfg["team"]),
                json.dumps(lines, ensure_ascii=False),
                timeout=150,
            )
            brief = clean_text(res.get("brief")) or brief
            takeaways = [clean_text(t) for t in res.get("takeaways", []) if clean_text(t)][:5]
            must = [i for i in res.get("mustRead", []) if i in by_id][: cfg["must"]]
            rec = [i for i in res.get("recommended", []) if i in by_id and i not in must][: cfg["rec"]]
            team = [i for i in res.get("teamPicks", []) if i in by_id][: cfg["team"]]
            for t in res.get("themes", [])[:5]:
                if not isinstance(t, dict) or not clean_text(t.get("title")):
                    continue
                ids = [i for i in t.get("itemIds", []) if i in by_id][:6]
                themes.append({"title": clean_text(t.get("title")), "summary": clean_text(t.get("summary")), "itemIds": ids})
        except Exception as e:
            print(f"[WARN] {kind} {period_id} LLM failed, fallback to daily scores: {e}", file=sys.stderr)
    if not must and not rec:
        must = [c["id"] for c in candidates if c.get("importance", 3) >= 5][: cfg["must"]]
        rec = [c["id"] for c in candidates if c.get("importance", 3) == 4 and c["id"] not in must][: cfg["rec"]]
    if not team:
        team = [c["id"] for c in candidates if c.get("teamPick") or (c.get("aiNative") and c.get("teamFit", 1) >= 4)][: cfg["team"]]

    chosen: list[str] = list(dict.fromkeys(team + must + rec + [i for t in themes for i in t["itemIds"]]))
    for c in candidates:
        if len(chosen) >= cfg["max_items"]:
            break
        if c["id"] not in chosen:
            chosen.append(c["id"])

    final_items = []
    for cid in chosen:
        it = dict(by_id[cid])
        it["importance"] = 5 if cid in must else 4 if cid in rec else min(it.get("importance", 3), 3)
        it["teamPick"] = cid in team
        final_items.append(it)
    final_items.sort(key=lambda x: (x["importance"], x.get("digestDate", "")), reverse=True)

    return {
        "periodType": kind,
        "date": period_id,
        "rangeLabel": label,
        "updatedAt": updated_at,
        "dailyBrief": brief,
        "takeaways": takeaways,
        "themes": themes,
        "dayCount": len(days),
        "totalCount": len(final_items),
        "sourceItemCount": len(items),
        "inputHash": input_hash,
        "items": final_items,
    }


def list_periods(kind: str) -> list[dict[str, str]]:
    cfg = PERIODS[kind]
    result = []
    for path in sorted(cfg["dir"].glob("*.json"), reverse=True)[: cfg["keep"]]:
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            result.append({"id": path.stem, "label": d.get("rangeLabel", path.stem)})
        except Exception:
            continue
    return result


def update_period_digests(today: dt.date, updated_at: str) -> None:
    WEEKLY_DIR.mkdir(parents=True, exist_ok=True)
    MONTHLY_DIR.mkdir(parents=True, exist_ok=True)

    w_start, w_end = week_range(today)
    m_start, m_end = month_range(today)
    jobs = [
        ("weekly", week_id(today), f"{w_start:%m.%d} - {w_end:%m.%d}", w_start, w_end),
        ("monthly", f"{today:%Y-%m}", f"{today.year} 年 {today.month} 月", m_start, m_end),
    ]
    # 周一 / 1 号额外补一次上个周期，确保最后一天的日报也被汇总进去
    if today.weekday() == 0:
        prev = today - dt.timedelta(days=1)
        ps, pe = week_range(prev)
        jobs.append(("weekly", week_id(prev), f"{ps:%m.%d} - {pe:%m.%d}", ps, pe))
    if today.day == 1:
        prev = today - dt.timedelta(days=1)
        ps, pe = month_range(prev)
        jobs.append(("monthly", f"{prev:%Y-%m}", f"{prev.year} 年 {prev.month} 月", ps, pe))

    for kind, pid, label, start, end in jobs:
        digest = build_period(kind, pid, label, start, end, updated_at)
        if digest is None:
            continue
        (PERIODS[kind]["dir"] / f"{pid}.json").write_text(json.dumps(digest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[INFO] {kind} {pid}: {digest['totalCount']} items from {digest['dayCount']} days.")

    index_path = DATA_DIR / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
    index["weeks"] = list_periods("weekly")
    index["months"] = list_periods("monthly")
    index_path.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    now_bj = dt.datetime.now(TZ_BJ)
    day = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else now_bj.date()
    update_period_digests(day, now_bj.strftime("%Y-%m-%d %H:%M CST"))
