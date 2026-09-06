# -*- coding: utf-8 -*-
"""
删除 gen_fake_august.py 插入的虚构数据。

判定规则：scraped_at < 2026-09-01（真实抓取从这天才开始），
或直接按 amzrank_out/synthetic_snapshots.json 里记录的 snapshot id 删除。
"""
import json
import sys
from pathlib import Path

from supabase_push import load_env, _request

BASE = Path(__file__).resolve().parent
MANIFEST = BASE / "amzrank_out" / "synthetic_snapshots.json"


def main():
    url, key = load_env()

    if MANIFEST.is_file():
        ids = [x["snapshot_id"] for x in json.loads(MANIFEST.read_text(encoding="utf-8"))]
        print(f"按清单删除 {len(ids)} 个虚构快照 …")
    else:
        rows = _request(url, key, "GET", "snapshots",
                         query="?select=id,scraped_at&scraped_at=lt.2026-09-01T00:00:00Z")
        ids = [r["id"] for r in rows]
        print(f"按日期(<2026-09-01)找到 {len(ids)} 个虚构快照 …")

    if not ids:
        print("没有要删除的数据。")
        return

    for sid in ids:
        _request(url, key, "DELETE", "rankings", query=f"?snapshot_id=eq.{sid}", extra_prefer="return=minimal")
        _request(url, key, "DELETE", "snapshots", query=f"?id=eq.{sid}", extra_prefer="return=minimal")
        print(f"  删除 {sid[:8]}…")

    if MANIFEST.is_file():
        MANIFEST.unlink()
    print(f"完成，共删除 {len(ids)} 个快照及其明细。")


if __name__ == "__main__":
    main()
