# -*- coding: utf-8 -*-
"""长沙市发改委《重要民生商品价格周报》适配器。

数据源：fgw.changsha.gov.cn「价格监测与预测分析」栏目，每周一期纯文字周报。
解析正文中的零售均价条目（元/500克、元/公斤），统一换算为：
  price_jin = 元/斤（前端展示口径）
  raw_kg    = 元/公斤（原始口径）
输出统一行列表: [{name, price_jin, spec, time, raw_kg, cat1, cat2}, ...]

不依赖浏览器、无验证码。周报为全市零售均价，与 21food 的批发价口径不同，
以伪市场 C0 挂在长沙下，报价时间标注周报期号与监测周期。
"""
import os
import re
import json
import html as html_mod
import datetime

import requests

BASE = "http://fgw.changsha.gov.cn/fzgg/wjgl_31459/wfxw_17577/jcyjyycfx/"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
TIMEOUT = 20

# 生猪出栏价/屠宰量为生产端数据，不进比价
BLACKLIST = ("出栏", "仔猪", "母猪", "屠宰量", "屠宰场", "白条鸡出厂")

# 名称清洗：汇总类条目明确标注口径
RENAME = {
    "肉类总体": "肉类(总体均价)",
    "水产类": "水产类(总体均价)",
    "水果类": "水果类(总体均价)",
    "15种大路蔬菜": "大路蔬菜(15种均价)",
    "屠企白条肉批发": "白条肉(批发)",
}

# 正文小节 -> 分类（与 collect.classify_bj 的 cat1 口径一致）
SECTION_CAT = {
    "生猪": "肉禽蛋奶",
    "肉类": "肉禽蛋奶",
    "鸡蛋": "肉禽蛋奶",
    "水产": "水产品",
    "蔬菜": "蔬菜",
    "水果": "水果",
}

_price_pat = re.compile(r"均价为每(500克|公斤|50公斤)((?:\d+\.\d{2}元(?:、)?)+)")


def _get(url):
    """政务站直连优先，失败再走系统代理。"""
    for trust_env in (False, True):
        try:
            s = requests.Session()
            s.trust_env = trust_env
            r = s.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT)
            if r.status_code == 200:
                if not r.encoding or r.encoding.lower() in ("iso-8859-1", "latin-1"):
                    r.encoding = "utf-8"  # 政务站未声明 charset，实际为 UTF-8
                return r.text
        except requests.RequestException:
            continue
    raise RuntimeError("抓取失败: " + url)


def _latest_report_urls(max_reports=1, max_index_pages=4):
    """栏目列表页找《价格周报》文章链接，返回 [(url, title)]（新→旧）。"""
    found = []
    seen = set()
    pages = [BASE] + [BASE + "index_{}.html".format(i) for i in range(1, max_index_pages)]
    for pg in pages:
        try:
            htmltxt = _get(pg)
        except RuntimeError:
            continue
        for m in re.finditer(
                r'<a[^>]*href="(\./\d{6}/t\d+_\d+\.html)"[^>]*title="([^"]*)"',
                htmltxt):
            url, title = m.group(1), html_mod.unescape(m.group(2)).strip()
            if "价格周报" not in title:
                continue
            full = BASE + url.lstrip("./")
            if full not in seen:
                seen.add(full)
                found.append((full, title))
        if len(found) >= max_reports:
            break
    return found[:max_reports]


def _article_text(url):
    """文章正文纯文本（按段落分行）。"""
    raw = _get(url)
    raw = re.sub(r"<script.*?</script>|<style.*?</style>", "", raw, flags=re.S)
    raw = re.sub(r"<[^>]+>", "\n", raw)
    raw = html_mod.unescape(raw)
    return "\n".join(l.strip() for l in raw.split("\n") if l.strip())


def _clean_name(n):
    n = re.sub(r"^(监测的|全市|其中[：:]?)", "", n).strip()
    n = n.rstrip("均价").strip()
    n = re.sub(r"^(肉类|水产类|蔬菜类|水果类|鸡蛋)总体$", r"\1(总体均价)", n)
    return RENAME.get(n, n)


