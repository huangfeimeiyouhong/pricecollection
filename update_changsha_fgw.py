# -*- coding: utf-8 -*-
"""把长沙发改委周报（C0）并入今日快照。

与 update_changsha.py 的区别：不重跑 21food 浏览器抓取（不弹窗、不碰验证码），
C1/C2 直接复用今日快照中已有数据，仅增量合并 C0 周报行，最后重新生成静态包。

用法: python3 update_changsha_fgw.py
"""
import datetime

import collect

CITY = "changsha"
KEEP_PIDS = ("C1", "C2")  # 仅保留浏览器抓取的市场，从快照回读


def main():
    date = datetime.datetime.now().strftime("%Y-%m-%d")
    c0_rows = collect.changsha_fgw_adapter.fetch_rows(refresh=True)

    rows_by_pid = {}
    existing = collect.load_snapshot(CITY, date)
    if existing:
        for item in existing.get("canonical", []):
            for pr in item.get("prices", []):
                pid = pr.get("pid")
                if pid not in KEEP_PIDS:
                    continue
                rows_by_pid.setdefault(pid, []).append({
                    "name": item.get("name", ""),
                    "price_jin": pr.get("price"),
                    "spec": pr.get("spec", ""),
                    "time": pr.get("time", ""),
                    "raw_kg": pr.get("kg"),
                    "cat1": item.get("cat1", "其他"),
                    "cat2": item.get("cat2", "—"),
                })
    rows_by_pid["C0"] = c0_rows

    source = {}
    for p in collect.CITY_PLATFORMS[CITY]:
        rows = rows_by_pid.get(p["id"], [])
        source[p["id"]] = {"name": p["name"], "ok": bool(rows), "count": len(rows)}

    snap = collect.build_snapshot(CITY, rows_by_pid, date, source)
    snap["_msg"] = ("changsha 周报并入：C0({0}条) + C1({1}条) + C2({2}条)".format(
        len(rows_by_pid.get("C0", [])),
        len(rows_by_pid.get("C1", [])),
        len(rows_by_pid.get("C2", []))))
    collect.save_snapshot(CITY, date, snap)
    collect.dump_static()
    print(snap["_msg"])
    print("静态包已重新生成: public/data.json")


if __name__ == "__main__":
    main()
