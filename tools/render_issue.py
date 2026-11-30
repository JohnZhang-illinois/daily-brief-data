#!/usr/bin/env python3
"""每日晨报渲染器：issue.json → 公开网页 / PDF 用网页 / 一页速览 / Markdown / index 条目。

用法：
  python3 render_issue.py issue-YYYY-MM-DD.json --out OUTDIR [--private private-YYYY-MM-DD.json]

输出（OUTDIR 下）：
  public/issue.json     公开数据（校验后原样复制，网站读这份）
  public/page.html      交互网页（公开）
  public/full.md        全文 Markdown（存档、检索用）
  public/glance.html    一页速览（打印成 PDF、截分享长图用）
  public/glance.md      一页速览 Markdown
  public/index-entry.json  index.json 的本期条目
  owner/page.html       只给本人看的网页（公开内容 + 私人部分），绝不上传

规则：数据不合规或公开输出里查到私人内容时，打印原因并以非零状态退出，不生成公开文件。
"""
import argparse, datetime as dt, html, json, os, re, shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CSS = (HERE / "page.css").read_text(encoding="utf-8")
JS = (HERE / "page.js").read_text(encoding="utf-8")

# ---------- 私人内容拦截（与 backup/private_filter.py 同口径，失败即停） ----------
# 私人标识不写在代码里：持仓代码等从 private.json 取（holdings[].name、holdings[].tickers），
# 也可用环境变量 BRIEF_PRIVATE_TERMS（逗号分隔）补充。代码里只保留通用短语。
PRIVATE_TICKERS = []
PRIVATE_PHRASES = ["持仓", "研究课题", "由你决定", "按你的规则", "建议新增主线", "写给你", "toOwner"]

def load_private_terms(private):
    terms = set(t.strip() for t in os.environ.get("BRIEF_PRIVATE_TERMS", "").split(",") if t.strip())
    for h in (private or {}).get("holdings", []) or []:
        for t in [h.get("name")] + list(h.get("tickers") or []):
            if t and re.fullmatch(r"[A-Za-z0-9.\-]{1,12}", t):
                terms.add(t)
    PRIVATE_TICKERS[:] = sorted(terms)

def private_hits(text):
    hits = [t for t in PRIVATE_TICKERS if re.search(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(t), text)]
    hits += [p for p in PRIVATE_PHRASES if p in text]
    return hits

# ---------- 校验 ----------
def validate(d):
    err, warn = [], []
    need = ["schema", "date", "title", "asOf", "lead", "markets", "today", "sections", "ahead"]
    err += ["缺字段 %s" % k for k in need if k not in d]
    if err:
        return err, warn
    nums, flashes = set(), set()
    for s in d["sections"]:
        for b in s["blocks"]:
            if b.get("r") not in ("cn", "gl"):
                err.append("%s 的 r 必须是 cn 或 gl" % (b.get("n") or b.get("id") or b.get("title")))
            if b["type"] in ("item", "flash"):
                c = b.get("cred")
                if not (isinstance(c, int) and 5 <= c <= 95 and c % 5 == 0):
                    err.append("%s 的可信度 %r 不是 5–95 之间 5 的倍数" % (b.get("n") or b.get("id"), c))
            if b["type"] == "item":
                n = b["n"]
                if n in nums: err.append("条目编号 #%d 重复" % n)
                nums.add(n)
                for k in ("title", "body", "why", "credReason", "sources"):
                    if not b.get(k): err.append("#%d 缺 %s" % (n, k))
                if b.get("why") and not b["why"].get("text"): err.append("#%d 的「为什么重要」为空" % n)
                if len(b.get("title", "")) > 34: warn.append("#%d 标题 %d 字，超过建议的 28 字" % (n, len(b["title"])))
                for src in b.get("sources", []):
                    if not src.get("url"): warn.append("#%d 有来源缺链接：%s" % (n, src.get("name")))
            if b["type"] == "flash":
                if b["id"] in flashes: err.append("快讯 %s 重复" % b["id"])
                flashes.add(b["id"])
                if not b.get("source", {}).get("url"): warn.append("快讯 %s 缺链接" % b["id"])
    if sorted(nums) != list(range(1, len(nums) + 1)):
        err.append("条目编号不连续：%s" % sorted(nums))
    top = d["lead"].get("top", [])
    if not 1 <= len(top) <= 5: err.append("今日要点应为 1–5 条，现为 %d" % len(top))
    for t in top:
        if t.get("ref") not in nums: err.append("要点引用了不存在的 #%s" % t.get("ref"))
    # 正文里的 #N 和快讯编号都要存在
    blob = json.dumps(d, ensure_ascii=False)
    for m in set(re.findall(r"#(\d+)", blob)):
        if int(m) not in nums: err.append("文中引用了不存在的 #%s" % m)
    for row in d["markets"].get("rows", []):
        if row.get("r") not in ("cn", "gl"): err.append("行情 %s 缺 r" % row.get("name"))
        if row.get("last") is None and not row.get("lastText") and row.get("chgPct") is None and not row.get("chgText"):
            err.append("行情 %s 没有任何数值，不应列出" % row.get("name"))
        if row.get("check"): warn.append("行情 %s 待核对：%s" % (row["name"], row["check"]))
    hits = private_hits(blob)
    if hits: err.append("公开数据里有私人内容：%s" % "、".join(sorted(set(hits))))
    return err, warn

