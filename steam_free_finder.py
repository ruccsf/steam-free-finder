#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Steam + Epic + GOG 限时免费游戏检索工具
=======================================
自动搜索 Steam / Epic / GOG 上当前限时免费的游戏，
获取评测数据，生成 HTML 报告。

用法: python steam_free_finder.py
输出: steam_free_games.html (自动打开)
"""

import requests
import json
import re
import time
import os
import sys
import webbrowser
from datetime import datetime, timezone, timedelta

# 修复 Windows 终端 GBK 编码问题
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# 关闭 SSL 警告（Windows 证书问题）
requests.packages.urllib3.disable_warnings()

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def log(msg):
    """友好的控制台输出"""
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")


def fetch_search_page():
    """搜索 Steam 限免游戏（specials + free price）"""
    log("正在搜索 Steam 限免游戏...")
    url = "https://store.steampowered.com/search/"
    params = {"specials": "1", "maxprice": "free", "ndl": "1"}
    r = requests.get(url, params=params, headers=HEADERS, timeout=30, verify=False)
    r.encoding = "utf-8"
    return r.text


def parse_free_games(html):
    """从搜索页面 HTML 中解析出限免游戏列表"""
    games = []

    # 匹配搜索结果中的游戏条目
    pattern = re.compile(
        r'<a[^>]*href="https://store\.steampowered\.com/app/(\d+)[^"]*"[^>]*>'
        r'.*?<span class="title">([^<]+)</span>',
        re.DOTALL,
    )
    results = pattern.findall(html)

    seen = set()
    for appid, name in results:
        if appid not in seen:
            seen.add(appid)
            games.append({"id": appid, "name": name.strip()})

    log(f"搜索到 {len(games)} 个低价/免费游戏")
    return games


def check_is_free_promotion(appid):
    """
    检查游戏是否真的是限时免费（不是永久免费）
    通过查看商店页面的折扣信息和价格数据
    """
    try:
        # 获取价格详情
        r = requests.get(
            f"https://store.steampowered.com/api/appdetails?appids={appid}&cc=cn&l=schinese",
            headers=HEADERS,
            timeout=15,
            verify=False,
        )
        data = r.json()
        app_data = data.get(appid, {})
        if not app_data.get("success"):
            return False, None

        d = app_data["data"]
        price = d.get("price_overview", {})
        is_free_flag = d.get("is_free", False)
        discount = price.get("discount_percent", 0)
        initial = price.get("initial", 0)
        name = d.get("name", "?")
        genres = [g["description"] for g in d.get("genres", [])]
        release_date = d.get("release_date", {}).get("date", "")

        # 判断是否是限时免费：
        # 条件1: discount == 100 (100% 折扣)
        # 条件2: 原价 > 0（不是永久免费）
        # 条件3: 或者 is_free 为 False 但价格原本不是 0
        if discount == 100 and initial > 0:
            return True, {
                "name": name,
                "original_price": initial / 100,
                "currency": price.get("currency", "CNY"),
                "genres": genres[:3],
                "release_date": release_date,
            }

        return False, None

    except Exception as e:
        log(f"  [{appid}] 检查异常: {e}")
        return False, None


def get_reviews(appid):
    """获取游戏的评测数据"""
    try:
        r = requests.get(
            f"https://store.steampowered.com/appreviews/{appid}?json=1"
            f"&language=all&num_per_page=0&filter=summary",
            headers=HEADERS,
            timeout=15,
            verify=False,
        )
        data = r.json()
        if data.get("success") == 1 and data.get("query_summary"):
            qs = data["query_summary"]
            total = qs.get("total_reviews", 0)
            pos = qs.get("total_positive", 0)
            neg = qs.get("total_negative", 0)
            desc = qs.get("review_score_desc", "N/A")
            pct = round(pos / total * 100) if total > 0 else 0
            return {
                "total": total,
                "positive": pos,
                "negative": neg,
                "score_desc": desc,
                "score_pct": pct,
            }
        return None
    except Exception as e:
        log(f"  Reviews error [{appid}]: {e}")
        return None


def collect_free_games():
    """
    主流程：搜索 → 筛选 → 评分 → 排序
    """
    html = fetch_search_page()
    candidates = parse_free_games(html)

    limited_free = []
    for g in candidates:
        log(f"  检查 [{g['id']}] {g['name']} ...")
        is_free, info = check_is_free_promotion(g["id"])
        if is_free and info:
            # 获取评测
            rev = get_reviews(g["id"])
            if rev:
                info.update(rev)
            else:
                info.update({"total": 0, "score_pct": 0, "score_desc": "N/A"})

            info["id"] = g["id"]
            limited_free.append(info)
            log(f"    ✅ 限时免费! 原价 ¥{info['original_price']:.0f}")
        else:
            log(f"    ❌ 不是限免或已结束")
        time.sleep(0.5)  # 防止触发 Steam 频率限制

    # 过滤：多半好评以上 (>= 70%)
    filtered = [g for g in limited_free if g["score_pct"] >= 70]

    # 按评测数降序排列
    filtered.sort(key=lambda x: x["total"], reverse=True)

    return filtered, limited_free


# ═══════════════════════════════════════════════
# HTML 生成
# ═══════════════════════════════════════════════

def rating_color(pct):
    if pct >= 95:
        return "#27ae60"  # 好评如潮
    elif pct >= 80:
        return "#2ecc71"  # 特别好评
    elif pct >= 70:
        return "#3498db"  # 多半好评
    else:
        return "#e74c3c"  # 差评


def rating_label(pct, desc):
    if pct >= 95:
        return "好评如潮"
    elif pct >= 80:
        return "特别好评"
    elif pct >= 70:
        return "多半好评"
    elif pct >= 40:
        return "褒贬不一"
    else:
        return "差评"


def generate_html(steam_games, steam_all, epic_games=None, epic_failed=False, gog_games=None, gog_failed=False):
    """Generate combined Steam + Epic + GOG HTML report"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    
    # Steam cards
    steam_cards = ""
    for i, g in enumerate(steam_games, 1):
        color = rating_color(g["score_pct"])
        label = rating_label(g["score_pct"], g.get("score_desc", ""))
        genres = ", ".join(g.get("genres", []))
        rev = f"{g['total']:,}" if g["total"] >= 1000 else str(g["total"])
        steam_cards += f"""<div class="card"><div class="rn">#{i}</div><div class="body"><div class="hd"><span class="stm">Steam</span><h2>{g['name']}</h2><div class="pr">Y{g['original_price']:.0f} <b>FREE</b></div></div><div class="mt">{genres}</div><div class="sr"><div class="rt"><span class="rb" style="background:{color}">{label}</span><div class="rbw"><div class="rbf" style="width:{g['score_pct']}%"></div></div><span>{g['score_pct']}%</span></div><span class="rev">{rev} reviews</span><a class="btn" href="https://store.steampowered.com/app/{g['id']}/"target="_blank">Store</a></div></div></div>"""
    
    # Epic cards
    epic_cards = ""
    if epic_failed:
        epic_cards = '<div class="na"><p>Epic API unavailable (network blocked)</p></div>'
    elif epic_games:
        for g in epic_games:
            gn = ", ".join(g.get("genres", []))
            en = "Ends: " + g.get("end_date", "") if g.get("end_date") else ""
            epic_cards += f"""<div class="card"><div class="rn">#</div><div class="body"><div class="hd"><span class="epc">Epic</span><h2>{g['name']}</h2><div class="pr">Y{g['original_price']:.0f} <b>FREE</b></div></div><div class="mt">{gn} | {g.get('developer','')}</div><div class="sr"><span class="rb" style="background:#8b949e">No rating</span><span>{en}</span><a class="btn eb" href="{g['url']}"target="_blank">Store</a></div></div></div>"""
    else:
        epic_cards = '<div class="na"><p>No Epic free games right now</p></div>'

    # GOG cards
    gog_cards = ""
    if gog_failed:
        gog_cards = '<div class="na"><p>GOG API unavailable (network blocked)</p></div>'
    elif gog_games:
        for g in gog_games:
            en = "Ends: " + g.get("end_date", "") if g.get("end_date") else ""
            # 价格单位提示（GamerPower 返回 USD）
            price_str = f"${g['original_price']:.0f}" if g["original_price"] > 0 else "Free"
            gog_cards += f"""<div class="card"><div class="rn">#</div><div class="body"><div class="hd"><span class="gog">GOG</span><h2>{g['name']}</h2><div class="pr">{price_str} <b>FREE</b></div></div><div class="mt">{g.get('description','')[:100]}</div><div class="sr"><span class="rb" style="background:#8b949e">No rating</span><span>{en}</span><a class="btn gb" href="{g['url']}"target="_blank">Claim</a></div></div></div>"""
    else:
        gog_cards = '<div class="na"><p>No GOG free games right now</p></div>'
    
    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>Steam &amp; Epic &amp; GOG Free Games</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;}}
