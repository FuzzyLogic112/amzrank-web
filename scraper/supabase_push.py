# -*- coding: utf-8 -*-
"""
把 amzrank 的抓取结果推送到 Supabase。

只用标准库（urllib），不新增依赖。

配置：在脚本同目录放一个 .env 文件
    SUPABASE_URL=https://xxxxx.supabase.co
    SUPABASE_SERVICE_KEY=eyJ...

service_role key 绕过 RLS，**只能放在你本机**，绝不能进前端代码或提交到 GitHub。
"""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

BATCH = 500


def load_env(env_path=None):
    """读取 .env（当前目录 → 脚本目录），已存在的系统环境变量优先。"""
    candidates = []
    if env_path:
        candidates.append(Path(env_path))
    candidates += [Path.cwd() / ".env", Path(__file__).resolve().parent / ".env",
                   Path(__file__).resolve().parent.parent / ".env"]
    for p in candidates:
        if p.is_file():
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            break

    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_SERVICE_KEY", "")
    if not url or not key:
        raise RuntimeError(
            "缺少 Supabase 配置。请在脚本目录建一个 .env 文件：\n"
            "  SUPABASE_URL=https://xxxxx.supabase.co\n"
            "  SUPABASE_SERVICE_KEY=eyJ...\n"
            "（两个值都在 Supabase 控制台 Settings → API 里）"
        )
    return url, key


def _request(url, key, method, path, body=None, extra_prefer=None, query=""):
    full = f"{url}/rest/v1/{path}{query}"
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Prefer": extra_prefer or "return=representation",
    }
    req = urllib.request.Request(full, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw.strip() else []
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"Supabase {method} {path} 失败 [{e.code}]：{detail}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"连不上 Supabase（{url}）：{e.reason}") from None


def push_snapshot(site, list_type, category, rows, scraped_at, currency,
                  env_path=None, verbose=True):
    """
    上传一次抓取结果。同一 (站点,榜单,类目,时间) 重复推送会覆盖，不产生重复数据。
    返回 snapshot_id。
    """
    url, key = load_env(env_path)

    snap = _request(
        url, key, "POST", "snapshots",
        body=[{
            "site": site, "list_type": list_type, "category": category,
            "scraped_at": scraped_at.isoformat() + "Z" if scraped_at.tzinfo is None
                          else scraped_at.isoformat(),
            "item_count": len(rows), "currency": currency,
        }],
        extra_prefer="return=representation,resolution=merge-duplicates",
        query="?on_conflict=site,list_type,category,scraped_at",
    )
    if not snap:
        raise RuntimeError("Supabase 没有返回 snapshot 记录，无法继续写入明细。")
    snapshot_id = snap[0]["id"]

    # 同一快照重推时先清空明细，避免 rank 冲突
    _request(url, key, "DELETE", "rankings",
             query=f"?snapshot_id=eq.{snapshot_id}", extra_prefer="return=minimal")

    payload = [{
        "snapshot_id": snapshot_id,
        "rank": r["rank"], "asin": r["asin"], "title": r.get("title"),
        "rating": r.get("rating"), "reviews": r.get("reviews"), "price": r.get("price"),
    } for r in rows]

    for i in range(0, len(payload), BATCH):
        _request(url, key, "POST", "rankings",
                 body=payload[i:i + BATCH], extra_prefer="return=minimal")

    if verbose:
        print(f"    已推送 {len(payload)} 条到 Supabase (snapshot {snapshot_id[:8]}…)",
              file=sys.stderr)
    return snapshot_id
