# amzrank

Amazon 榜单抓取 + 趋势看板。抓 Best Sellers / Movers & Shakers / New Releases，存快照、算排名变动、出 Excel，再推到 Supabase 用网页看趋势。

**在线看板：** https://fuzzylogic112.github.io/amzrank-web/

---

## 它解决什么

做跨境选品时，光看某天的榜单没用——**有价值的是排名怎么变的**。今天冲进 Top 20 的品，是持续爬升还是昙花一现，只有连续快照才看得出来。

所以这个工具的重点不是"抓一次"，而是**每天抓、存快照、自动对比**。

## 链路

```
Playwright 抓榜单  →  JSON 快照 + Excel  →  Supabase  →  网页看板
   amzrank.py         amzrank_out/      supabase_push.py   index.html
```

## 能力

| | |
|---|---|
| **多站点** | 美国 · 日本 · 德国 · 英国（各站语言 cookie 不同，已分别处理） |
| **三种榜单** | Best Sellers（畅销） · Movers & Shakers（飙升） · New Releases（新品） |
| **多类目批量** | 一次抓多个类目，输出到同一个 Excel 的多个 sheet |
| **历史快照** | 每次抓取存一份 JSON，`--diff` 自动与上次对比出排名变动 |
| **Excel 输出** | openpyxl 生成带表头样式的报表 |
| **Windows 一键** | 三个 `.bat`：装环境 / 抓一次 / 设置每天定时抓 |

## 快速开始

```bash
cd scraper
pip install -r requirements.txt
playwright install chromium
```

```bash
# 日本站 家電＆カメラ Top 100
python amzrank.py --site jp --category electronics

# 一次抓多个类目
python amzrank.py --site jp --category electronics kitchen beauty

# 抓飙升榜，并与上次快照对比
python amzrank.py --site us --category electronics --list movers --diff

# 只抓第 1 页（Top 50）
python amzrank.py --site de --category electronics --pages 1

# 看有哪些常用类目 slug
python amzrank.py --list-categories
```

**Windows 用户**可以直接双击 `scraper/` 下的三个 bat，不用碰命令行。

## 推到 Supabase（可选）

看板的数据源。不需要看板的话可以跳过，抓取和 Excel 输出不依赖它。

```bash
cd scraper
cp .env.example .env    # 然后填入自己的值
python supabase_push.py
```

> ### ⚠️ 关于 `SUPABASE_SERVICE_KEY`
>
> 这是 **service_role** 密钥，**绕过 RLS（行级安全）**，是整个项目里权限最高的东西。
>
> **只能放在本机的 `.env` 里。** 绝不能写进前端代码，绝不能提交到仓库。`.gitignore` 已经挡了 `.env`，但请自己再确认一次。
>
> 前端 `index.html` 里用的是 `sb_publishable_` 开头的**可公开密钥**，那个是设计上就要暴露在浏览器里的，靠 RLS 保护——**所以务必确认你的 Supabase 表开了 RLS**，否则任何人拿到那个 key 就能读你的库。

## 演示数据

`gen_fake_august.py` 会生成一批**虚构的历史快照**推到 Supabase，用途是在真实数据还没攒够时先把趋势图跑起来看看效果。

- 标记方式：`scraped_at` 早于 2026-09-01 的都是虚构的（真实抓取从那天才开始）
- 插入的 snapshot id 记在 `amzrank_out/synthetic_snapshots.json`
- 一键清除：`python remove_synthetic_data.py`

**别把虚构数据当真实结论用。**

## 目录

```
.
├── index.html                  # 看板前端（GitHub Pages 入口）
└── scraper/
    ├── amzrank.py              # 抓取主程序
    ├── supabase_push.py        # 推送到 Supabase（只用标准库）
    ├── gen_fake_august.py      # 生成演示用虚构数据
    ├── remove_synthetic_data.py# 清除虚构数据
    ├── requirements.txt
    ├── .env.example
    └── *.bat                   # Windows 一键脚本
```

## 合规提醒

抓取行为受 Amazon 服务条款约束，各地法规也不同。**本项目仅供学习与研究**，请自行控制抓取频率、遵守 robots.txt 与当地法律。因使用本工具产生的后果由使用者自负。

## License

MIT
