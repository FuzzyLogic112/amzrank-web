#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
amzrank — Amazon 榜单抓取工具（Best Sellers / Movers & Shakers / New Releases）

支持：多站点（美/日/德/英）· 多类目批量 · 多榜单类型 · 历史快照与自动对比 · Excel 输出

用法示例
--------
# 抓日本站 家電＆カメラ Top 100
python amzrank.py --site jp --category electronics

# 一次抓多个类目，各 Top 100，输出一个多 sheet 的 Excel
python amzrank.py --site jp --category electronics kitchen beauty

# 抓飙升榜，并与上一次快照对比
python amzrank.py --site us --category electronics --list movers --diff

# 只抓 Top 50（第 1 页）
python amzrank.py --site de --category electronics --pages 1

# 看有哪些常用类目 slug
python amzrank.py --list-categories

依赖
----
pip install playwright openpyxl
playwright install chromium
"""

import argparse
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

# ----------------------------------------------------------------------------
# 站点配置
# ----------------------------------------------------------------------------
# lang_cookie: Amazon 各站语言 cookie 名不同，且必须走 cookie —— ?language= 查询参数无效。
# dec: 小数分隔符。德国站用逗号（€12,99），英美用点（$12.99），日本站无小数。
SITES = {
    "jp": {"domain": "www.amazon.co.jp", "lang_cookie": "lc-acbjp", "lang": "ja_JP",
           "currency": "JPY", "symbol": "¥",  "dec": ".", "fmt": '¥#,##0;;-',
           "delta_fmt": '+#,##0;-#,##0;0'},
    "us": {"domain": "www.amazon.com",   "lang_cookie": "lc-main", "lang": "en_US",
           "currency": "USD", "symbol": "$",  "dec": ".", "fmt": '$#,##0.00;;-',
           "delta_fmt": '+#,##0.00;-#,##0.00;0'},
    "uk": {"domain": "www.amazon.co.uk", "lang_cookie": "lc-acbuk", "lang": "en_GB",
           "currency": "GBP", "symbol": "£",  "dec": ".", "fmt": '£#,##0.00;;-',
           "delta_fmt": '+#,##0.00;-#,##0.00;0'},
    "de": {"domain": "www.amazon.de",    "lang_cookie": "lc-acbde", "lang": "de_DE",
           "currency": "EUR", "symbol": "€",  "dec": ",", "fmt": '#,##0.00 €;;-',
           "delta_fmt": '+#,##0.00;-#,##0.00;0'},
}

LISTS = {
    "bestsellers": {"path": "bestsellers",       "label": "Best Sellers 热销榜"},
    "movers":      {"path": "movers-and-shakers", "label": "Movers & Shakers 飙升榜"},
    "new":         {"path": "new-releases",      "label": "New Releases 新品榜"},
}

# 常用类目 slug（各站基本通用；个别站点 slug 有差异，抓不到时去榜单页地址栏确认）
COMMON_CATEGORIES = {
    "electronics":     "电子产品 / 家電＆カメラ",
    "kitchen":         "家居厨房 / ホーム＆キッチン",
    "beauty":          "美容个护",
    "hpc":             "医药健康 / ドラッグストア",
    "sports":          "运动户外",
    "toys":            "玩具",
    "fashion":         "服饰",
    "office-products": "办公用品",
    "pet-supplies":    "宠物用品",
    "automotive":      "汽车用品",
    "computers":       "电脑",
    "videogames":      "游戏",
}

ITEMS_PER_PAGE = 50

# ----------------------------------------------------------------------------
# 页面内提取脚本：只取原始字符串，解析全部交给 Python（各站格式差异大）
# ----------------------------------------------------------------------------
ITEM_SEL = '[id^="gridItemRoot"], .zg-grid-general-faceout'

# 同一个商品会被这两个选择器各命中一次：外层 #gridItemRoot 里套着内层
# .zg-grid-general-faceout。排名徽标只在外层，内层那份缺 rank 本来就会被丢掉，
# 看着没事；真正要命的是滚动懒加载靠节点数判断「加载够了没」——30 条被数成
# 60 条，于是停在一半，每天都只拿到该有的一半数据。
# 所以：祖先已经命中的节点，不再单独算一次。
JS_ITEMS = (
    "[...document.querySelectorAll('{sel}')]"
    ".filter(el => !(el.parentElement && el.parentElement.closest('{sel}')))"
).format(sel=ITEM_SEL)

JS_COUNT = "() => " + JS_ITEMS + ".length"

JS_EXTRACT = "() => " + JS_ITEMS + r""".map(it => {
  const t = s => { const e = it.querySelector(s); return e ? e.innerText.trim() : null; };
  const reviewHref = it.querySelector('a[href*="/product-reviews/"]');
  const anyHref    = it.querySelector('a.a-link-normal');
  const href = (reviewHref && reviewHref.getAttribute('href'))
            || (anyHref && anyHref.getAttribute('href')) || '';
  return {
    rank_raw:    t('.zg-bdg-text'),
    title:       t('[class*="line-clamp"]'),
    rating_raw:  t('.a-icon-alt'),
    reviews_raw: t('span.a-size-small'),
    price_raw:   t('[class*="p13n-sc-price"]'),
    href:        href,
  };
})
"""

CAPTCHA_JS = """
() => !!document.querySelector('form[action*="validateCaptcha"], #captchacharacters')
"""

# 撞验证码后再试几轮，以及每轮之前等多少秒。
# 数据中心 IP 上验证码是概率事件而非必然：换一套干净的浏览器上下文、隔开几十秒
# 再来一次，往往就过了。间隔必须拉开——连着重试等于直说这是脚本。
CAPTCHA_RETRIES = 3
CAPTCHA_BACKOFF = (30, 90, 180)

# navigator.webdriver = true 是最容易被查到的自动化标记，关掉它。
LAUNCH_ARGS = ["--disable-blink-features=AutomationControlled"]


class CaptchaError(RuntimeError):
    """撞上验证码。和「类目 slug 不存在」这种重试也没用的失败区分开。"""


# ----------------------------------------------------------------------------
# 解析
# ----------------------------------------------------------------------------
def parse_rank(raw):
    if not raw:
        return None
    m = re.search(r"(\d+)", raw)
    return int(m.group(1)) if m else None


def parse_rating(raw, dec):
    """
    '5つ星のうち4.3'      -> 4.3   （日文：分数在「のうち」之后）
    '4.3 out of 5 stars' -> 4.3   （英文：分数在最前）
    '4,3 von 5 Sternen'  -> 4.3   （德文：逗号小数，分数在最前）
    注意不能简单取「最后一个 <=5 的数」——英德文案的最后一个是满分 5。
    """
    if not raw:
        return None
    s = raw.replace(",", ".") if dec == "," else raw
    m = re.search(r"のうち\s*([\d.]+)", s)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            pass
    nums = re.findall(r"\d+(?:\.\d+)?", s)
    if not nums:
        return None
    first = float(nums[0])
    if 0 < first <= 5:
        return first
    return next((float(n) for n in nums if 0 < float(n) <= 5), None)


def parse_int(raw):
    if not raw:
        return None
    digits = re.sub(r"[^\d]", "", raw)
    return int(digits) if digits else None


def parse_price(raw, dec):
    """按站点小数分隔符解析。德国 '1.234,56' -> 1234.56；美国 '1,234.56' -> 1234.56"""
    if not raw:
        return None
    s = re.sub(r"[^\d.,]", "", raw)
    if not s:
        return None
    if dec == ",":
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return round(v, 2)


ASIN_RE = re.compile(r"/(?:product-reviews|dp|gp/product)/([A-Z0-9]{10})")


def parse_asin(href):
    m = ASIN_RE.search(href or "")
    return m.group(1) if m else None


def normalize(raw_rows, site_cfg):
    dec = site_cfg["dec"]
    out, seen = [], set()
    for r in raw_rows:
        rank = parse_rank(r.get("rank_raw"))
        asin = parse_asin(r.get("href"))
        if rank is None or asin is None:
            continue
        if rank in seen:          # 懒加载偶发重复节点
            continue
        seen.add(rank)
        out.append({
            "rank":    rank,
            "asin":    asin,
            "title":   r.get("title"),
            "rating":  parse_rating(r.get("rating_raw"), dec),
            "reviews": parse_int(r.get("reviews_raw")),
            "price":   parse_price(r.get("price_raw"), dec),
        })
    out.sort(key=lambda x: x["rank"])
    return out


# ----------------------------------------------------------------------------
# 抓取
# ----------------------------------------------------------------------------
def build_url(site_cfg, list_key, category, page):
    base = f"https://{site_cfg['domain']}/gp/{LISTS[list_key]['path']}/{category}/"
    return base if page == 1 else f"{base}?ie=UTF8&pg={page}"


def scroll_until_loaded(page, expected, max_rounds=30, quiet_rounds=6, verbose=True):
    """
    榜单页首屏只渲染约 30 条，其余靠滚动懒加载。
    注意：page.evaluate('window.scrollTo(0, ...)') 常常触发不了加载，
    必须用真实滚轮事件（mouse.wheel），并给页面留出请求时间。

    「留出请求时间」是字面意思：滚到底之后那一批请求要一两秒才回来，原来只等
    3 轮 × 700ms 就判定加载完了，于是每页稳定停在 30 条（该有 50 条）。宁可多等
    几轮——没到 expected 之前的「静默」大概率是还在路上，不是真的没有了。
    """
    count = lambda: page.evaluate(JS_COUNT)
    prev, quiet = count(), 0
    for _ in range(max_rounds):
        page.mouse.wheel(0, 4000)
        page.wait_for_timeout(900)
        cur = count()
        if cur >= expected:
            page.wait_for_timeout(500)
            if count() == cur:
                break
        if cur == prev:
            quiet += 1
            if quiet >= quiet_rounds:
                break
        else:
            quiet = 0
        prev = cur
    final = count()
    if verbose:
        print(f"      加载到 {final} 条", file=sys.stderr)
    return final


def scrape_one(pw_page, site_key, list_key, category, pages, delay, verbose=True):
    cfg = SITES[site_key]
    rows = []
    for p in range(1, pages + 1):
        url = build_url(cfg, list_key, category, p)
        if verbose:
            print(f"    第 {p} 页 …", file=sys.stderr)
        pw_page.goto(url, wait_until="domcontentloaded", timeout=60000)
        pw_page.wait_for_timeout(1500)

        if pw_page.evaluate(CAPTCHA_JS):
            raise CaptchaError(
                f"遇到验证码：{url}\n"
                f"  → 用 --headful 重跑，手动过一次验证码，浏览器配置会保留在 --profile 目录里。"
            )

        try:
            pw_page.wait_for_selector(ITEM_SEL, timeout=20000)
        except Exception:
            raise RuntimeError(
                f"页面没有榜单元素：{url}\n"
                f"  → 多半是类目 slug '{category}' 在 {site_key} 站不存在。"
                f"去榜单页地址栏确认真实 slug。"
            )

        scroll_until_loaded(pw_page, ITEMS_PER_PAGE, verbose=verbose)
        raw = pw_page.evaluate(JS_EXTRACT)
        rows.extend(normalize(raw, cfg))

        if p < pages:
            time.sleep(delay)

    # 去重 + 排序（跨页保险）
    dedup = {}
    for r in rows:
        dedup.setdefault(r["rank"], r)
    return [dedup[k] for k in sorted(dedup)]


def desktop_user_agent(browser):
    """
    用浏览器自己的 UA，只把 HeadlessChrome 换成 Chrome。

    不要写死 UA 字符串。Chrome 除了 UA 还会发一组 Client Hints 头
    （sec-ch-ua / sec-ch-ua-platform），它们取自真实内核版本和真实操作系统，
    Playwright 不会跟着你覆盖的 UA 一起改。原先写死的
    "Windows NT 10.0 ... Chrome/124" 跑在 Linux runner 的新内核上，两边对不上——
    这比不改还像机器人。
    """
    page = browser.new_page()
    try:
        ua = page.evaluate("() => navigator.userAgent")
    finally:
        page.close()
    return ua.replace("HeadlessChrome/", "Chrome/")


def warm_up(pw_page, cfg, verbose=True):
    """
    先走一趟首页拿到正常的 session cookie，再去榜单页。

    冷启动直接打 /gp/bestsellers/——没有 cookie、没有 referer——是很典型的机器人
    特征。首页这一跳只花一两秒，换来后续请求看起来像一次正常会话。
    """
    if verbose:
        print("    预热首页 …", file=sys.stderr)
    pw_page.goto(f"https://{cfg['domain']}/", wait_until="domcontentloaded", timeout=60000)
    pw_page.wait_for_timeout(1500)
    if pw_page.evaluate(CAPTCHA_JS):
        # 首页就被拦，榜单页不会有任何机会，直接让外层换上下文重来
        raise CaptchaError(f"首页就遇到验证码：{cfg['domain']}")


def scrape_session(pw, site_key, list_key, categories, pages, delay, headful,
                   profile_dir, verbose=True):
    """跑完整的一轮。撞验证码就抛 CaptchaError，由 scrape() 决定要不要重来。"""
    cfg = SITES[site_key]
    results = {}

    launch_kw = dict(headless=not headful, args=LAUNCH_ARGS)
    if profile_dir:
        ctx = pw.chromium.launch_persistent_context(str(profile_dir), **launch_kw)
        browser = None
    else:
        browser = pw.chromium.launch(**launch_kw)
        ctx = browser.new_context(
            locale=cfg["lang"].replace("_", "-"),
            user_agent=desktop_user_agent(browser),
            viewport={"width": 1440, "height": 900},
        )

    try:
        # 强制站点母语：必须用 cookie，?language= 参数无效。
        # i18n-prefs 同理锁定币种：Amazon 会按访问者 IP 把 JP 站价格换算成当地货币，
        # 而入库时 currency 取的是配置里的常量。不锁死的话，换个地区跑就会把美元
        # 数字写进标着 JPY 的序列里——数值差两个数量级，而且一声不吭。
        domain = "." + cfg["domain"].replace("www.", "")
        ctx.add_cookies([
            {"name": cfg["lang_cookie"], "value": cfg["lang"], "domain": domain, "path": "/"},
            {"name": "i18n-prefs", "value": cfg["currency"], "domain": domain, "path": "/"},
        ])
        page = ctx.new_page()

        warm_up(page, cfg, verbose)
        time.sleep(delay)

        for i, cat in enumerate(categories):
            if verbose:
                print(f"  [{i+1}/{len(categories)}] {site_key}/{list_key}/{cat}", file=sys.stderr)
            results[cat] = scrape_one(page, site_key, list_key, cat, pages, delay, verbose)
            if i < len(categories) - 1:
                time.sleep(delay)
    finally:
        ctx.close()
        if browser:
            browser.close()
    return results


def scrape(site_key, list_key, categories, pages, delay, headful, profile_dir,
           retries=CAPTCHA_RETRIES, verbose=True):
    """
    外层重试：每一轮都是全新的浏览器上下文（新指纹、空 cookie），中间拉开间隔。

    重试是整轮重来——抓到第三个类目才撞验证码，也从第一个重抓。定时任务一次就
    一两个类目，重抓的代价远小于一整天没有数据。
    """
    from playwright.sync_api import sync_playwright

    last_err = None
    with sync_playwright() as pw:
        for attempt in range(retries + 1):
            if attempt:
                wait = CAPTCHA_BACKOFF[min(attempt - 1, len(CAPTCHA_BACKOFF) - 1)]
                print(f"  撞到验证码，{wait}s 后换一套浏览器上下文重试"
                      f"（第 {attempt}/{retries} 次）…", file=sys.stderr)
                time.sleep(wait)
            try:
                return scrape_session(pw, site_key, list_key, categories, pages,
                                      delay, headful, profile_dir, verbose)
            except CaptchaError as e:
                last_err = e

    raise CaptchaError(
        f"重试 {retries} 次仍被验证码挡住。最后一次：{last_err}\n"
        f"  → 本地：加 --headful 手动过一次验证码，配合 --profile 保留浏览器配置。\n"
        f"  → GitHub Actions：数据中心 IP 被盯上了，只能让 runner 走住宅代理出网。"
    )


# ----------------------------------------------------------------------------
# 快照与对比
# ----------------------------------------------------------------------------
def snapshot_key(site, list_key, category):
    return f"{site}__{list_key}__{category}"


def save_snapshot(snap_dir, site, list_key, category, rows, ts):
    snap_dir.mkdir(parents=True, exist_ok=True)
    f = snap_dir / f"{snapshot_key(site, list_key, category)}__{ts:%Y%m%d-%H%M%S%f}.json"
    f.write_text(json.dumps(
        {"site": site, "list": list_key, "category": category,
         "scraped_at_utc": ts.isoformat(), "rows": rows},
        ensure_ascii=False, indent=1), encoding="utf-8")
    return f


def load_prev_snapshot(snap_dir, site, list_key, category, exclude):
    if not snap_dir.exists():
        return None
    pat = f"{snapshot_key(site, list_key, category)}__*.json"
    files = sorted(f for f in snap_dir.glob(pat) if f != exclude)
    if not files:
        return None
    return json.loads(files[-1].read_text(encoding="utf-8"))


def diff_rows(prev_rows, cur_rows):
    prev = {r["asin"]: r for r in prev_rows}
    cur = {r["asin"]: r for r in cur_rows}
    prev_ranks = {r["rank"] for r in prev_rows}
    cur_ranks = {r["rank"] for r in cur_rows}
    out = []
    for asin, c in cur.items():
        p = prev.get(asin)
        if p is None:
            out.append({**c, "status": "新入榜" if c["rank"] in prev_ranks else "基准未覆盖", "rank_delta": None, "price_delta": None,
                        "prev_rank": None, "prev_price": None})
        else:
            rd = p["rank"] - c["rank"]          # 正数 = 排名上升
            pd = None
            if c["price"] is not None and p["price"] is not None:
                pd = round(c["price"] - p["price"], 2)
            status = "排名上升" if rd > 0 else ("排名下降" if rd < 0 else "持平")
            out.append({**c, "status": status, "rank_delta": rd, "price_delta": pd,
                        "prev_rank": p["rank"], "prev_price": p["price"]})
    for asin, p in prev.items():
        if asin not in cur and p["rank"] in cur_ranks:
            out.append({"rank": None, "asin": asin, "title": p["title"],
                        "rating": p["rating"], "reviews": p["reviews"], "price": None,
                        "status": "已掉榜", "rank_delta": None, "price_delta": None,
                        "prev_rank": p["rank"], "prev_price": p["price"]})
    out.sort(key=lambda r: (r["rank"] is None, r["rank"] if r["rank"] is not None else 10**6))
    return out


# ----------------------------------------------------------------------------
# Excel 输出
# ----------------------------------------------------------------------------
def build_xlsx(path, site_key, list_key, data, diffs, ts, pages):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.comments import Comment

    cfg = SITES[site_key]
    wb = Workbook()
    wb.remove(wb.active)

    hdr_fill = PatternFill("solid", fgColor="1F3864")
    hdr_font = Font(name="Arial", bold=True, color="FFFFFF", size=10)
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    body = Font(name="Arial", size=9)

    def safe_sheet_name(s):
        s = re.sub(r"[\[\]:*?/\\]", "-", s)
        return s[:31]

    # ---- 每个类目一个 sheet ----
    for cat, rows in data.items():
        ws = wb.create_sheet(safe_sheet_name(cat))
        headers = ["排名", "ASIN", "商品标题（原文）", "评分", "评论数",
                   f"价格({cfg['currency']})", "类目", "商品链接"]
        ws.append(headers)
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=c)
            cell.fill, cell.font = hdr_fill, hdr_font
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = border

        for i, r in enumerate(rows, start=2):
            ws.cell(row=i, column=1, value=r["rank"])
            ws.cell(row=i, column=2, value=r["asin"])
            ws.cell(row=i, column=3, value=r["title"])
            ws.cell(row=i, column=4, value=r["rating"])
            ws.cell(row=i, column=5, value=r["reviews"])
            if r["price"] is not None:
                ws.cell(row=i, column=6, value=r["price"])
            else:
                pc = ws.cell(row=i, column=6)
                pc.fill = PatternFill("solid", fgColor="FFF2CC")
                pc.comment = Comment("抓取时页面未显示价格（通常为缺货或仅第三方卖家）。非抓取失败。", "amzrank")
            ws.cell(row=i, column=7, value=cat)
            link = f"https://{cfg['domain']}/dp/{r['asin']}"
            lc = ws.cell(row=i, column=8, value=link)
            lc.hyperlink = link
            lc.font = Font(name="Arial", size=9, color="0563C1", underline="single")

            for c in range(1, 9):
                cell = ws.cell(row=i, column=c)
                cell.border = border
                if c != 8:
                    cell.font = body
                if i % 2 == 0 and not (c == 6 and r["price"] is None):
                    cell.fill = PatternFill("solid", fgColor="F2F5FA")
            ws.cell(row=i, column=1).alignment = Alignment(horizontal="center")
            ws.cell(row=i, column=2).alignment = Alignment(horizontal="center")
            ws.cell(row=i, column=4).number_format = "0.0"
            ws.cell(row=i, column=5).number_format = "#,##0"
            ws.cell(row=i, column=6).number_format = cfg["fmt"]

        for c, w in {1: 6, 2: 13, 3: 78, 4: 7, 5: 10, 6: 13, 7: 20, 8: 40}.items():
            ws.column_dimensions[get_column_letter(c)].width = w
        ws.freeze_panes = "A2"
        if rows:
            ws.auto_filter.ref = f"A1:H{len(rows)+1}"
        ws.row_dimensions[1].height = 26

    # ---- 变化对比 sheet ----
    for cat, drows in (diffs or {}).items():
        ws = wb.create_sheet(safe_sheet_name(f"对比-{cat}"))
        headers = ["当前排名", "上次排名", "排名变化", "状态", "ASIN", "商品标题",
                   f"当前价({cfg['currency']})", f"上次价({cfg['currency']})", "价格变化"]
        ws.append(headers)
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=c)
            cell.fill, cell.font = hdr_fill, hdr_font
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = border

        up = Font(name="Arial", size=9, bold=True, color="107C41")
        down = Font(name="Arial", size=9, bold=True, color="C00000")
        for i, r in enumerate(drows, start=2):
            ws.cell(row=i, column=1, value=r["rank"])
            ws.cell(row=i, column=2, value=r["prev_rank"])
            ws.cell(row=i, column=3, value=r["rank_delta"])
            ws.cell(row=i, column=4, value=r["status"])
            ws.cell(row=i, column=5, value=r["asin"])
            ws.cell(row=i, column=6, value=r["title"])
            ws.cell(row=i, column=7, value=r["price"])
            ws.cell(row=i, column=8, value=r["prev_price"])
            ws.cell(row=i, column=9, value=r["price_delta"])
            for c in range(1, 10):
                cell = ws.cell(row=i, column=c)
                cell.border, cell.font = border, body
            d = r["rank_delta"]
            if d is not None and d != 0:
                ws.cell(row=i, column=3).font = up if d > 0 else down
            ws.cell(row=i, column=3).number_format = "+0;-0;0"
            for c in (7, 8):
                ws.cell(row=i, column=c).number_format = cfg["fmt"]
            ws.cell(row=i, column=9).number_format = cfg["delta_fmt"]

        for c, w in {1: 9, 2: 9, 3: 9, 4: 10, 5: 13, 6: 70, 7: 13, 8: 13, 9: 12}.items():
            ws.column_dimensions[get_column_letter(c)].width = w
        ws.freeze_panes = "A2"
        if drows:
            ws.auto_filter.ref = f"A1:I{len(drows)+1}"

    # ---- 说明 sheet ----
    s = wb.create_sheet("说明与口径")
    lbl = Font(name="Arial", bold=True, size=10)
    val = Font(name="Arial", size=10)
    s["A1"] = f"Amazon 榜单抓取结果 — {LISTS[list_key]['label']}"
    s["A1"].font = Font(name="Arial", bold=True, size=13)

    jst_off = {"jp": 9, "us": -5, "uk": 1, "de": 2}[site_key]
    meta = [
        ("站点", f"{cfg['domain']} ({site_key.upper()})"),
        ("榜单类型", LISTS[list_key]["label"]),
        ("类目", ", ".join(data.keys())),
        ("覆盖范围", f"每类目 Top {pages * ITEMS_PER_PAGE}（{pages} 页 × {ITEMS_PER_PAGE}）"),
        ("抓取时间 (UTC)", ts.strftime("%Y-%m-%d %H:%M")),
        ("抓取时间 (北京)", (ts + dt.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M")),
        ("抓取时间 (站点当地)", (ts + dt.timedelta(hours=jst_off)).strftime("%Y-%m-%d %H:%M")),
        ("标题语言", f"{cfg['lang']}（站点母语原文，非机器翻译）"),
        ("货币", cfg["currency"]),
        ("工具", "amzrank.py (Playwright)"),
    ]
    r = 3
    for k, v in meta:
        s.cell(row=r, column=1, value=k).font = lbl
        s.cell(row=r, column=2, value=v).font = val
        r += 1

    r += 1
    s.cell(row=r, column=1, value="⚠ 重要口径说明").font = Font(name="Arial", bold=True, size=10, color="C00000")
    r += 1
    for n in [
        "1. 亚马逊不公开历史存档榜。榜单每小时滚动更新，本表是抓取瞬间的实时快照。",
        "   想要「某月热销」只能靠按日定时抓取累积——用 --diff 与历史快照对比，单次抓取无法还原趋势。",
        "2. 亚马逊没有「全站总榜」。Best Sellers 永远分类目，每个 sheet 是一个类目的独立榜单。",
        "3. 排名由亚马逊自身销量算法决定，权重未公开；评论数 ≠ 销量，仅作热度参考。",
        "4. 价格为抓取瞬间展示价，含税与否、促销状态随时变动。空白单元格（浅黄底）表示当时未显示价格。",
        "5. 对比 sheet 的「排名变化」为正数表示排名上升（如 +5 = 从第10名升到第5名）。",
    ]:
        s.cell(row=r, column=1, value=n).font = val
        r += 1

    # 统计（用公式，随数据变化重算）
    r += 1
    s.cell(row=r, column=1, value="数据概览（公式实时计算）").font = lbl
    r += 1
    for cat in data.keys():
        sn = safe_sheet_name(cat)
        q = f"'{sn}'" if re.search(r"[^\w]", sn) else sn
        n = len(data[cat]) + 1
        s.cell(row=r, column=1, value=f"[{cat}] 商品数").font = val
        s.cell(row=r, column=2, value=f"=COUNTA({q}!B2:B{n})").font = val
        r += 1
        s.cell(row=r, column=1, value=f"[{cat}] 平均评分").font = val
        c = s.cell(row=r, column=2, value=f"=AVERAGE({q}!D2:D{n})"); c.font = val; c.number_format = "0.00"
        r += 1
        s.cell(row=r, column=1, value=f"[{cat}] 价格中位数").font = val
        c = s.cell(row=r, column=2, value=f"=MEDIAN({q}!F2:F{n})"); c.font = val; c.number_format = cfg["fmt"]
        r += 1
        s.cell(row=r, column=1, value=f"[{cat}] 评论数合计").font = val
        c = s.cell(row=r, column=2, value=f"=SUM({q}!E2:E{n})"); c.font = val; c.number_format = "#,##0"
        r += 1

    s.column_dimensions["A"].width = 88
    s.column_dimensions["B"].width = 42

    wb.save(path)
    return path


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(
        description="Amazon 榜单抓取工具（Best Sellers / Movers & Shakers / New Releases）",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--site", default="jp", choices=sorted(SITES), help="站点（默认 jp）")
    ap.add_argument("--category", "-c", nargs="+", default=["electronics"],
                    help="一个或多个类目 slug（默认 electronics）")
    ap.add_argument("--list", "-l", dest="list_key", default="bestsellers",
                    choices=sorted(LISTS), help="榜单类型（默认 bestsellers）")
    ap.add_argument("--pages", "-p", type=int, default=2,
                    help="抓几页，每页 50 条（默认 2 = Top 100）")
    ap.add_argument("--out", "-o", default="./amzrank_out", help="输出目录")
    ap.add_argument("--diff", action="store_true", help="与上一次快照对比，生成变化 sheet")
    ap.add_argument("--delay", type=float, default=3.0, help="页面/类目之间的间隔秒数（默认 3，别调太小）")
    ap.add_argument("--headful", action="store_true", help="显示浏览器窗口（过验证码、调试用）")
    ap.add_argument("--profile", default=None,
                    help="持久化浏览器配置目录。过一次验证码后复用，可显著降低再次触发概率")
    ap.add_argument("--retries", type=int, default=CAPTCHA_RETRIES,
                    help=f"撞验证码后重试几轮，每轮换一套新浏览器上下文（默认 {CAPTCHA_RETRIES}，0 = 不重试）")
    ap.add_argument("--csv", action="store_true", help="同时输出 CSV")
    ap.add_argument("--push", action="store_true",
                    help="抓完推送到 Supabase（需同目录 .env 配置 SUPABASE_URL / SUPABASE_SERVICE_KEY）")
    ap.add_argument("--env", default=None, help="指定 .env 路径（默认自动查找）")
    ap.add_argument("--no-xlsx", action="store_true", help="不生成 Excel（配合 --push 做纯定时同步）")
    ap.add_argument("--list-categories", action="store_true", help="打印常用类目 slug 后退出")
    args = ap.parse_args()

    if args.list_categories:
        print("常用类目 slug（各站基本通用，个别站点有差异）：\n")
        for k, v in COMMON_CATEGORIES.items():
            print(f"  {k:<18} {v}")
        print("\n抓不到时，去目标站榜单页看地址栏里 /gp/bestsellers/<这一段>/ 的真实 slug。")
        return 0

    if args.pages < 1:
        ap.error("--pages 至少为 1")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    snap_dir = out / "snapshots"
    ts = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)

    print(f"抓取 {args.site} / {LISTS[args.list_key]['label']} / {len(args.category)} 个类目 …", file=sys.stderr)
    try:
        data = scrape(args.site, args.list_key, args.category, args.pages,
                      args.delay, args.headful, args.profile, args.retries)
    except ImportError:
        print("缺少 playwright。请先执行：\n  pip install playwright openpyxl\n  playwright install chromium",
              file=sys.stderr)
        return 2
    except RuntimeError as e:
        print(f"\n抓取失败：{e}", file=sys.stderr)
        return 1

    expected = args.pages * ITEMS_PER_PAGE
    diffs = {}
    push_failed = []
    for cat, rows in data.items():
        got = len(rows)
        flag = "" if got == expected else f"  ⚠ 预期 {expected} 条"
        print(f"  {cat}: {got} 条{flag}", file=sys.stderr)

        f = save_snapshot(snap_dir, args.site, args.list_key, cat, rows, ts)
        if args.diff:
            prev = load_prev_snapshot(snap_dir, args.site, args.list_key, cat, exclude=f)
            if prev:
                diffs[cat] = diff_rows(prev["rows"], rows)
                print(f"    对比基准：{prev['scraped_at_utc'][:16]}", file=sys.stderr)
            else:
                print(f"    无历史快照，本次作为基准；下次再跑 --diff 即可看到变化", file=sys.stderr)

        if args.push:
            try:
                from supabase_push import push_snapshot
                push_snapshot(args.site, args.list_key, cat, rows, ts,
                              SITES[args.site]["currency"], env_path=args.env)
            except Exception as e:
                print(f"    ⚠ 推送失败：{e}", file=sys.stderr)
                push_failed.append(cat)

        if args.csv:
            import csv as _csv
            cf = out / f"{args.site}_{args.list_key}_{cat}_{ts:%Y%m%d-%H%M}.csv"
            with cf.open("w", newline="", encoding="utf-8-sig") as fh:
                w = _csv.DictWriter(fh, fieldnames=["rank", "asin", "title", "rating", "reviews", "price"])
                w.writeheader()
                w.writerows(rows)

    if not args.no_xlsx:
        cats = "-".join(args.category)[:40]
        xlsx = out / f"{args.site}_{args.list_key}_{cats}_{ts:%Y%m%d-%H%M}.xlsx"
        build_xlsx(xlsx, args.site, args.list_key, data, diffs, ts, args.pages)
        print(f"\n完成：{xlsx}", file=sys.stderr)
    print(f"快照：{snap_dir}", file=sys.stderr)

    if push_failed:
        print(f"\n⚠ 以下类目未能推送到 Supabase：{', '.join(push_failed)}", file=sys.stderr)
        print("  本地快照已保存，修好配置后可用 --push 重跑（同一时间点会覆盖，不会重复）", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
