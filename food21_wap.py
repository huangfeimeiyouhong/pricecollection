# -*- coding: utf-8 -*-
"""食价搜 21food WAP 版（wap.21food.cn）纯 HTTP 抓取器。

替代 beijing_scraper.js（有头 Edge + 人工验证码）方案：
WAP 版市场行情页无 JS 质询、无验证码，requests 直抓即可（闽南果蔬适配器
同源同结构，已长期稳定运行）。每市场数据不足时多翻页（/price/market/{id}-p{n}.html）。

输出 {name, avg, date, unit}，avg 为元/公斤（WAP 只有单一均价，无最高/最低价），
与 PC 版 scraper 的行结构对齐（collect.py 仅使用 name/avg/date 字段）。

页间默认间隔 10s±15%（WAP_INTERVAL_MS 可调），模拟真人翻页节奏防风控。
"""
import os
import re
import time
import random

import requests

BASE = "https://wap.21food.cn/price/market/{mid}-p{p}.html"
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 15_0 like Mac OS X) AppleWebKit/605.1.15 "
      "(KHTML, like Gecko) Version/15.0 Mobile/15E148 Safari/604.1")

_ROW = re.compile(r'dre_xr1">([^<]+)</a>', re.S)
_PRICE = re.compile(r'dre_xr3">([\d.]+)元<em>/公斤</em>')
_DATE = re.compile(r'(\d{4}-\d{2}-\d{2})')


def _get(url):
    s = requests.Session()
    s.trust_env = False  # 直连，避免本机代理干扰
    r = s.get(url, headers={"User-Agent": UA}, timeout=20)
    r.raise_for_status()
    if not r.encoding or r.encoding.lower() in ("iso-8859-1", "latin-1"):
        r.encoding = "utf-8"  # 站点未声明 charset，实际 UTF-8
    return r.text


def _interval_ms():
    return max(0, int(os.environ.get("WAP_INTERVAL_MS", "10000")))


def fetch_market(mid, max_pages=4, stop_date=None):
    """抓单市场行情。翻页直到 max_pages / 无下一页 / 页内日期全部早于 stop_date。
    同名商品去重（页序即时间倒序，保留最新）。"""
    interval = _interval_ms()
    out, seen = [], set()
    for p in range(1, max_pages + 1):
        if p > 1 and interval:
            time.sleep(interval / 1000 * random.uniform(0.85, 1.15))
        html = _get(BASE.format(mid=mid, p=p))
        rows = []
        for tr in re.findall(r"<tr.*?</tr>", html, re.S):
            nm = _ROW.search(tr)
            pr = _PRICE.search(tr)
            dt = _DATE.search(tr)
            if nm and pr:
                rows.append({"name": nm.group(1).strip(),
                             "avg": float(pr.group(1)),
                             "date": dt.group(1) if dt else "",
                             "unit": "元/公斤"})
        if not rows:
            break
        if stop_date and max((r["date"] for r in rows), default="") < stop_date:
            break  # 本页已翻过目标日期，停止
        for r in rows:
            if r["name"] not in seen:
                seen.add(r["name"])
                out.append(r)
        if re.search(r'class="disabled"[^>]*>\s*下一页', html):
            break  # 已是末页
    return out


def fetch_all(market_ids, max_pages=4, stop_date=None, between_markets=2.0):
    """顺序抓多市场，返回 {market_id: rows}。单市场失败返回空列表不中断整体。"""
    result = {}
    for i, mid in enumerate(market_ids):
        mid = str(mid)
        if i and between_markets:
            time.sleep(between_markets)
        try:
            result[mid] = fetch_market(mid, max_pages=max_pages, stop_date=stop_date)
        except Exception as e:
            result[mid] = []
            print(f"wap fetch {mid} 失败: {e}", flush=True)
    return result


if __name__ == "__main__":
    import sys
    import json
    ids = sys.argv[1:] or ["388"]
    print(json.dumps(fetch_all(ids), ensure_ascii=False, indent=1)[:2000])
