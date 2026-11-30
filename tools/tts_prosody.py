#!/usr/bin/env python3
"""口播稿（带句型标记）→ mp3。按句子类型分段设置 pitch/rate/volume，加不同长度的停顿。

用法：python3 tts_prosody.py 稿.txt out.mp3 [--voice zh-CN-YunyangNeural] [--profile smooth(默认)|smooth3|mild|strong|flat]
行首标记（可省略，省略即 B）：
  [H] 标题句/三件事预告/每条开头：略高、略慢、略响，后停 0.6 秒
  [B] 正文：基准
  [N] 含关键数字的句子：基准音高、略慢，前后各多停 0.15 秒
  [C] 提示风险/来源/反方：略低、略慢
  [E] 结尾复述与声明：略低、略慢
空行分隔板块（停 1.0 秒）。edge-tts 不接受自定义 SSML，没有 newscast 等风格，只能逐段调 pitch/rate/volume。
"""
import argparse, asyncio, os, re, subprocess, sys, tempfile
from pathlib import Path
import edge_tts

PROFILES = {   # (pitch Hz, rate %, volume %, 前停, 后停)
 "flat":   {"H": (0, 0, 0, 0, .45), "B": (0, 0, 0, 0, .45), "N": (0, 0, 0, 0, .45), "C": (0, 0, 0, 0, .45), "E": (0, 0, 0, 0, .45)},
 "mild":   {"H": (8, -3, 5, 0, .6), "B": (0, 0, 0, 0, .4), "N": (2, -4, 0, .15, .55), "C": (-6, -5, -3, .1, .45), "E": (-4, -6, 0, .2, .5)},
 "smooth": {"H": (0, 0, 4, 0, .45), "B": (0, 4, 0, 0, .3), "N": (0, 0, 0, .1, .4), "C": (0, 0, 0, 0, .35), "E": (0, -2, 0, .15, .4)},
 "smooth3": {"H": (3, 0, 4, 0, .45), "B": (0, 4, 0, 0, .3), "N": (0, 0, 0, .1, .4), "C": (-3, 0, 0, 0, .35), "E": (-2, -2, 0, .15, .4)},
 "strong": {"H": (14, -5, 8, 0, .7), "B": (0, 2, 0, 0, .35), "N": (4, -6, 3, .2, .6), "C": (-10, -7, -5, .15, .5), "E": (-6, -8, 0, .25, .55)},
}
SECTION_GAP = 1.0

def run(cmd): subprocess.run(cmd, check=True, capture_output=True)
def sgn(v, u): return ("+" if v >= 0 else "") + str(v) + u

async def synth(text, path, voice, p):
    for i in range(4):
        try:
            await edge_tts.Communicate(text, voice, rate=sgn(p[1], "%"), volume=sgn(p[2], "%"), pitch=sgn(p[0], "Hz"),
                                       proxy=os.environ.get("HTTPS_PROXY")).save(str(path)); return
        except Exception:
            if i == 3: raise
            await asyncio.sleep(2 * (i + 1))

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("txt"); ap.add_argument("mp3")
    ap.add_argument("--voice", default="zh-CN-YunyangNeural"); ap.add_argument("--profile", default="smooth", choices=PROFILES)
    a = ap.parse_args(); prof = PROFILES[a.profile]
    blocks = []
    for b in Path(a.txt).read_text(encoding="utf-8").split("\n\n"):
        lines = []
        for l in b.splitlines():
            l = l.strip()
            if not l: continue
            m = re.match(r"\[([HBNCE])\]\s*(.*)", l)
            lines.append((m.group(1), m.group(2)) if m else ("B", l))
        if lines: blocks.append(lines)
    with tempfile.TemporaryDirectory() as d:
        d = Path(d); seq = []; cache = {}
        def sil(t):
            t = round(t, 2)
            if t <= 0: return None
            if t not in cache:
                p = d / f"sil{t}.wav"; run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", str(t), str(p)]); cache[t] = p
            return cache[t]
        async def go():
            n = 0
            for bi, b in enumerate(blocks):
                for li, (k, text) in enumerate(b):
                    p = prof[k]
                    if p[3]: seq.append(sil(p[3]))
                    mp, wav = d / f"{n:04d}.mp3", d / f"{n:04d}.wav"
                    await synth(text, mp, a.voice, p)
                    run(["ffmpeg", "-y", "-i", str(mp), "-ar", "24000", "-ac", "1", str(wav)]); seq.append(wav); n += 1
                    if li < len(b) - 1: seq.append(sil(p[4]))
                if bi < len(blocks) - 1: seq.append(sil(SECTION_GAP))
        asyncio.run(go())
        lst = d / "list.txt"; lst.write_text("".join(f"file '{p}'\n" for p in seq if p))
        tmp = Path(a.mp3).with_suffix(".part.mp3")
        run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
             "-ar", "44100", "-ac", "1", "-b:a", "96k", str(tmp)])
        tmp.rename(a.mp3)
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", a.mp3], capture_output=True, text=True)
    print("完成：%s，%.0f 秒" % (a.mp3, float(r.stdout)))

if __name__ == "__main__":
    try: main()
    except Exception as e: sys.exit("错误：%s" % e)
