# 每日晨报流水线（2026-11-30 定稿前的工作版）

```
技能（每期）        →  issue.json + private.json
render_issue.py     →  public/{issue.json, page.html, full.md, glance.html, glance.md, index-entry.json}
                       owner/page.html（公开内容 + 私人部分，只发布为本人的 claude.ai 页面）
render_assets.js    →  public/{full.pdf, glance.pdf, glance.png}
make_script.py      →  public/audio.txt（播报稿，render_issue.py 会顺带生成）
tts_prosody.py      →  audio.mp3 / audio-short.mp3（口播稿带 [H][B][N][C][E] 标记 → 云扬语音，smooth 档）
publish_repo.py     →  把 public/ 和音频放进仓库 reports/日期/、更新 index.json、提交推送（再扫一遍私人内容）
推送任务            →  把 public/ 整目录放进仓库 reports/YYYY-MM-DD/，把 index-entry.json 并进 index.json
网站                →  读 index.json 和各期 issue.json，按 v3 版面渲染
```

用法：

```
python3 render_issue.py issue-2026-11-30.json --out OUT --private private-2026-11-30.json
node render_assets.js OUT/public
python3 tts.py OUT/public/audio.txt OUT/public/audio.mp3 --backend edge      # 需要能访问 speech.platform.bing.com；或 --backend google（需 GOOGLE_TTS_API_KEY）
python3 render_issue.py OUT/owner/page.html --out OUT2        # 从已发布的页面取回数据（页面里有 id=issue-data 的 JSON 块，不含私人部分）
```

安全：
- 公开输出里查到私人内容（private.json 里 holdings 的名称或代码、「持仓」「研究课题」「由你决定」「按你的规则」「建议新增主线」等短语；也可用环境变量 BRIEF_PRIVATE_TERMS 补充）→ 退出码 3，不写文件。代码里不含任何持仓代码。
- 公开输出生成后再扫一遍，查到 → 退出码 3，不写文件。
- owner/page.html 里的 issue-data 块只含公开数据，所以从它取回的数据也是干净的。

文件：`issue-schema.md` 字段说明；`page.css` `page.js` 网页样式与交互（由样稿抽出）；`out-2026-11-30/` 是用 11月30日那期跑出的结果。

音频：网页标题下有播放器，只在同目录存在 audio.mp3 时显示（页面用 HEAD 请求探测）。2026-11-30 这个环境访问不到 speech.platform.bing.com，tts.py 还没有实测跑通。

每日定时任务的完整流程（2026-12-01 起，说明书第十五次修订第 5 条）：
```
python3 tools/render_issue.py issue.json --out OUT --private private.json
node tools/render_assets.js OUT/public
pip install edge-tts
python3 tools/tts_prosody.py script-full.txt audio.mp3
python3 tools/tts_prosody.py script-short.txt audio-short.mp3
python3 tools/publish_repo.py OUT/public . --private private.json --audio audio.mp3 --audio-short audio-short.mp3 --script script-full.txt --script-short script-short.txt --push
```
private.json 和 OUT/owner 永远不进仓库。