# ---------- 小工具 ----------
E = lambda s: html.escape(str(s), quote=True)

def rich(s, flash_ids=()):
    """转义后把 #N 变成条目链接，快讯编号变成快讯链接。"""
    s = E(s)
    s = re.sub(r"#(\d+)", r'<a href="#i\1">#\1</a>', s)
    for f in flash_ids:
        s = re.sub(r"(?<![A-Za-z0-9#])%s(?![0-9])" % f, '<a href="#f-%s">%s</a>' % (f, f), s)
    return s

def tier(c):
    return "c1" if c >= 80 else ("c2" if c >= 50 else "c3")

def cred(c, label=True, extra=""):
    t = '可信度 ' if label else ''
    x = ' · ' + E(extra) if extra else ''
    return '<span class="cred" style="--p:%d%%;--k:var(--%s)"><i></i>%s<b>%d%%</b>%s</span>' % (c, tier(c), t, c, x)

def tags(b):
    out = ''.join('<span class="tg">%s</span>' % E(t) for t in b.get("tags", []))
    out += ''.join('<span class="tg a">%s</span>' % E(t) for t in b.get("tagsA", []))
    return '<div class="tags">%s</div>' % out if out else ''

POD_JS = """<script>(()=>{const u='audio.mp3';fetch(u,{method:'HEAD'}).then(r=>{if(!r.ok)return;const p=document.getElementById('pod');p.querySelector('audio').src=u;p.hidden=false;
const m=document.querySelector('meta[name="audio-sec"]');if(m)document.getElementById('podt').textContent='约 '+Math.max(1,Math.round(m.content/60))+' 分钟'}).catch(()=>{})})();</script>"""
AN = '<span class="an">分析</span>'

def fmt_num(v):
    if v is None: return None
    if isinstance(v, float) and v.is_integer(): v = int(v)
    return str(v)

def mk_card(r):
    v = fmt_num(r.get("last")) or r.get("lastText") or "—"
    if r.get("chgPct") is not None:
        p = r["chgPct"]
        c = "%+g%%" % p
        cls = "up" if p > 0 else ("dn" if p < 0 else "")
    else:
        c = r.get("chgText") or "&nbsp;"
        cls = {1: "up", -1: "dn"}.get(r.get("dir"), "")
        c = E(c) if c != "&nbsp;" else c
    t = E(r.get("timeText", ""))
    if r.get("stale") is False and r.get("timeText"): t = "<em>%s</em>" % t
    if r.get("unit") and r.get("unit") not in ("点",) and r.get("last") is None and r.get("lastText") and r["unit"] != "元":
        t += " · " + E(r["unit"])
    if r.get("note"): t += ' · <em>%s</em>' % E(r["note"])
    if r.get("check"): t += ' · <em class="chk">待核对</em>'
    return ('<div class="q" data-r="%s"><div class="n">%s</div><div class="v">%s</div><div class="c %s">%s</div><div class="t">%s</div></div>'
            % (r["r"], E(r["name"]), E(v), cls, c, t))

def table(b, fl):
    head = ''.join('<th>%s</th>' % E(c) for c in b["cols"])
    labels = b.get("labels") or b["cols"]
    rows = []
    for row in b["rows"]:
        tds = []
        for i, cell in enumerate(row["cells"]):
            txt = rich(cell, fl)
            cls = ' class="nw"' if (b["kind"] == "data" and i != 1) else ''
            if b["kind"] == "hot" and i == 0: txt = "<b>%s</b>" % txt
            if b["kind"] == "data" and i == 2: txt = "<b>%s</b>" % txt
            tds.append('<td%s data-l="%s"><span>%s</span></td>' % (cls, E(labels[i]), txt))
        rows.append('<tr data-r="%s">%s</tr>' % (row.get("r", b["r"]), ''.join(tds)))
    sub = '<h3 class="sub" data-r="%s">%s</h3>' % (b["r"], E(b["title"])) if b["kind"] == "data" else ''
    return sub + '<div class="scroll" data-r="%s"><table class="stack"><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (b["r"], head, ''.join(rows))

