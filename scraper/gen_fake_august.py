# -*- coding: utf-8 -*-
"""
生成 2026 年 8 月的虚构历史数据并推送到 Supabase，用于预览趋势图。

标记方式：scraped_at 落在 2026-09-01 之前的快照均为虚构数据（真实抓取从
2026-09-01 才开始），可用 remove_synthetic_data.py 一键清除。
同时把插入的 snapshot id 记到 amzrank_out/synthetic_snapshots.json 备查。
"""
import datetime as dt
import json
import random
from pathlib import Path

from supabase_push import push_snapshot

random.seed(42)

BASE = Path(__file__).resolve().parent
REAL_SNAPSHOT = BASE / "amzrank_out" / "snapshots" / "jp__bestsellers__electronics__20260901-0736.json"
MANIFEST = BASE / "amzrank_out" / "synthetic_snapshots.json"

real = json.loads(REAL_SNAPSHOT.read_text(encoding="utf-8"))
rows_real = real["rows"]
n = len(rows_real)

# 每个 ASIN 的“热度分”，分数越高排名越靠前；初始值取真实排名的倒数
state = {}
for r in rows_real:
    state[r["asin"]] = {
        "score": (n + 1) - r["rank"],
        "reviews": float(r["reviews"]) if r.get("reviews") is not None else 0.0,
        "price": float(r["price"]) if r.get("price") is not None else None,
        "rating": float(r["rating"]) if r.get("rating") is not None else None,
        "title": r.get("title"),
    }

days = [dt.date(2026, 8, d) for d in range(31, 0, -1)]  # 8/31 倒推到 8/1

manifest = []
for day in days:
    rows_out = []
    for asin, s in state.items():
        s["score"] += random.gauss(0, 2.5)
        # 评论数只减不增（倒推着走 = 随时间只增不减）
        s["reviews"] = max(0, s["reviews"] - abs(random.gauss(s["reviews"] * 0.01 + 1, s["reviews"] * 0.005 + 1)))
        if s["price"] is not None:
            s["price"] *= max(0.5, min(1.6, random.gauss(1.0, 0.02)))
        if s["rating"] is not None:
            s["rating"] = min(5.0, max(3.0, s["rating"] + random.gauss(0, 0.02)))

    ranked = sorted(state.items(), key=lambda kv: kv[1]["score"], reverse=True)
    for i, (asin, s) in enumerate(ranked, start=1):
        rows_out.append({
            "rank": i,
            "asin": asin,
            "title": s["title"],
            "rating": round(s["rating"], 1) if s["rating"] is not None else None,
            "reviews": int(round(s["reviews"])),
            "price": round(s["price"]) if s["price"] is not None else None,
        })

    scraped_at = dt.datetime(day.year, day.month, day.day, 9, 0, 0)
    snap_id = push_snapshot(
        site=real["site"], list_type=real["list"], category=real["category"],
        rows=rows_out, scraped_at=scraped_at, currency="JPY",
    )
    manifest.append({"date": day.isoformat(), "snapshot_id": snap_id})
    print(f"{day.isoformat()}  ->  snapshot {snap_id[:8]}…  ({len(rows_out)} 条)")

MANIFEST.parent.mkdir(parents=True, exist_ok=True)
MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\n共写入 {len(manifest)} 天虚构数据，清单存于 {MANIFEST}")
