#!/usr/bin/env python3
"""issue.json → 播报稿 audio.txt（给语音合成用的纯文本）。

用法：python3 make_script.py issue.json > audio.txt
选材：报头 → 今天开盘看什么 → 要点 → 行情（只读有数字的）→ 各栏目每条的标题和「为什么重要」→ 快讯 → 36 小时内看什么。
不读：正文、数据、说法差异、来源链接、主线、影响判断。可信度只在低于 50% 时提一句。
"""
import datetime as dt, json, re, sys

WEEK = "一二三四五六日"

def clean(s):
    s = re.sub(r"（#\d+(?:、#\d+)*）|#\d+|\((?:#\d+)\)", "", s)      # 去掉条目引用
    s = re.sub(r"\b([FMIDT])\d+\b", "", s)                         # 去掉快讯编号
    s = s.replace("→", "到").replace("·", "，").replace("—", "，").replace("–", "到")
    s = s.replace("&gt;", "大于").replace(">", "大于").replace("%", "%")
    s = re.sub(r"\s+", " ", s).strip(" ，,；;")
    return s

def num(v):
    if isinstance(v, float) and v.is_integer(): v = int(v)
    return str(v)

def chg(r):
    if r.get("chgPct") is not None:
        p = r["chgPct"]; return ("上涨" if p > 0 else "下跌" if p < 0 else "持平") + ("" if p == 0 else " %s%%" % num(abs(p)))
    return clean(r.get("chgText", ""))

def main():
    d = json.load(open(sys.argv[1], encoding="utf-8"))
    x = dt.date.fromisoformat(d["date"])
    o = ["每日晨报，%d月%d日，星期%s。" % (x.month, x.day, WEEK[x.weekday()])]
    o.append("今天开盘看什么。" + clean(d["lead"]["open"]))
    o.append("今日要点，共 %d 条。" % len(d["lead"]["top"]))
    for i, t in enumerate(d["lead"]["top"], 1):
        o.append("第%d条，%s" % (i, clean(t["text"])))
    rows = [r for r in d["markets"]["rows"] if not r.get("check") and (r.get("last") is not None or r.get("chgPct") is not None or r.get("chgText"))]
    if rows:
        o.append("行情，%s。" % clean(d["markets"].get("note", "")))
        for r in rows:
            v = num(r["last"]) if r.get("last") is not None else clean(r.get("lastText", ""))
            o.append("%s%s，%s。" % (r["name"], ("，" + v + (r.get("unit") or "")) if v else "", chg(r)))
    for s in d["sections"]:
        items = [b for b in s["blocks"] if b["type"] == "item"]
        fl = [b for b in s["blocks"] if b["type"] == "flash"]
        if not items and not fl: continue
        o.append("下面是%s。" % s["title"])
        for b in items:
            line = clean(b["title"]) + "。"
            if b.get("flag"): line += "这是%s。" % b["flag"]
            line += clean(b["why"]["text"])
            if b["cred"] < 50: line += " 这条目前可信度较低。"
            o.append(line)
        if fl:
            o.append("快讯。" + " ".join(clean(b["text"]) for b in fl))
    asof = dt.datetime.fromisoformat(d["asOf"]); lim = (asof + dt.timedelta(hours=36)).date()
    g = [a for a in d["ahead"]["rows"] if a.get("date") and dt.date.fromisoformat(a["date"]) <= lim]
    if g:
        o.append("接下来看什么。" + " ".join("%s，%s。%s" % (clean(a["when"]), clean(a["what"]), ("看" + clean(a["watch"]) + "。") if a.get("watch") and a["watch"] != "—" else "") for a in g))
    o.append("以上是今天的晨报。每条新闻的来源和可信度在网页上都有标注。本节目由 AI 汇编，不构成投资建议。")
    sys.stdout.write("\n".join(o) + "\n")

if __name__ == "__main__":
    main()