def item(b, fl):
    parts = []
    if b.get("data"): parts.append('<p><span class="lab">数据</span>%s</p>' % rich(b["data"], fl))
    if b.get("diff"): parts.append('<p><span class="lab">说法差异</span>%s</p>' % rich(b["diff"], fl))
    if b.get("quote"): parts.append('<p><span class="lab">原文</span>%s</p>' % E(b["quote"]))
    parts.append('<p><span class="lab">可信度理由</span>%s</p>' % rich(b["credReason"], fl))
    srcs = ''.join('<li>%s · %s%s · %s</li>' % (
        E(s["name"]), (E(s["kind"]) + ' · ') if s.get("kind") else '', E(s.get("time", "")),
        ('<a href="%s">%s</a>' % (E(s["url"]), E(re.sub(r"^https?://(www\.)?([^/]+).*$", r"\2", s["url"])))) if s.get("url") else '链接缺')
        for s in b["sources"])
    parts.append('<p class="lab" style="margin-bottom:0">来源与原文</p><ul>%s</ul>' % srcs)
    why = b["why"]
    return ('<article class="it" id="i{n}" data-r="{r}"><h4><span class="no">#{n}</span>{t}</h4>'
            '<div class="meta">{tags}{cred}</div>'
            '<p class="body">{body}</p>'
            '<p class="why"><span class="lab">为什么重要</span>{an}{why}</p>'
            '{rest}</article>').format(
        n=b["n"], r=b["r"], t=E(b["title"]), tags=tags(b), cred=cred(b["cred"], True, b.get("flag", "")),
        body=rich(b["body"], fl), an=AN if why.get("an") else '', why=rich(why["text"], fl), rest=''.join(parts))

def flash(b, fl):
    s = b["source"]
    src = ('<a href="%s">%s</a>' % (E(s["url"]), E(s["name"]))) if s.get("url") else E(s["name"])
    return ('<li id="f-{id}" data-r="{r}"><span class="id">{id}</span>{t}<span class="fsrc">（{src} · {tm}）</span>{c}</li>'
            .format(id=E(b["id"]), r=b["r"], t=rich(b["text"], fl), src=src, tm=E(s.get("time", "")), c=cred(b["cred"], False)))

def count_label(blocks):
    n = sum(1 for b in blocks if b["type"] == "item")
    f = sum(1 for b in blocks if b["type"] == "flash")
    dtab = sum(len(b["rows"]) for b in blocks if b["type"] == "table" and b["kind"] == "data")
    out = []
    if n: out.append("%d 条" % n)
    if dtab: out.append("数据 %d 项" % dtab)
    if f: out.append("快讯 %d 条" % f)
    return " · ".join(out)

WEEK = "一二三四五六日"

def head_date(d):
    x = dt.date.fromisoformat(d["date"])
    return "%d月%d日 星期%s" % (x.month, x.day, WEEK[x.weekday()])

def counts(d):
    c = {"items": 0, "flash": 0, "high": 0, "mid": 0, "low": 0}
    for s in d["sections"]:
        for b in s["blocks"]:
            if b["type"] in ("item", "flash"):
                c["items" if b["type"] == "item" else "flash"] += 1
                c["high" if b["cred"] >= 80 else ("mid" if b["cred"] >= 50 else "low")] += 1
    return c

CRED_STD = ("可信度是“这条核心事实属实”的主观把握，不是统计概率：80% 以上为官方原文或两家以上独立来源一致；"
            "50%–75% 为单一可靠来源、细节有出入或初步消息；45% 以下为一方说法、匿名来源或来源互相矛盾。"
            "标 <span class=\"an\">分析</span> 的句子和虚线标签是简报的分析，可信度只评事实部分；“把握”是对分析成立的主观估计。")

