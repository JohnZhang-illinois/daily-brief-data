#!/usr/bin/env python3
"""播报稿 → audio.mp3。

用法：python3 tts.py audio.txt audio.mp3 [--backend edge|google] [--voice NAME]
  edge   ：edge-tts（免费，无需密钥；需要能访问 speech.platform.bing.com）。默认声音 zh-CN-YunxiNeural。
  google ：Google Cloud Text-to-Speech REST（需要环境变量 GOOGLE_TTS_API_KEY）。默认声音 cmn-CN-Wavenet-B。
成功后把时长写进同目录的 index-entry.json（files.audio、audioSec）。失败即退出非零，不写半截文件。
"""
import argparse, base64, json, os, subprocess, sys
from pathlib import Path

def dur(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return float(r.stdout.strip() or 0)

def edge(text, out, voice):
    import asyncio, edge_tts
    async def go():
        await edge_tts.Communicate(text, voice, rate="+8%", proxy=os.environ.get("HTTPS_PROXY")).save(str(out))
    asyncio.run(go())

def google(text, out, voice):
    import urllib.request
    key = os.environ.get("GOOGLE_TTS_API_KEY")
    if not key: sys.exit("错误：缺少 GOOGLE_TTS_API_KEY")
    parts, cur = [], ""
    for seg in text.split("\n"):                        # 单次请求上限 5000 字节，按段拼
        if len((cur + seg).encode()) > 4500: parts.append(cur); cur = ""
        cur += seg + "\n"
    parts.append(cur)
    audio = b""
    for p in parts:
        body = json.dumps({"input": {"text": p}, "voice": {"languageCode": "cmn-CN", "name": voice},
                           "audioConfig": {"audioEncoding": "MP3", "speakingRate": 1.05}}).encode()
        req = urllib.request.Request("https://texttospeech.googleapis.com/v1/text:synthesize?key=" + key, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            audio += base64.b64decode(json.load(r)["audioContent"])
    out.write_bytes(audio)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("txt"); ap.add_argument("mp3")
    ap.add_argument("--backend", default="edge", choices=["edge", "google"]); ap.add_argument("--voice")
    a = ap.parse_args()
    text = Path(a.txt).read_text(encoding="utf-8"); out = Path(a.mp3); tmp = out.with_suffix(".part.mp3")
    try:
        if a.backend == "edge": edge(text, tmp, a.voice or "zh-CN-YunxiNeural")
        else: google(text, tmp, a.voice or "cmn-CN-Wavenet-B")
    except Exception as e:
        if tmp.exists(): tmp.unlink()
        sys.exit("错误：语音合成失败（%s）：%s" % (a.backend, e))
    if not tmp.exists() or tmp.stat().st_size < 10000:
        if tmp.exists(): tmp.unlink()
        sys.exit("错误：语音文件为空")
    tmp.rename(out); sec = round(dur(out))
    ie = out.parent / "index-entry.json"
    if ie.exists():
        e = json.loads(ie.read_text(encoding="utf-8")); e["files"]["audio"] = e["date"] + "/" + out.name; e["audioSec"] = sec
        ie.write_text(json.dumps(e, ensure_ascii=False, indent=1), encoding="utf-8")
    print("完成：%s，%d 秒，%d 字" % (out, sec, len(text)))

if __name__ == "__main__":
    main()
