# YouTube2Slides

> 將 YouTube 影片轉換為靜態閱讀版本(投影片)的 Web 應用程式。

- 一鍵輸入 YouTube 連結,下載影片與字幕(手動或自動產生)。
- 智慧斷句與字幕最佳化(支援中/日/韓等 CJK 字元)。
- 擷取關鍵畫面,生成「逐頁幻燈片」觀看流程。
- 可選擇翻譯與 AI 產生影片大綱(支援 OpenAI / Claude / Gemini / 本機 Ollama)。
- 畫質可選 360 / 480 / 720 / 1080,並自動處理 YouTube SABR 串流限制。

## 功能特色

- ✅ 將 YouTube 影片轉換為好閱讀的投影片

![screen_1](./images/1.png)

- ✅ 一鍵下載各種檔案

![screen_2](./images/2.png)

- ✅ AI 產生影片大綱

![screen_3](./images/3.png)


| 輸入 YouTube 連結自動處理 | 支援多國語言翻譯 | 可使用多種 AI 模型 |
|-------|-------|-------|
| <img src="./images/4.png"> | <img src="./images/5.png"> | <img src="./images/6.png"> |




## 🚀 快速啟動說明


### 🪟 Windows 用戶


#### 🔧 前置準備(必須)
1. **安裝 Python 3.11+**
   - [下載連結](https://www.python.org/downloads/)
   - 安裝時請勾選 **「Add Python to PATH」**
   - ⚠️ 專案已升級至 Python 3.11(`backend/pyproject.toml` 要求 `>=3.11`),3.9 / 3.10 會在 `uv sync` 時失敗


2. **安裝 Node.js 16+**
   - [下載連結](https://nodejs.org/)
   - 建議下載 **LTS(長期支援)版本**


3. **安裝 uv(Python 套件管理工具)**
   - 開啟 PowerShell 並執行以下指令:
   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```
   - 完成後重新開啟終端機,輸入 `uv --version` 驗證安裝成功


4. **安裝 ffmpeg(必須)**
   ffmpeg 是影片處理核心工具,必須安裝才能正常使用。

   *方法 1:使用 Scoop(推薦)*
   - 開啟 PowerShell 並執行以下指令安裝 Scoop:
   ```powershell
   Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
   Invoke-RestMethod -Uri https://get.scoop.sh | Invoke-Expression
   ```
   - 完成後輸入 `scoop --version` 驗證安裝成功
   - 透過 Scoop 安裝 ffmpeg:
   ```powershell
   scoop install ffmpeg
   ```
   - 完成後輸入 `ffmpeg -version` 驗證安裝成功
   - ⚠️ 請重新開機

   *方法 2:手動安裝*
   - [下載 ffmpeg](https://www.gyan.dev/ffmpeg/builds/) → 選擇 **ffmpeg-release-essentials.zip**
   - 解壓縮到任意位置(例:`C:\ffmpeg`)
   - 將 `bin` 路徑加入 **系統環境變數 PATH**
   - 重新開啟命令提示字元並輸入 `ffmpeg -version` 驗證
   - ⚠️ 請重新開機


---


#### ▶️ 快速啟動步驟


1️⃣ `git clone https://github.com/kcf7012/YouTube2Slides` 或直接下載、解壓縮專案

2️⃣ 進入 `YouTube2Slides` 資料夾

3️⃣ 雙擊執行 **`setup_and_start.bat`**


此腳本會自動完成:
- ✅ 檢查 Python / Node.js / ffmpeg / uv
- ✅ 建立 Python 虛擬環境 & 安裝所需依賴
- ✅ 啟動前後端服務器(port 8000;port 3000)
- ✅ 自動開啟瀏覽器

**注意事項:**
- 缺少必要環境會提示錯誤並提供安裝指引
- 首次執行會需要較長時間安裝依賴
- 程式會在 cmd 視窗中運行,關閉即可停止

---

### 🍏 macOS / Linux 用戶

#### 🔧 前置準備
1. **安裝 Python 3.11+、Node.js 16+、ffmpeg**
   - macOS: `brew install python node ffmpeg`
   - Ubuntu/Debian: `sudo apt install python3 nodejs npm ffmpeg`

2. **安裝 uv**
   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

#### ▶️ 啟動步驟
進入專案根目錄後執行:
```bash
python3 setup_and_start.py
```

## API 端點

### 影片資訊
```http
POST /api/video/info
Content-Type: application/json

{
  "url": "https://www.youtube.com/watch?v=VIDEO_ID"
}
```

### 處理影片
```http
POST /api/video/process
Content-Type: application/json

{
  "url": "https://www.youtube.com/watch?v=VIDEO_ID",
  "quality": "1080",
  "translate_to": "zh-TW",
  "screenshot_position": "middle",
  "screenshot_offset": 0.0
}
```

### 查詢任務狀態
```http
GET /api/jobs/{job_id}
```

### 翻譯文字
```http
POST /api/translate
Content-Type: application/json

{
  "text": "Hello world",
  "source_lang": "en",
  "target_lang": "zh-TW"
}
```

### 獲取支援語言
```http
GET /api/languages
```

### 完整端點列表

| 方法 | 路徑 | 說明 |
|---|---|---|
| POST | `/api/video/info` | 取得影片資訊與可用字幕 |
| POST | `/api/video/process` | 建立處理任務（回傳 `job_id`） |
| GET | `/api/jobs/{job_id}` | 查詢任務狀態與結果 |
| GET | `/api/videos/history` | 歷史記錄（前端同步用） |
| DELETE | `/api/video/{video_id}` | 刪除該影片的檔案與記錄 |
| GET | `/api/video/{video_id}/download-frames` | 下載影格 ZIP |
| POST | `/api/translate` | 翻譯單段文字 |
| GET | `/api/languages` | 支援的翻譯語言 |
| GET | `/api/ai-providers` | 可用的 AI 提供商 |
| GET | `/api/ollama/models` | 本機 Ollama 模型列表 |
| GET | `/health` | 健康檢查 |

`POST /api/video/process` 可選欄位：`quality`（`360` / `480` / `720` / `1080`）、`subtitle_languages`、`translate_to`、`screenshot_position`（`start` / `middle` / `end`）、`screenshot_offset`、`generate_outline`、`ai_provider`、`ai_model`、`api_key`、`use_ai_transcription`、`whisper_api_key`。

## 專案結構

```
YouTube2Slides/
├── backend/
│   ├── app.py                      # FastAPI 主應用
│   ├── pyproject.toml              # uv 專案設定（Python >=3.11）
│   ├── .env.example                # AI API Key 範例（見「已知限制」）
│   ├── services/
│   │   ├── youtube.py              # 下載與字幕（yt-dlp，多客戶端重試）
│   │   ├── subtitle.py             # 字幕解析、合併、時間軸處理
│   │   ├── subtitle_optimizer.py   # 字幕斷行與格式優化
│   │   ├── frame_extractor.py      # 影格擷取（ffmpeg）
│   │   ├── translator.py           # Google 翻譯服務
│   │   ├── ai_translator.py        # AI 翻譯（OpenAI/Claude/Gemini/Ollama）
│   │   ├── ai_outline.py           # AI 大綱生成服務
│   │   └── audio_transcription.py  # Whisper 音訊轉字幕
│   └── models/
│       └── schemas.py              # Pydantic 資料模型
├── frontend/
│   ├── public/
│   │   └── index.html
│   ├── src/
│   │   ├── App.js                  # 主應用組件
│   │   ├── App.css                 # 全域樣式
│   │   ├── components/             # VideoInput / ProcessingStatus / SlideViewer / Sidebar
│   │   ├── api/api.js              # API 客戶端
│   │   └── utils/                  # historyManager / settingsManager
│   └── package.json
├── storage/                        # 後端輸出（扁平結構，以 video_id 命名）
│   ├── videos/{video_id}.mp4
│   ├── subtitles/{video_id}.{lang}.srt
│   ├── subtitles/{video_id}.{lang}.translated.srt
│   ├── frames/{video_id}/frame_{序號}_{時間}s.jpg
│   ├── results/{video_id}.json     # 前端歷史記錄來源
│   └── audio/{video_id}.mp3        # Whisper 暫存，轉錄後刪除
├── docs/                           # 疑難排解與升級筆記
├── setup_and_start.bat             # Windows 自動啟動腳本
├── setup_and_start.py              # macOS/Linux 自動啟動腳本
├── start.sh
├── CLAUDE.md                       # Claude Code 專案說明
└── README.md
```

## 疑難排解

### ffmpeg 未找到
```
Error: ffmpeg not found
```
**解決方案**:
1. 安裝 ffmpeg(參考上方安裝說明)
2. 確保 ffmpeg 已加入系統 PATH
3. 重新開啟命令提示字元或重啟電腦
4. 執行 `ffmpeg -version` 驗證安裝成功

### 字幕不可用
```
Error: No subtitles available
```
**解決方案**:
- 使用 OpenAI Whisper 模型辨識音頻 (需申請 API Key)

### CORS 錯誤
```
Access to fetch has been blocked by CORS policy
```
**解決方案**: 確認後端 CORS 設定正確,或在生產環境中設定具體的 origin

### 影片資訊或字幕抓取失敗（The page needs to be reloaded / SABR）
```
ERROR: [youtube] XXXXX: The page needs to be reloaded.
```
**原因**: YouTube 對部分影片強制 SABR 串流,舊版 yt-dlp 的 web 客戶端拿不到可下載格式。

**處理**:
1. 確認 `backend/pyproject.toml` 的 `yt-dlp` 是近期版本（本專案為 `2026.11.23`）；必要時 `cd backend && uv add "yt-dlp==<最新版>"`
2. 後端已內建預設 / android / tv / web 多重客戶端重試；若仍失敗，先執行 `uv run yt-dlp -F <URL>` 確認可用格式
3. 重啟後端後再試

### 選了 1080p 但輸出仍是低畫質

**排查順序**:
1. 用 `ffprobe storage/videos/<video_id>.mp4` 確認實際解析度，不要只看前端或任務狀態
2. 確認該影片真的有 1080p 格式：`uv run yt-dlp -F <URL>`
3. 舊版程式會沿用已下載的檔案；目前版本已強制覆寫。若仍重複，先刪除 `storage/videos/<video_id>.mp4` 再重跑

### AI 翻譯失敗（任務停在約 69%）

**現象**: 任務狀態變成 `failed`，錯誤訊息包含 `401`、`insufficient_quota` 或 `model not found`。

**原因**: 金鑰無效、額度不足或模型名稱錯誤。自 2026-11-28 起，AI 翻譯失敗會直接讓任務失敗，**不會**再靜默改用原文或 Google 翻譯。

**處理**:
1. 確認金鑰：前端輸入的優先，留空才用 `backend/.env`
2. 確認模型可用：`curl https://api.openai.com/v1/models -H "Authorization: Bearer $OPENAI_API_KEY"`
3. 若只想先產出字幕，取消勾選「AI 翻譯 & 生成 AI 影片大綱」，改走 Google 翻譯

### 既有影格結構升級（一次性）

舊版的影格直接放在 `storage/frames/`。若你是從舊版升級，先 dry-run 再執行遷移：

```bash
uv run python tools/migrate_frames_to_subdirs.py           # 只列出將搬移的檔案
uv run python tools/migrate_frames_to_subdirs.py --apply   # 實際搬移並更新結果 JSON
```

- 影格會搬到 `storage/frames/{video_id}/`，只搬不刪
- 執行前會備份 `results/` 到 `backups/results-<timestamp>/`
- 沒有被任何結果引用的孤兒檔預設不動，需要時加 `--include-orphans`
- 舊結構中以 `{video_id}_` 開頭的 `.jpg` / `.png` 會視為該影片的影格

### 執行測試

```bash
cd backend
uv run python -m unittest discover -s tests -t .
```

測試使用暫存目錄，不會寫入或刪除 `storage/` 內的正式資料。

## 文件索引

| 文件 | 內容 |
|---|---|
| `docs/yt_dlp_download_error_analysis.md` | yt-dlp 403 / SABR 錯誤分析與解法 |
| `docs/upgrade_python_and_requirements.md` | Python 3.11 升級與 uv 套件管理 |
| `CLAUDE.md` | 專案架構與開發慣例（交接用） |

目前沒有獨立的逐步教學文件；操作流程見本文「快速啟動說明」，以及前端表單上的提示文字。

## 已知限制

- 任務狀態存在後端記憶體中，重啟後進行中的任務會消失（已完成結果仍在 `storage/results/`）。
- 同一 `video_id` 重新處理會覆寫既有影片、影格與結果。
- 1080p 的影片與影格檔案明顯較大（實測 19 MB → 58 MB）。
- AI API Key 優先用前端表單輸入的內容；留空時改用 `backend/.env`（後端啟動時載入）。兩者都不會寫入伺服器。
- 預設 OpenAI 模型為 `gpt-6.2-sol`；思考強度可用 `OPENAI_REASONING_EFFORT` 設定（`low` / `medium` / `high`，預設 `low`）。
- Whisper 字幕生成與 AI 翻譯相同：前端金鑰優先，留空時使用 `backend/.env` 的 `OPENAI_API_KEY`。
- **金鑰信任模型**：後端 `.env` 的金鑰會被未帶金鑰的請求使用，且服務沒有認證。`python app.py` 預設只綁 `127.0.0.1`；啟動腳本使用 `0.0.0.0`，請只在信任的網路使用，對外開放前務必加驗證或反向代理。
- 重新處理時若部分影格擷取失敗，會保留舊影格（不清空），避免誤刪；長期可能累積孤兒檔，需人工清理。
- AI 翻譯失敗時任務會標記為 `failed`（不再用原文或 Google 翻譯補齊後回報成功）。
- AI 大綱失敗同樣會讓任務標記為 `failed`。
- 翻譯快取與 Groq Whisper 尚未包含在此版本。

## 未來改進

- [ ] OCR 文字辨識(從投影片提取額外文字)
- [ ] 匯出 PDF/PPT 格式
- [ ] 批次處理多個影片
- [ ] 使用者帳號系統與分享功能
- [ ] Redis 快取與 Celery 任務佇列

## 授權

MIT License

## 貢獻