body{{background:#0d1117;color:#c9d1d9;min-height:100vh;line-height:1.6;}}
.ct{{max-width:920px;margin:0 auto;padding:40px 20px 80px;}}
hdr{{text-align:center;padding:40px 0 30px;border-bottom:1px solid #21262d;margin-bottom:36px;}}
h1{{font-size:28px;font-weight:700;color:#f0f6fc;margin-bottom:8px;}}
.sub{{color:#8b949e;font-size:14px;margin-top:8px;}}
.sb{{display:flex;gap:16px;justify-content:center;margin:20px 0;flex-wrap:wrap;}}
.si{{background:#161b22;border:1px solid #21262d;border-radius:8px;padding:12px 24px;text-align:center;min-width:120px;}}
.si .n{{font-size:24px;font-weight:700;color:#58a6ff;}}
.si .l{{font-size:12px;color:#8b949e;margin-top:2px;}}
.ps{{margin:32px 0 16px;}}
.ptl{{font-size:20px;font-weight:700;color:#f0f6fc;padding-bottom:12px;border-bottom:1px solid #21262d;display:flex;align-items:center;gap:10px;}}
.card{{background:#161b22;border:1px solid #21262d;border-radius:12px;padding:20px 24px;margin-bottom:16px;display:flex;gap:18px;transition:border-color 0.2s;}}
.card:hover{{border-color:#30363d;box-shadow:0 4px 16px rgba(0,0,0,0.3);}}
.rn{{font-size:20px;font-weight:800;color:#58a6ff;background:#0d1117;border:1px solid #21262d;border-radius:8px;width:44px;height:44px;display:flex;align-items:center;justify-content:center;flex-shrink:0;}}
.body{{flex:1;min-width:0;}}
.hd{{display:flex;align-items:center;gap:10px;margin-bottom:6px;flex-wrap:wrap;}}
.stm,.epc{{font-size:11px;padding:1px 8px;border-radius:4px;font-weight:600;flex-shrink:0;}}
.stm{{background:#66c0f420;color:#66c0f4;border:1px solid #66c0f440;}}
.epc{{background:#ffffff10;color:#fff;border:1px solid #ffffff30;}}
.gog{{background:#8c6ff020;color:#bd93f9;border:1px solid #bd93f940;}}
h2{{font-size:18px;font-weight:600;color:#f0f6fc;}}
.pr{{font-size:14px;color:#8b949e;margin-left:auto;white-space:nowrap;}}
.pr b{{color:#3fb950;}}
.mt{{font-size:13px;color:#8b949e;margin-bottom:14px;}}
.sr{{display:flex;align-items:center;gap:20px;flex-wrap:wrap;}}
.rt{{display:flex;align-items:center;gap:10px;}}
.rb{{padding:2px 10px;border-radius:4px;font-size:12px;font-weight:600;color:#fff;white-space:nowrap;}}
.rbw{{width:80px;height:6px;background:#21262d;border-radius:3px;overflow:hidden;}}
.rbw .rbf{{height:100%;border-radius:3px;background:#2ecc71;}}
.rev{{font-size:13px;color:#f0f6fc;}}
.btn{{padding:8px 18px;background:#1f6feb;color:#fff;border-radius:6px;text-decoration:none;font-size:13px;font-weight:500;margin-left:auto;transition:background 0.2s;}}
.btn:hover{{background:#388bfd;}}
.eb{{background:#333;}}
.eb:hover{{background:#555;}}
.gb{{background:#5a3e8e;}}
.gb:hover{{background:#7c5cbf;}}
.na{{text-align:center;padding:60px 20px;color:#8b949e;}}
.ft{{text-align:center;padding:40px 0 20px;color:#484f58;font-size:12px;}}
.ft a{{color:#58a6ff;text-decoration:none;}}
@media(max-width:640px){{.ct{{padding:20px 12px 60px;}}.card{{flex-direction:column;padding:16px;}}.rn{{display:none;}}.sr{{flex-direction:column;align-items:flex-start;}}.btn{{margin-left:0;align-self:stretch;text-align:center;}}}}
</style>
</head>
<body>
<div class="ct">

<hdr>
<h1>Steam &amp; Epic &amp; GOG Free Games</h1>
<div class="sub">Scanned: {now}</div>
<div class="sb">
<div class="si"><div class="n">{len(steam_games)}</div><div class="l">Steam Free</div></div>
<div class="si"><div class="n">{len(epic_games or [])}</div><div class="l">Epic Free</div></div>
<div class="si"><div class="n">{len(gog_games or [])}</div><div class="l">GOG Free</div></div>
</div>
</hdr>

<div class="ps"><div class="ptl"><span class="stm">Steam</span> Free Games</div></div>
{steam_cards}

<div class="ps"><div class="ptl"><span class="epc">Epic</span> Free Games</div></div>
{epic_cards}

<div class="ps"><div class="ptl"><span class="gog">GOG</span> Free Games</div></div>
{gog_cards}

<div class="ft"><p>Powered by Steam &amp; Epic Games &amp; GamerPower API</p></div>
</div>
</body>
</html>"""
    return html


def fetch_epic_free_games():
    log("Fetching Epic free games...")
    url = "https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions"
    params = {"locale": "zh-CN", "country": "CN"}
    try:
        r = requests.get(url, params=params, headers=HEADERS, timeout=15, verify=False)
        data = r.json()
        elements = data["data"]["Catalog"]["searchStore"]["elements"]
    except Exception as e:
        log(f"Epic API failed: {e}")
        return [], True
    games = []
    for elem in elements:
        title = elem.get("title","")
        promo = elem.get("promotions") or {}
        cur = promo.get("promotionalOffers",[])
        if not cur: continue
        free = False
        end = ""
        for os in cur:
            for o in os.get("promotionalOffers",[]):
                # Epic API returns 0 for 100%-off (free) games; also tolerate -99/-100
                discount_pct = o.get("discountSetting",{}).get("discountPercentage",0)
                if discount_pct == 0 or discount_pct <= -99:
                    free = True
                    end = o.get("endDate","")[:10]
                    break
            if free: break
        if not free: continue
        pi = elem.get("price",{}).get("totalPrice",{})
        if pi.get("originalPrice",0) <= 0 or pi.get("discountPrice",-1) != 0: continue
        # 从 offerMappings 获取正确的 productHome pageSlug（urlSlug 缺少 hash 后缀会 404）
        slug = None
        for m in elem.get("offerMappings",[]) or []:
            if m.get("pageType") == "productHome":
                slug = m.get("pageSlug")
                break
        if not slug:
            slug = elem.get("productSlug") or elem.get("urlSlug")
        if not slug: continue
        games.append({"id":elem.get("id",""),"name":title,"url":f"https://store.epicgames.com/zh-CN/p/{slug}","original_price":pi["originalPrice"]/100,"end_date":end,"source":"epic","developer":elem.get("developer","") or elem.get("publisher",""),"genres":[]})
    log(f"Epic free games: {len(games)}")
    return games, False


def fetch_gog_free_games():
    """通过 GamerPower API 获取 GOG 限时免费游戏（GOG 无直接 giveaway API）"""
    log("Fetching GOG free games (via GamerPower)...")
    url = "https://www.gamerpower.com/api/giveaways"
    params = {"platform": "gog"}
    try:
        r = requests.get(url, params=params, headers=HEADERS, timeout=15)
        # GamerPower returns 200 when there are giveaways, 201 when empty
        if r.status_code not in (200, 201):
            log(f"GamerPower API error (HTTP {r.status_code})")
            return [], True
        giveaways = r.json() if r.status_code == 200 else []
    except Exception as e:
        log(f"GamerPower API failed: {e}")
        return [], True

    games = []
    for g in giveaways:
        title = g.get("title", "")
        # 过滤：只保留平台明确包含 GOG 的赠送
        platforms = g.get("platforms", "")
        if "gog" not in platforms.lower():
            continue
        # 解析原价（GamerPower 返回 USD 格式如 "$9.99" 或 "N/A"）
        worth = g.get("worth", "N/A")
        try:
            original_price = float(worth.replace("$", "").replace(",", ""))
        except (ValueError, AttributeError):
            original_price = 0
        # 优先使用 open_giveaway_url（跳转到实际领取页）
        link = g.get("open_giveaway_url") or g.get("gamerpower_url", "")
        end_date = g.get("end_date", "")[:10] if g.get("end_date") else ""
        games.append({
            "id": str(g.get("id", "")),
            "name": title,
            "url": link,
            "original_price": original_price,
            "end_date": end_date,
            "source": "gog",
            "developer": "",
            "genres": [],
            "description": g.get("description", ""),
        })
    log(f"GOG free games: {len(games)}")
    return games, False


def main():
    print("=" * 56)
    print("  Steam + Epic + GOG 限时免费游戏检索工具")
    print("=" * 56)
    print()

    # Steam 检索
    try:
        steam_free, steam_all = collect_free_games()
    except requests.exceptions.SSLError:
        log("SSL 证书错误，正在重试...")
        steam_free, steam_all = collect_free_games()
    
    # Epic 检索
    epic_free, epic_failed = fetch_epic_free_games()

    # GOG 检索 (via GamerPower)
    gog_free, gog_failed = fetch_gog_free_games()

    print()
    if steam_free:
        log(f"Steam 符合条件（好评≥70%）的限免游戏: {len(steam_free)} 款")
        for i, g in enumerate(steam_free, 1):
            print(f"  {i}. [{g['id']}] {g['name']}")
            print(f"     原价 ¥{g['original_price']:.0f} → 免费领")
            print(f"     好评率 {g['score_pct']}% · {g['total']} 条评测")
            print()
    else:
        log("Steam 当前没有符合条件的限免游戏活动")
    
    if epic_free:
        log(f"Epic 当前限免游戏: {len(epic_free)} 款")
        for i, g in enumerate(epic_free, 1):
            print(f"  {i}. {g['name']}")
            print(f"     原价 ¥{g['original_price']:.0f} → 免费领")
            if g['end_date']:
                print(f"     截止: {g['end_date']}")
            print()

    if gog_free:
        log(f"GOG 当前限免游戏: {len(gog_free)} 款")
        for i, g in enumerate(gog_free, 1):
            print(f"  {i}. {g['name']}")
            print(f"     原价 ${g['original_price']:.0f} → 免费领" if g["original_price"] > 0 else f"     免费领")
            if g['end_date']:
                print(f"     截止: {g['end_date']}")
            print()

    # 生成 HTML
    html_content = generate_html(steam_free, steam_all, epic_free, epic_failed, gog_free, gog_failed)
    output_path = os.path.join(SCRIPT_DIR, "steam_free_games.html")
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    log(f"HTML 报告已生成: {output_path}")

    # 自动在浏览器中打开
    try:
        webbrowser.open(f"file://{output_path}")
        log("已在浏览器中打开报告 🎉")
    except Exception:
        log(f"请手动打开: {output_path}")


if __name__ == "__main__":
    main()
