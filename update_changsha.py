# -*- coding: utf-8 -*-
"""触发长沙全量抓取并落盘（C1 马王堆 / C2 红星大市场）。
通过 collect.update('changsha') 走适配器 → beijing_scraper.js 子进程。
浏览器为有头模式：出现 21food 验证码时窗口会弹在用户屏幕上，由用户亲自点选，
脚本只暂停等待（/tmp/CAPTCHA_WAITING.json 会记录状态），不自动识别/点击。

用法: python3 update_changsha.py
日志: /tmp/update_changsha.log
"""
import time
from collections import Counter
import collect

CHANGSHA_PIDS = ["C1", "C2"]

print("=== 开始长沙更新（累加合并，最多 2 轮）===", flush=True)
final_snap = None
for attempt in range(1, 3):
    snap, msg = collect.update('changsha')
    final_snap = snap
    c = Counter()
    for item in snap.get('canonical', []):
        for p in item.get('prices', []):
            c[p.get('pid')] += 1
    per = {pid: c.get(pid, 0) for pid in CHANGSHA_PIDS}
    missing = [pid for pid in CHANGSHA_PIDS if c.get(pid, 0) == 0]
    print(f"attempt {attempt}: per-market={per} 缺失={missing}", flush=True)
    print(f"  msg={msg}", flush=True)
    if not missing:
        print("=== 长沙两个市场均已采集，更新完成 ===", flush=True)
        break
    print(f"  缺失 {missing}，3 秒后重试补齐…", flush=True)
    time.sleep(3)

if final_snap is not None:
    c = Counter()
    for item in final_snap.get('canonical', []):
        for p in item.get('prices', []):
            c[p.get('pid')] += 1
    print("最终 per-market:", {pid: c.get(pid, 0) for pid in CHANGSHA_PIDS}, flush=True)
    print("canonical 总数:", len(final_snap.get('canonical', [])), flush=True)
print("=== 结束 ===", flush=True)
