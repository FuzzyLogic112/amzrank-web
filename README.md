# AMZRank · Amazon 榜单快照与排名追踪

[打开三日排名演示](https://fuzzylogic112.github.io/amzrank-web/demo.html) · [本地运行](#快速开始) · [采集代码](scraper/amzrank.py)

**收纳包从第 21 名升到第 13 名，值得跟进吗？** 在虚构演示中切换到第一天，会发现它仍低于起点。公开演示独立运行，无需账号。原在线数据库实例暂停。

## 项目范围

Amazon 美/日/德/英公开榜单的快照与排名变动工具。Playwright 采集 Best Sellers / Movers & Shakers / New Releases，保存 JSON 快照、生成 Excel，并可推送到使用者自有 Supabase 查看趋势。

只处理公开榜单页。使用时须遵守 Amazon 服务条款、robots.txt、频率限制和当地法律；遇到登录、验证码、访问限制或条款不允许时应停止自动访问，不得绕过限制。榜单是时点快照，不保证完整性、持续可用性或选品结果。

## 它解决什么

单日榜单难以区分持续爬升和短期波动。本工具保存连续快照并比较排名变化，供人工复核；它可以由使用者自行定时运行。仓库内 `daily-scrape.yml` 为实验性定时 workflow：UTC 01:00 触发、默认只跑日本站 electronics 2 页，不是四站全量；GitHub Actions 数据中心 IP 可能被 Amazon 验证码或访问策略拦截。workflow 存在不等于每次运行成功，也不构成每日更新承诺。

## 链路

```text
Playwright 采集公开榜单 -> JSON 快照 + Excel -> Supabase（可选） -> 网页看板
      amzrank.py              amzrank_out/       supabase_push.py      index.html
```

## 能力

| | |
|---|---|
| 多站点 | 美国、日本、德国、英国 |
| 三种榜单 | Best Sellers、Movers & Shakers、New Releases |
| 多类目 | 多个类目输出到同一 Excel 的多个 sheet |
| 历史快照 | 保存 JSON；`--diff` 与上次快照比较排名变动 |
| Excel | openpyxl 生成带表头样式的报表 |
| Windows | `scraper/` 下提供装环境、运行一次和设置定时的 `.bat` 脚本 |

## 快速开始

```bash
cd scraper
pip install -r requirements.txt
playwright install chromium
```

```bash
python amzrank.py --site jp --category electronics
python amzrank.py --site jp --category electronics kitchen beauty
python amzrank.py --site us --category electronics --list movers --diff
python amzrank.py --site de --category electronics --pages 1
python amzrank.py --list-categories
```

运行前请先确认目标页面、频率和当前条款允许该访问方式。

## 推到 Supabase（可选）

看板需自建：使用者要准备自己的 Supabase 项目、表结构、RLS 与登录账号。作者的公开实例当前暂停，不提供数据库演示账号；本地快照和 Excel 输出不依赖 Supabase。

```bash
cd scraper
cp .env.example .env    # 填入自己的值
python supabase_push.py
```

> **密钥警告：** `SUPABASE_SERVICE_KEY` 是绕过 RLS 的 service_role 密钥，只能放在本机 `.env`，绝不能写进前端或提交到仓库。前端可公开密钥仍须依赖正确配置的 RLS；使用前请确认自己的表已开启并正确设置 RLS。

## 演示数据

`gen_fake_august.py` 用于生成虚构历史快照，以在真实快照不足时检查趋势图效果。

- 历史样本规则：`scraped_at` 早于 2026-09-01 的快照为虚构数据。
- 插入记录：`amzrank_out/synthetic_snapshots.json`。
- 清除脚本：`python remove_synthetic_data.py`。
- 看板的站点、快照与商品历史查询均排除 2026-09-01 00:00 UTC 前的历史虚构样本。日期过滤无法识别其他时间的虚构记录，发布前仍须核对来源。独立演示不读取数据库。

## 目录

```text
.
├── index.html
└── scraper/
    ├── amzrank.py
    ├── supabase_push.py
    ├── gen_fake_august.py
    ├── remove_synthetic_data.py
    ├── requirements.txt
    ├── .env.example
    └── *.bat
```

## 合规与限制

本项目仅供学习与研究。Amazon 页面结构、条款和访问策略可能变化，采集可能失败或数据不完整。使用者须自行控制频率、遵守条款与法律，并在登录、验证码或访问限制出现时停止；本项目不提供绕过限制的方法。所有选品和平台动作都须人工审核。

## License

MIT，见 [`LICENSE`](LICENSE)。

---
[查看跨境电商项目集](https://github.com/FuzzyLogic112) · [体验运营工作台](https://fuzzylogic112.github.io/xborder-workbench-demo/)
