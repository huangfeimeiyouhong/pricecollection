# -*- coding: utf-8 -*-
"""补齐长沙两个市场「过去 N 天」的历史报价，按报价日期归档成每日快照。

21food 市场页按日期倒序分页：前几页可直接用普通 HTTP 读取，更深的页会返回
JS 验证挑战（202）。本脚本逐页读取到首个非 200 页为止，不启动浏览器、
不触发验证码，把读到的每条报价按日期拆分到 data/changsha/<日期>.json。

用法:
  python3 update_changsha_history.py
  CHANGSHA_HISTORY_DAYS=5 CHANGSHA_HISTORY_PAGES=12 python3 update_changsha_history.py
默认过去 5 天（含今天）。
"""
import os
import re
import datetime
import requests
from collections import defaultdict, Counter

import collect

CITY = "changsha"
DAYS = int(os.environ.get("CHANGSHA_HISTORY_DAYS", "5"))
MAX_PAGES = int(os.environ.get("CHANGSHA_HISTORY_PAGES", "12"))
MID2PID = {"1067": "C1", "172": "C2"}
PID2NAME = {"C1": "长沙马王堆", "C2": "长沙红星大市场"}
BASE = "https://price.21food.cn/market/"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120 Safari/537.36")


def make_session():
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
              "all_proxy", "ALL_PROXY"):
        os.environ.pop(k, None)
    s = requests.Session()
    s.trust_env = False
    s.headers.update({"User-Agent": UA})
    return s


def fetch_market_rows(session, mid):
    """逐页读取某市场的报价行 [{name, avg, date}]，遇到验证页即停。"""
    rows = []
    for p in range(1, MAX_PAGES + 1):
        url = f"{BASE}{mid}.html" if p == 1 else f"{BASE}{mid}-p{p}.html"
        try:
            resp = session.get(url, timeout=25)
        except Exception as e:
            print(f"  {mid} 第{p}页请求失败: {e}", flush=True)
            break
        if resp.status_code != 200:
            print(f"  {mid} 第{p}页返回 {resp.status_code}（验证挑战/无更多页），停止翻页", flush=True)
            break
        page_rows = []
        for li in re.findall(r"<li[^>]*>(.*?)</li>", resp.text, re.S):
            m = re.search(r'class="opu_l4"[^>]*>\s*([^<]+?)\s*</a>', li)
            if not m:
                continue
            prices = [float(x) for x in re.findall(r"([\d.]+)\s*元/公斤", li)]
            d = re.search(r"\d{4}-\d{2}-\d{2}", li)
            if not prices or not d:
                continue
            avg = prices[2] if len(prices) >= 3 else prices[0]
            page_rows.append({"name": m.group(1).strip(), "avg": avg, "date": d.group(0)})
        if not page_rows:
            print(f"  {mid} 第{p}页无报价行，停止翻页", flush=True)
            break
        rows.extend(page_rows)
        dates = Counter(x["date"] for x in page_rows)
        print(f"  {mid} 第{p}页 {len(page_rows)} 条，日期分布 {dict(dates)}", flush=True)
    return rows


def rows_from_snap_for_pid(snap, pid):
    """从已有快照还原某平台行，避免重复归档时丢失历史。"""
    out = []
    if not snap:
        return out
    for item in snap.get("canonical", []):
        for pr in item.get("prices", []):
            if pr.get("pid") == pid:
                out.append({
                    "name": item.get("name", ""),
                    "price_jin": pr.get("price"),
                    "spec": pr.get("spec", ""),
                    "time": pr.get("time", ""),
                    "raw_kg": pr.get("kg"),
                    "cat1": item.get("cat1", "其他"),
                    "cat2": item.get("cat2", "—"),
                })
    return out


def scraped_to_rows(rows):
    """抓取行 -> 标准行（元/公斤 -> 元/斤）。"""
    out = []
    for r in rows:
        out.append({
            "name": r["name"],
            "price_jin": round(float(r["avg"]) / 2, 2),
            "spec": "斤",
            "time": r["date"] + " 报价",
            "raw_kg": round(float(r["avg"]), 2),
            "cat1": collect.classify_bj(r["name"]),
            "cat2": "—",
        })
    return out


def main():
    today = datetime.date.today()
    targets = [(today - datetime.timedelta(days=i)).isoformat() for i in range(DAYS)]
    target_set = set(targets)
    print(f"=== 长沙历史采集：目标日期 {targets[-1]} ~ {targets[0]}（{DAYS} 天）===", flush=True)

    session = make_session()
    res = {}
    for mid in MID2PID:
        print(f"抓取市场 {mid}…", flush=True)
        res[mid] = fetch_market_rows(session, mid)

    byday = defaultdict(lambda: {"C1": [], "C2": []})
    all_dates = Counter()
    for mid, pid in MID2PID.items():
        seen = set()
        for r in scraped_to_rows(res.get(mid, [])):
            d = r["time"].split(" ")[0]
            all_dates[d] += 1
            if d not in target_set:
                continue
            # 同一商品在不同日期是独立报价，日期必须参与去重键
            key = (pid, r["name"], d)
            if key in seen:
                continue
            seen.add(key)
            byday[d][pid].append(r)

    print("站点抓到的报价日期分布:", dict(sorted(all_dates.items(), reverse=True)), flush=True)

    saved = []
    for d in targets:
        rows_by_pid = {"C1": [], "C2": []}
        source = {}
        for pid in ("C1", "C2"):
            existing = collect.load_snapshot(CITY, d)
            hist = rows_from_snap_for_pid(existing, pid)
            names = {r["name"] for r in byday[d][pid]}
            merged = byday[d][pid] + [r for r in hist if r["name"] not in names]
            rows_by_pid[pid] = merged
            source[pid] = {"name": PID2NAME[pid], "ok": bool(merged),
                           "count": len(merged)}
        if not any(rows_by_pid.values()):
            print(f"{d}: 站点与本地均无该日报价，跳过", flush=True)
            continue
        snap = collect.build_snapshot(CITY, rows_by_pid, d, source)
        snap["_msg"] = (f"历史归档 {d}: " + "、".join(
            f"{v['name']}({v['count']}条)" for v in source.values()))
        collect.save_snapshot(CITY, d, snap)
        can = Counter()
        for item in snap.get("canonical", []):
            for pr in item.get("prices", []):
                can[pr.get("pid")] += 1
        print(f"{d}: C1={can.get('C1', 0)} C2={can.get('C2', 0)} "
              f"canonical={len(snap['canonical'])}", flush=True)
        saved.append(d)

    collect.dump_static()
    print(f"=== 完成：已归档 {len(saved)} 天 {saved} ===", flush=True)


if __name__ == "__main__":
    main()