# ---------- 网页 ----------
def page(d, priv=None, sample_note=None):
    fl = [b["id"] for s in d["sections"] for b in s["blocks"] if b["type"] == "flash"]
    c = counts(d)
    asof = d["asOf"][11:16]
    L = d["lead"]
    top = ''.join('<li data-r="{r}"><div>{t}{tags}</div><a class="go" href="#i{n}">#{n} →</a></li>'.format(
        r=t["r"], t=rich(t["text"], fl), tags=tags(t), n=t["ref"]) for t in L["top"])
    mk = ''.join(mk_card(r) for r in d["markets"]["rows"])
    today = ''.join('<li data-r="%s"><span class="d">%s</span><span>%s</span></li>' % (t["r"], E(t["when"]), rich(t["text"], fl)) for t in d["today"])
    secs = []
    toc = [["lead", "今日要点"], ["mkts", "行情"]]
    for s in d["sections"]:
        items = [b for b in s["blocks"] if b["type"] == "item"]
        fls = [b for b in s["blocks"] if b["type"] == "flash"]
        body = []
        for b in s["blocks"]:
            if b["type"] == "table": body.append(table(b, fl))
            elif b["type"] == "item": body.append(item(b, fl))
        if fls: body.append('<h3 class="sub"%s>快讯</h3><ul class="fl">%s</ul>' % ((" data-r=\"cn\"" if all(b["r"]=="cn" for b in fls) else " data-r=\"gl\"" if all(b["r"]=="gl" for b in fls) else ""), ''.join(flash(b, fl) for b in fls)))
        secs.append('<section id="%s" class="sec"><h2>%s <small>%s</small></h2>%s</section>' % (s["id"], E(s["title"]), count_label(s["blocks"]), ''.join(body)))
        toc.append([s["id"], s["title"]])
    A = d["ahead"]
    arows = ''.join('<tr data-r="{r}"><td class="nw" data-l="时间"><span>{w}</span></td><td data-l="事项"><span>{x}</span></td><td data-l="看什么"><span>{y}</span></td></tr>'.format(
        r=a["r"], w=E(a["when"]), x=rich(a["what"], fl), y=rich(a.get("watch") or "—", fl)) for a in A["rows"])
    ahead = ('<section id="ahead" class="sec"><h2>接下来看什么</h2><div class="scroll"><table class="stack"><thead><tr><th>时间</th><th>事项</th><th>看什么</th></tr></thead><tbody>%s</tbody></table></div>%s</section>'
             % (arows, ('<p style="font-size:14px;color:var(--mut)">%s</p>' % rich(A["more"], fl)) if A.get("more") else ''))
    toc.append(["ahead", "接下来看什么"])
    def th_card(t):
        return ('<div class="th" data-r="{r}"><h4>{no} {name}<span>{v} · 把握 {c}%</span></h4><p>{txt}</p>'
                '<p><span class="lab">下一个观察点</span>{nx}</p><p><span class="lab">推翻条件</span>{fp}</p></div>').format(
            r=t.get("r", "gl"), no=E(t["no"]), name=E(t["name"]), v=E(t["verdict"]), c=t["conf"], txt=rich(t["text"], fl), nx=rich(t["next"], fl), fp=rich(t["flip"], fl))
    ths = d.get("threads", [])
    new = [t for t in ths if t.get("new")]
    old = [t for t in ths if not t.get("new")]
    threads = ''
    if ths:
        threads = ('<section id="threads" class="sec"><h2>主线追踪 <small>%s</small></h2>%s%s</section>'
                   % (("本期有新进展：" + "".join(t["no"] for t in new)) if new else "本期无新进展",
                      ''.join(th_card(t) for t in new),
                      ('<details><summary>无新进展的主线：%s</summary>%s</details>' % ("、".join(t["no"] + " " + t["name"] for t in old), ''.join(th_card(t) for t in old))) if old else ''))
        toc.append(["threads", "主线追踪"])
    imps = d.get("impacts", [])
    impact = ''
    if imps:
        impact = '<section id="impact" class="sec"><h2>影响判断</h2>%s</section>' % ''.join(
            ('<div class="th" data-r="{r}"><h4>{t}<span>把握 {c}%</span></h4><p><span class="lab">依据</span>{b}</p><p><span class="lab">可能的影响</span>' + AN + '{e}</p>'
             '<p><span class="lab">相反的可能</span>{x}</p><p><span class="lab">观察信号</span>{s}</p></div>').format(
                r=i["r"], t=E(i["title"]), c=i["conf"], b=rich(i["basis"], fl), e=rich(i["effect"], fl), x=rich(i["contra"], fl), s=rich(i["signals"], fl)) for i in imps)
        toc.append(["impact", "影响判断"])
    toc.append(["notes", "本期说明"])
    notes = '<details id="notes" style="margin-top:28px"><summary>本期说明与可信度标准</summary><p>%s</p><p>%s</p></details>' % (rich(d.get("notes", ""), fl), CRED_STD)
    privh = private_section(priv, fl) if priv else ''
    if priv: toc.append(["private", "仅本人可见"])
    note = '<div class="sample"><div class="wrap">%s</div></div>' % sample_note if sample_note else ''
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>每日晨报 {E(head_date(d)[:-3])}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Noto+Serif+SC:wght@600;900&display=swap" rel="stylesheet">
<style>{CSS}</style></head><body>
{note}<div class="wrap">
<header><h1 class="mh">每日晨报</h1><div class="en">DAILY MORNING BRIEF</div>
<div class="dl"><b>{E(head_date(d))}</b><span>数据截至 {asof}</span><span>要闻 {c["items"]} 条 · 快讯 {c["flash"]} 条</span><span id="rt"></span></div>
<div class="pod" id="pod" hidden><span class="pl">听晨报</span><audio controls preload="none"></audio><span class="pt" id="podt"></span></div>
<div class="bar"><span class="seg" role="group" aria-label="范围"><button data-f="all" aria-pressed="true">全部</button><button data-f="cn" aria-pressed="false">国内</button><button data-f="gl" aria-pressed="false">全球</button></span></div>
</header>
<div class="grid">
<nav class="side g-side" id="side" aria-label="本期目录"></nav><div class="side-bg" id="sidebg" hidden></div>
<button class="mbtn" id="mbtn" aria-controls="side"><b>目录</b><span id="mcur"></span></button>
<section id="lead" class="g-lead"><div class="lead"><h3>今天开盘看什么</h3><p>{AN if L.get("an") else ""}{rich(L["open"], fl)}</p></div><ol class="top">{top}</ol></section>
<aside class="rail g-rail"><div class="box" id="mkts"><h3>行情 <small>{E(d["markets"].get("note", ""))}</small></h3><div class="mk">{mk}</div></div>
<div class="box"><h3>今天 <small>北京时间</small></h3><ul class="today">{today}</ul></div></aside>
<main class="g-main" data-asof="{E(d["asOf"])}">
<div class="layer">要闻</div><p class="hint">点条目标题看正文和来源；点栏目标题收起整节。</p>
{''.join(secs)}
<div class="layer">展望</div>
{ahead}{threads}{impact}{notes}{privh}
</main></div>
<footer>由 AI 汇编，每条标注来源与可信度，不构成投资建议。</footer></div>
<script type="application/json" id="issue-data">{json.dumps(d, ensure_ascii=False).replace("</", "<\\/")}</script>
{POD_JS}
<script>window.__toc={json.dumps(toc, ensure_ascii=False)};</script>
<script>{JS}</script></body></html>'''

def private_section(p, fl):
    out = ['<section id="private" class="sec priv" data-private><h2>仅本人可见 <small>不进入公开版</small></h2>']
    if p.get("holdings"):
        out.append('<h3 class="sub">持仓与主题跟踪</h3><ul>%s</ul>' % ''.join('<li><b>%s</b>：%s</li>' % (E(h["name"]), rich(h["text"], fl)) for h in p["holdings"]))
    if p.get("research"):
        out.append('<h3 class="sub">研究课题追踪</h3><ul>%s</ul>' % ''.join('<li><b>%s</b>：%s</li>' % (E(h["name"]), rich(h["text"], fl)) for h in p["research"]))
    for t in p.get("threads", []):
        out.append('<div class="th"><h4>%s %s<span>%s · 把握 %d%%</span></h4><p>%s</p><p><span class="lab">下一个观察点</span>%s</p><p><span class="lab">推翻条件</span>%s</p></div>'
                   % (E(t["no"]), E(t["name"]), E(t["verdict"]), t["conf"], rich(t["text"], fl), rich(t["next"], fl), rich(t["flip"], fl)))
    if p.get("toOwner"):
        out.append('<h3 class="sub">给你的建议</h3><ul>%s</ul>' % ''.join('<li>%s</li>' % rich(x, fl) for x in p["toOwner"]))
    out.append('</section>')
    return ''.join(out)

# ---------- Markdown ----------
def md_full(d):
    o = ["# %s" % d["title"], "", "数据截至 %s（北京时间）" % d["asOf"][11:16], "", "## 今天开盘看什么", "",
         ("（分析）" if d["lead"].get("an") else "") + d["lead"]["open"], "", "## 今日要点", ""]
    o += ["%d. %s（#%d）" % (i + 1, t["text"], t["ref"]) for i, t in enumerate(d["lead"]["top"])]
    o += ["", "## 行情", "", "| 品种 | 最新 | 涨跌 | 时点 | 来源 |", "|---|---|---|---|---|"]
    for r in d["markets"]["rows"]:
        chg = ("%+g%%" % r["chgPct"]) if r.get("chgPct") is not None else (r.get("chgText") or "")
        note = "；".join(x for x in [r.get("note"), "待核对" if r.get("check") else None] if x)
        o.append("| %s | %s | %s | %s%s | %s |" % (r["name"], fmt_num(r.get("last")) or r.get("lastText") or "—", chg, r.get("timeText", ""), ("（%s）" % note) if note else "", r["source"]["name"]))
    o += ["", "## 今天", ""] + ["- %s：%s" % (t["when"], t["text"]) for t in d["today"]]
    for s in d["sections"]:
        o += ["", "## " + s["title"], ""]
        for b in s["blocks"]:
            if b["type"] == "item":
                o += ["### #%d %s%s" % (b["n"], b["title"], ("（%s）" % b["flag"]) if b.get("flag") else ""), "", b["body"], "",
                      "**为什么重要**：%s%s" % ("（分析）" if b["why"].get("an") else "", b["why"]["text"]), ""]
                for k, lab in (("data", "数据"), ("diff", "说法差异"), ("quote", "原文")):
                    if b.get(k): o += ["**%s**：%s" % (lab, b[k]), ""]
                o += ["可信度：%d%% — %s" % (b["cred"], b["credReason"]), "", "来源与原文："]
                o += ["- %s%s · %s · %s" % (x["name"], (" · " + x["kind"]) if x.get("kind") else "", x.get("time", ""), ("[链接](%s)" % x["url"]) if x.get("url") else "链接缺") for x in b["sources"]]
                o.append("")
            elif b["type"] == "flash":
                x = b["source"]
                o.append("- %s %s（[%s](%s) · %s）· 可信度 %d%%" % (b["id"], b["text"], x["name"], x.get("url", ""), x.get("time", ""), b["cred"]))
            elif b["type"] == "table":
                o += ["", "**%s**" % b["title"], "", "| " + " | ".join(b["cols"]) + " |", "|" + "---|" * len(b["cols"])]
                o += ["| " + " | ".join(r["cells"]) + " |" for r in b["rows"]]
                o.append("")
    o += ["", "## 接下来看什么", "", "| 时间 | 事项 | 看什么 |", "|---|---|---|"]
    o += ["| %s | %s | %s |" % (a["when"], a["what"], a.get("watch") or "—") for a in d["ahead"]["rows"]]
    if d["ahead"].get("more"): o += ["", d["ahead"]["more"]]
    if d.get("threads"):
        o += ["", "## 主线追踪", ""]
        for t in d["threads"]:
            o += ["### %s %s（%s · 把握 %d%%）" % (t["no"], t["name"], t["verdict"], t["conf"]), "", t["text"], "",
                  "下一个观察点：%s 推翻条件：%s" % (t["next"], t["flip"]), ""]
    if d.get("impacts"):
        o += ["## 影响判断", ""]
        for i in d["impacts"]:
            o += ["### %s（把握 %d%%）" % (i["title"], i["conf"]), "", "依据：%s" % i["basis"], "", "可能的影响（分析）：%s" % i["effect"], "",
                  "相反的可能：%s" % i["contra"], "", "观察信号：%s" % i["signals"], ""]
    o += ["## 本期说明", "", d.get("notes", ""), "", re.sub(r"<[^>]+>", "", CRED_STD), "", "由 AI 汇编，每条标注来源与可信度，不构成投资建议。", ""]
    return "\n".join(o)

def glance_rows(d):
    asof = dt.datetime.fromisoformat(d["asOf"])
    lim = (asof + dt.timedelta(hours=36)).date()
    return [a for a in d["ahead"]["rows"] if a.get("date") and dt.date.fromisoformat(a["date"]) <= lim]

def md_glance(d):
    o = ["# %s · 一页速览" % d["title"], "", "**今天开盘看什么**（分析）" + d["lead"]["open"], "", "**要点**", ""]
    o += ["%d. %s（#%d）" % (i + 1, t["text"], t["ref"]) for i, t in enumerate(d["lead"]["top"])]
    o += ["", "**行情**：" + "；".join("%s %s%s" % (r["name"], fmt_num(r.get("last")) or r.get("lastText") or "", (" %+g%%" % r["chgPct"]) if r.get("chgPct") is not None else (" " + r["chgText"] if r.get("chgText") else "")) for r in d["markets"]["rows"] if not r.get("check")), ""]
    for s in d["sections"]:
        its = [b for b in s["blocks"] if b["type"] == "item"]
        fls = [b for b in s["blocks"] if b["type"] == "flash"]
        # 速览上限（2026-11-30 定）：每栏要闻最多 GL_ITEMS 条（按本栏顺序），快讯每栏最多 GL_FLASH 条；超出的只在完整版里
        if len(its) > GL_ITEMS or len(fls) > GL_FLASH:
            print("提示： 速览已截取「%s」前 %d 条要闻、%d 条快讯（原 %d/%d）" % (s["title"], min(len(its), GL_ITEMS), min(len(fls), GL_FLASH), len(its), len(fls)))
        its, fls = its[:GL_ITEMS], fls[:GL_FLASH]
        if not its and not fls: continue
        o += ["**%s**" % s["title"], ""]
        o += ["- #%d %s（%d%%）— %s%s" % (b["n"], b["title"], b["cred"], "（分析）" if b["why"].get("an") else "", b["why"]["text"]) for b in its]
        o += ["- %s %s（%d%%）" % (b["id"], b["text"], b["cred"]) for b in fls]
        o.append("")
    g = glance_rows(d)
    if g: o += ["**36 小时内**", ""] + ["- %s %s：%s" % (a["when"], a["what"], a.get("watch") or "") for a in g]
    return "\n".join(o) + "\n"

GL_ITEMS, GL_FLASH = 3, 3

def glance_html(d):
    fl = [b["id"] for s in d["sections"] for b in s["blocks"] if b["type"] == "flash"]
    c = counts(d)
    secs = []
    for s in d["sections"]:
        its = [b for b in s["blocks"] if b["type"] == "item"]
        fls = [b for b in s["blocks"] if b["type"] == "flash"]
        if not its and not fls: continue
        li = ''.join('<li><b>#%d %s</b> %s<br><span class="w">%s%s</span></li>' % (b["n"], E(b["title"]), cred(b["cred"], False, b.get("flag", "")), AN if b["why"].get("an") else '', E(b["why"]["text"])) for b in its)
        li += ''.join('<li class="f"><span class="id">%s</span>%s %s</li>' % (E(b["id"]), E(b["text"]), cred(b["cred"], False)) for b in fls)
        secs.append('<h2>%s</h2><ul>%s</ul>' % (E(s["title"]), li))
    g = glance_rows(d)
    gh = ('<h2>36 小时内</h2><ul>%s</ul>' % ''.join('<li><b>%s</b> %s<br><span class="w">%s</span></li>' % (E(a["when"]), E(a["what"]), E(a.get("watch") or "")) for a in g)) if g else ''
    mk = ''.join(mk_card(r) for r in d["markets"]["rows"])
    top = ''.join('<li>%s</li>' % E(t["text"]) for t in d["lead"]["top"])
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>每日晨报 一页速览</title><link href="https://fonts.googleapis.com/css2?family=Noto+Serif+SC:wght@600;900&display=swap" rel="stylesheet">
<style>{CSS}
.gl{{max-width:760px;margin:0 auto;padding:0 16px 24px}}.gl h2{{font-size:17px;margin:18px 0 6px;padding-bottom:4px}}
.gl ul{{list-style:none;padding:0;margin:0}}.gl li{{padding:6px 0;border-bottom:1px solid var(--rule);font-size:14px;line-height:1.6}}
.gl .w{{color:var(--mut);font-size:13px}}.gl ol{{margin:8px 0 0;padding-left:22px;font-size:15px}}.gl .mk{{grid-template-columns:repeat(4,minmax(0,1fr))}}
.gl .lead p{{font-size:15px}}@media(max-width:600px){{.gl .mk{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
@page{{size:A4;margin:7mm}}@media print{{body{{background:#fff;font-size:8.5pt;line-height:1.4}}.gl{{max-width:none;padding:0}}.gl .mh{{font-size:24px!important}}.gl .dl{{margin-top:4px;padding:2px 0}}.gl .lead{{padding:8px 10px}}.gl .lead p,.gl ol{{font-size:9pt;line-height:1.45}}.gl .box{{padding:6px 10px;margin:8px 0 4px!important}}.gl .mk{{grid-template-columns:repeat(8,minmax(0,1fr));gap:4px}}.gl .q .v{{font-size:11pt}}.gl .q .c,.gl .q .n,.gl .q .t{{font-size:8pt}}.gl .cols{{columns:2;column-gap:16px}}.gl h2{{font-size:11pt;margin:6px 0 2px;break-after:avoid}}.gl li{{font-size:7.8pt;padding:1px 0;line-height:1.3;break-inside:avoid}}.gl .w{{font-size:7.2pt}}.gl .cred i{{width:36px}}.gl footer{{margin:4px 0 0;padding-top:2px;font-size:7pt}}.gl header{{padding-top:0}}.gl .en{{margin-top:0}}}}</style></head><body><div class="gl">
<header><h1 class="mh" style="font-size:34px">每日晨报</h1><div class="en">DAILY MORNING BRIEF · 一页速览</div>
<div class="dl"><b>{E(head_date(d))}</b><span>数据截至 {d["asOf"][11:16]}</span><span>要闻 {c["items"]} 条 · 快讯 {c["flash"]} 条</span></div></header>
<div class="lead"><h3>今天开盘看什么</h3><p>{AN if d["lead"].get("an") else ""}{E(d["lead"]["open"])}</p><ol>{top}</ol></div>
<div class="box" style="margin-top:12px"><h3>行情 <small>{E(d["markets"].get("note", ""))}</small></h3><div class="mk">{mk}</div></div>
<div class="cols">{''.join(secs)}{gh}</div>
<footer>完整版含正文、数据与全部来源。由 AI 汇编，不构成投资建议。</footer></div></body></html>'''

