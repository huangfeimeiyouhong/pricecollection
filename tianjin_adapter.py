# -*- coding: utf-8 -*-
"""天津 6 大农批市场价格适配器（数据源：食价搜 21food.cn）。

默认走 WAP 通道（food21_wap.py，纯 HTTP 免浏览器免验证码）；
设 FOOD21_MODE=browser 可回退旧的 beijing_scraper.js 有头浏览器方案。
输出 {market_id: [ {name,avg,date,unit}, ... ]}。
"""
import os
import json
import subprocess

import food21_wap

ROOT = os.path.dirname(__file__)

SCRAPER = os.path.join(ROOT, "beijing_scraper.js")

# 天津 6 大市场（id 取自 price.21food.cn/market/tianjin/ 列表）
MARKETS = [
    ("388", "天津武清大沙河批发市场"),
    ("865", "天津何庄子农产品批发市场"),
    ("1029", "天津碧城农产品批发市场"),
    ("1030", "天津韩家墅海吉星农产品物流有限公司"),
    ("1031", "天津市红旗农贸综合批发市场有限公司"),
    ("1190", "天津市金钟河蔬菜贸易中心"),
]

_cache = None


def _fetch_via_browser(ids):
    from node_path import NODE, NODE_PATH
    env = dict(os.environ, NODE_PATH=NODE_PATH,
               FOOD_MAX_PAGES=os.environ.get("FOOD_MAX_PAGES", "2"),
               BJ_MAX_PAGES=os.environ.get("BJ_MAX_PAGES", "2"))
    out = subprocess.run([NODE, SCRAPER, *ids], capture_output=True, text=True,
                         env=env, timeout=1200)
    if out.returncode != 0:
        raise RuntimeError("天津抓取失败: " + (out.stderr or "")[:500])
    return json.loads(out.stdout)


def fetch_all(refresh=False):
    """抓取全部 6 个市场，返回 {market_id: rows}。进程内缓存避免重复抓取。"""
    global _cache
    if not refresh and _cache is not None:
        return _cache
    ids = [m[0] for m in MARKETS]
    if os.environ.get("FOOD21_MODE", "wap") == "browser":
        _cache = _fetch_via_browser(ids)
    else:
        _cache = food21_wap.fetch_all(
            ids, max_pages=int(os.environ.get("FOOD_MAX_PAGES", "4")))
    return _cache


def invalidate_cache():
    global _cache
    _cache = None


def fetch_market(market_id, refresh=False):
    return fetch_all(refresh).get(str(market_id), [])
