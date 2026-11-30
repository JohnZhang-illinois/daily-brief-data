#!/usr/bin/env python3
"""把渲染器的公开输出（和可选的口播音频）放进内容仓库并推送。

用法：
  python3 tools/publish_repo.py OUT/public REPO_DIR [--private private.json]
        [--audio 完整版.mp3] [--audio-short 三分钟版.mp3]
        [--script 口播稿-完整版-标记.txt] [--script-short 口播稿-三分钟版-标记.txt]
        [--push] [--dry-run]

规则：
- 只复制公开输出目录里的文件；private.json、owner/ 永远不进仓库（--private 只用来读取要拦截的持仓名称和代码）。
- 复制前再扫一遍所有文本（含口播稿）：查到持仓代码或「持仓」「研究课题」「由你决定」「建议新增主线」「写给你」等字样就退出码 3，不写任何文件。
- 口播稿去掉行首 [H][B][N][C][E] 标记后存为 audio.txt / audio-short.txt。
- 音频用 ffprobe 取时长写进 index 条目（audioSec / audioShortSec）；没有音频就不写这些字段，网站播放器自动隐藏。
- issue.json 和 index 条目里值为 null 的键一律删掉（网站的校验不接受 null，一个就会让整期退回内置旧数据）。
- reports/index.json：同日期的旧条目替换，按日期倒序。
- --push：git add reports → commit → push（最多重试 4 次）。
"""
import argparse, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

PHRASES = ["持仓", "研究课题", "由你决定", "按你的规则", "建议新增主线", "写给你", "toOwner"]
TEXT_EXT = {".json", ".md", ".html", ".txt", ".css", ".js"}

def private_terms(private_path):
    terms = set(t.strip() for t in os.environ.get("BRIEF_PRIVATE_TERMS", "").split(",") if t.strip())
    if private_path and Path(private_path).exists():
        p = json.loads(Path(private_path).read_text(encoding="utf-8"))
        for h in p.get("holdings", []) or []:
            for t in [h.get("name")] + list(h.get("tickers") or []):
                if t and re.fullmatch(r"[A-Za-z0-9.\-]{1,12}", t): terms.add(t)
    return sorted(terms)

def hits(text, terms):
    out = [t for t in terms if re.search(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(t), text)]
    out += [p for p in PHRASES if p in text]
    return out

def prune_nulls(o):
    """网站用 zod 校验 issue.json：可选字符串字段不接受 null，一个 null 就让整期被判无效、悄悄退回内置旧数据。
    所以推送前把所有值为 null 的键删掉（缺省和 null 对渲染器、网站含义相同）。"""
    if isinstance(o, dict): return {k: prune_nulls(v) for k, v in o.items() if v is not None}
    if isinstance(o, list): return [prune_nulls(v) for v in o]
    return o

def strip_marks(txt):
    return "\n".join(re.sub(r"^\[[HBNCE]\]\s*", "", l) for l in txt.splitlines()) + "\n"

def duration(mp3):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp3)],
                       capture_output=True, text=True)
    return int(round(float(r.stdout.strip())))

def sh(cmd, cwd):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode: raise RuntimeError(" ".join(cmd) + "\n" + r.stdout + r.stderr)
    return r.stdout

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("public"); ap.add_argument("repo")
    ap.add_argument("--private"); ap.add_argument("--audio"); ap.add_argument("--audio-short")
    ap.add_argument("--script"); ap.add_argument("--script-short")
    ap.add_argument("--push", action="store_true"); ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    pub, repo = Path(a.public), Path(a.repo)
    if not (pub / "issue.json").exists(): sys.exit("错误：%s 里没有 issue.json" % pub)
    if not (repo / ".git").exists(): sys.exit("错误：%s 不是 git 仓库" % repo)
    issue = json.loads((pub / "issue.json").read_text(encoding="utf-8"))
    date = issue["date"]
    entry_path = pub / "index-entry.json"
    entry = json.loads(entry_path.read_text(encoding="utf-8")) if entry_path.exists() else None
    if not entry: sys.exit("错误：没有 index-entry.json（先跑 render_issue.py）")

    # 收集要写的文件：{仓库相对路径: (bytes, 是否文本)}
    files = {}
    for f in sorted(pub.iterdir()):
        if not f.is_file() or f.name in ("index-entry.json", "private.json"): continue
        b = f.read_bytes()
        if f.name == "issue.json":
            b = (json.dumps(prune_nulls(json.loads(b)), ensure_ascii=False, indent=1) + "\n").encode("utf-8")
        files[f"reports/{date}/{f.name}"] = b
    if a.script:
        files[f"reports/{date}/audio.txt"] = strip_marks(Path(a.script).read_text(encoding="utf-8")).encode("utf-8")
    if a.script_short:
        files[f"reports/{date}/audio-short.txt"] = strip_marks(Path(a.script_short).read_text(encoding="utf-8")).encode("utf-8")
    if a.audio and Path(a.audio).exists():
        files[f"reports/{date}/audio.mp3"] = Path(a.audio).read_bytes()
        entry["files"]["audio"] = f"{date}/audio.mp3"; entry["audioSec"] = duration(a.audio)
    if a.audio_short and Path(a.audio_short).exists():
        files[f"reports/{date}/audio-short.mp3"] = Path(a.audio_short).read_bytes()
        entry["files"]["audioShort"] = f"{date}/audio-short.mp3"; entry["audioShortSec"] = duration(a.audio_short)
    if f"reports/{date}/audio-short.txt" in files: entry["files"]["scriptShort"] = f"{date}/audio-short.txt"

    # 私人内容扫描（含口播稿和 index 条目）
    terms = private_terms(a.private)
    bad = {}
    for k, v in files.items():
        if Path(k).suffix in TEXT_EXT:
            h = hits(v.decode("utf-8", "replace"), terms)
            if h: bad[k] = h
    h = hits(json.dumps(entry, ensure_ascii=False), terms)
    if h: bad["index-entry"] = h
    if bad:
        print("错误：公开文件里查到私人内容，停止，没有写任何文件：", bad); sys.exit(3)

    # index.json 合并
    idx_path = repo / "reports" / "index.json"
    idx = json.loads(idx_path.read_text(encoding="utf-8")) if idx_path.exists() else []
    idx = [e for e in idx if e.get("date") != date] + [prune_nulls(entry)]
    idx.sort(key=lambda e: e["date"], reverse=True)

    print("将写入 %d 个文件到 reports/%s/，index 条目：%s" % (len(files), date, json.dumps({k: entry.get(k) for k in ("date", "audioSec", "audioShortSec")}, ensure_ascii=False)))
    if a.dry_run: print("dry-run，未写入"); return
    for k, v in files.items():
        p = repo / k; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(v)
    idx_path.write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
    print("已写入 reports/%s/ 和 reports/index.json" % date)
    if a.push:
        sh(["git", "add", "reports"], repo)
        if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=repo).returncode == 0:
            print("没有变化，不提交"); return
        msg = "Publish %s (%d items, %d flash%s)" % (date, entry["counts"]["items"], entry["counts"]["flash"], ", audio" if entry.get("audioSec") else "")
        sh(["git", "commit", "-q", "-m", msg], repo)
        for i in range(4):
            try: sh(["git", "push", "-u", "origin", "HEAD"], repo); print("已推送：", sh(["git", "log", "--oneline", "-1"], repo).strip()); return
            except RuntimeError as e:
                if i == 3: raise
                print("推送失败，重试：", str(e)[-200:]); time.sleep(5 * (i + 1))

if __name__ == "__main__":
    try: main()
    except Exception as e: sys.exit("错误：%s" % e)