def _convert(unit, val):
    """返回 (price_jin, raw_kg)。"""
    if unit == "500克":
        return round(val, 2), round(val * 2, 2)      # 元/500克 即 元/斤
    if unit == "公斤":
        return round(val / 2, 2), round(val, 2)
    return None, None                                 # 每50公斤等不参与


def _parse_report(url, title):
    """解析一期周报，返回 {date, period, span, rows}。"""
    dm = re.search(r"t(\d{8})_", url)
    date = (datetime.datetime.strptime(dm.group(1), "%Y%m%d").strftime("%Y-%m-%d")
            if dm else datetime.date.today().isoformat())
    pm = re.search(r"(\d{4})年第(\d+)期", title)
    period = f"第{pm.group(2)}期" if pm else ""
    text = _article_text(url)

    # 只取"一、价格基本情况"部分，丢弃走势分析（纯定性）
    body = text
    m2 = re.search(r"二、", text)
    if m2:
        body = text[:m2.start()]

    # 监测周期（本月X日-X日），年份取文章 URL 年份
    span = ""
    sm = re.search(r"本期（(\d+月\d+日)-(\d+月\d+日)）", body)
    if sm:
        span = f"{sm.group(1)}-{sm.group(2)}"

    rows = []
    cur_cat = "蔬菜"
    for line in body.split("\n"):
        sec = re.match(r"[（(][一二三四五六七八九十][)）]([^。\n]{1,12})", line)
        if sec:
            head = sec.group(1)
            cur_cat = next((c for k, c in SECTION_CAT.items() if head.startswith(k)),
                           cur_cat)
        for pm2 in _price_pat.finditer(line):
            unit, _vtxt = pm2.group(1), pm2.group(2)
            # 名字段 = 上一分隔符（。；：，其中）之后到本匹配之间的文本
            head_txt = line[:pm2.start()]
            seg = re.split(r"[。；：，]|其中", head_txt)[-1].strip()
            name = _clean_name(seg)
            if not name or any(b in name for b in BLACKLIST):
                continue
            vals = [float(v) for v in re.findall(r"(\d+\.\d{2})元", pm2.group(0))]
            names = [x for x in seg.replace("均价", "").split("、") if x.strip()]
            if len(names) != len(vals):
                continue  # 名称与数值不对齐（如"环比分别上涨"句式）则跳过
            for nm, v in zip(names, vals):
                pj, kg = _convert(unit, v)
                if pj is None:
                    continue
                nm = _clean_name(nm)
                if not nm or any(b in nm for b in BLACKLIST):
                    continue
                label = f"{period}({span}) 周报" if period else f"{date} 周报"
                rows.append({
                    "name": nm, "price_jin": pj, "spec": "斤",
                    "time": label, "raw_kg": kg,
                    "cat1": cur_cat, "cat2": "全市零售均价",
                })
    # 去重（同名取先出现者）
    seen, uniq = set(), []
    for r in rows:
        if r["name"] not in seen:
            seen.add(r["name"])
            uniq.append(r)
    return {"date": date, "period": period or title, "span": span, "rows": uniq}


_cache = None


def fetch_rows(max_reports=1, refresh=False):
    """抓取最近 N 期周报，返回最新一期的统一行列表。"""
    global _cache
    if not refresh and _cache is not None:
        return _cache
    reports = _latest_report_urls(max_reports=max_reports)
    if not reports:
        raise RuntimeError("栏目页未找到价格周报文章")
    latest = _parse_report(*reports[0])
    if not latest["rows"]:
        raise RuntimeError("周报解析为空: " + reports[0][0])
    _cache = latest["rows"]
    return _cache


def fetch_latest_meta(max_reports=1, refresh=False):
    """返回最新一期 {date, period, span}，供日志展示。"""
    reports = _latest_report_urls(max_reports=max_reports)
    if not reports:
        return {}
    rep = _parse_report(*reports[0])
    return {"date": rep["date"], "period": rep["period"], "span": rep["span"],
            "count": len(rep["rows"])}


def invalidate_cache():
    global _cache
    _cache = None


if __name__ == "__main__":
    meta = fetch_latest_meta()
    print(json.dumps(meta, ensure_ascii=False, indent=1))
    for r in fetch_rows(refresh=True):
        print(f"{r['name']}\t{r['price_jin']}元/斤\t{r['raw_kg']}元/公斤\t{r['cat1']}\t{r['time']}")
