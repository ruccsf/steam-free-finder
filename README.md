# Steam + Epic + GOG Free Games Finder

自动搜索 Steam / Epic / GOG 上当前限时免费的游戏，生成 HTML 报告。

## 功能

- **Steam** — 搜索限时免费游戏（100% 折扣），获取好评率和评测数，过滤好评 ≥ 70% 的游戏
- **Epic** — 检测 Epic 商城当期限免游戏，显示原价和截止日期
- **GOG** — 通过 [GamerPower API](https://www.gamerpower.com/api-read) 获取 GOG 限时赠送活动
- 生成深色主题 HTML 报告，自动在浏览器中打开

## 环境要求

- Python 3.8+
- 网络能访问 Steam / Epic / GamerPower API

## 安装

```bash
pip install -r requirements.txt
```

## 使用

```bash
python steam_free_finder.py
```

运行后自动生成 `steam_free_games.html` 并在浏览器中打开。

## 各平台检测机制

| 平台 | 数据来源 | 检测方式 |
|------|---------|---------|
| Steam | 官方 Store + API | 搜索 `specials=1&maxprice=free`，逐条核实 `discount_percent==100` 且 `original_price>0` |
| Epic | 官方 `freeGamesPromotions` API | 读取 `promotionalOffers`，检查 `discountPercentage==0` 且 `discountPrice==0` |
| GOG | GamerPower 聚合 API | 过滤 `platform=gog` 的赠送活动 |

## 截图

![screenshot](screenshot.png)

## License

MIT
