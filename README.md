# daily-brief-data

每日晨报的公开数据仓库。网站 https://daily-pulse-postcards.lovable.app 从这里读取。

- `reports/index.json`：期号目录，最新在前。
- `reports/YYYY-MM-DD/`：每期的 `issue.json`（数据）、`page.html`、`full.md`、`glance.md`、`glance.html`、`full.pdf`、`glance.pdf`（一页速览）、`glance.png`（分享长图）、`audio.txt`（播报稿）；有音频时另有 `audio.mp3`。
- `tools/`：渲染器与说明（`README.md`、`issue-schema.md`、`render_issue.py`、`render_assets.js`、`page.css`、`page.js`、`make_script.py`、`tts.py`）。

内容由 AI 汇编，每条标注来源与可信度，不构成投资建议。