# ---------- 主流程 ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("issue"); ap.add_argument("--out", required=True); ap.add_argument("--private")
    ap.add_argument("--sample-note")
    a = ap.parse_args()
    raw = Path(a.issue).read_text(encoding="utf-8")
    if a.issue.endswith(".html"):  # 从已发布的页面里取回数据（推送任务用）
        m = re.search(r'<script type="application/json" id="issue-data">(.*?)</script>', raw, re.S)
        if not m: print("错误：页面里没有 issue-data 数据块"); sys.exit(2)
        raw = m.group(1).replace("<\\/", "</")
    d = json.loads(raw)
    private = json.loads(Path(a.private).read_text(encoding="utf-8")) if a.private else None
    load_private_terms(private)
    err, warn = validate(d)
    for w in warn: print("提示：", w)
    if err:
        for e in err: print("错误：", e)
        sys.exit(2)
    out = Path(a.out); pub = out / "public"; own = out / "owner"
    files = {
        "page.html": page(d, sample_note=a.sample_note),
        "full.md": md_full(d),
        "glance.md": md_glance(d),
        "glance.html": glance_html(d),
    }
    bad = {k: private_hits(re.sub(r"<script>window.__toc.*?</script>", "", v)) for k, v in files.items()}
    bad = {k: v for k, v in bad.items() if v}
    if bad:
        print("错误：公开输出里查到私人内容，停止：", bad); sys.exit(3)
    c = counts(d)
    date = d["date"]
    entry = {"date": date, "title": d["title"], "lead": d["lead"]["top"][0]["text"], "asOf": d["asOf"], "counts": c,
             "files": {"issue": f"{date}/issue.json", "page": f"{date}/page.html", "full": f"{date}/full.md",
                       "glance": f"{date}/glance.md", "pdfFull": f"{date}/full.pdf", "pdfGlance": f"{date}/glance.pdf",
                       "poster": f"{date}/glance.png", "script": f"{date}/audio.txt"}}
    pub.mkdir(parents=True, exist_ok=True)
    for k, v in files.items(): (pub / k).write_text(v, encoding="utf-8")
    import subprocess
    (pub / "audio.txt").write_text(subprocess.run([sys.executable, str(HERE / "make_script.py"), a.issue], capture_output=True, text=True).stdout, encoding="utf-8")
    (pub / "issue.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    (pub / "index-entry.json").write_text(json.dumps(entry, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.private:
        p = json.loads(Path(a.private).read_text(encoding="utf-8"))
        own.mkdir(parents=True, exist_ok=True)
        (own / "page.html").write_text(page(d, priv=p, sample_note=a.sample_note), encoding="utf-8")
    print("完成：", out, json.dumps(c, ensure_ascii=False))

if __name__ == "__main__":
    main()
