# yt-dlp 下載錯誤分析

## 問題 1：影片下載 403 錯誤（SABR 串流）

### 問題描述
從伺服器日誌可看到兩個關鍵訊息：

1. `WARNING: [youtube] ... YouTube is forcing SABR streaming for this client`，表示 YouTube 已改用 **SABR (Segmented Adaptive‑Bitrate) 影片流**，而目前安裝的 `yt-dlp==2025.10.14` 無法取得這些格式的實際下載 URL，導致之後的影片請求只剩下缺少簽名的連結。
2. `ERROR: unable to download video data: HTTP Error 403: Forbidden`，在嘗試下載缺少 URL 的格式時，YouTube 回傳 403，最終拋出 `DownloadError`。

簡而言之：**YouTube 的播放格式變更（SABR）超出目前 yt‑dlp 版本的支援範圍**，即使 `format` 參數正確（`best[height<=720]` 會挑選到被 SABR 強制的格式），最終仍拿不到可下載的 URL，導致 403 失敗。

另外，日誌中還出現 `Deprecated Feature: Support for Python version 3.9 has been deprecated`，未來若 yt‑dlp 在新版本中依賴 3.10+ 的語法，可能會出現相容性問題。

### 解決方案

#### 已實作：多重客戶端重試機制（2026-05-17，2026-11-28 調整順序）

在 `backend/services/youtube.py` 中實作了多重客戶端重試機制，依序嘗試：
1. **預設客戶端** - 新版 yt-dlp 能取得完整格式（含 1080p）
2. **Android 客戶端** - 備援（對部分影片只提供 360p）
3. **TV 客戶端**
4. **Web 客戶端**

```python
# 不同客戶端配置，用於處理 SABR 串流問題
client_configs = [
    {},
    {'extractor_args': {'youtube': {'player_client': ['android']}}},
    {'extractor_args': {'youtube': {'player_client': ['tv']}}},
    {'extractor_args': {'youtube': {'player_client': ['web']}}},
]
```

任何客戶端失敗都會嘗試下一個（不再只限 403）。同樣的重試也套用在
`get_video_info()`、`_extract_video_id()` 與 `download_subtitles()`。

#### 其他選項

| 步驟 | 操作 | 為什麼<br/>(說明) |
|------|------|-------------------|
| **1️⃣ 更新 yt‑dlp** | ```bash\nuv add -U yt-dlp   # 或 pip install -U yt-dlp\n```<br>確保安裝的是 **最新的發行版**（截至 2026‑11‑28 為 `2026.11.23`），新版已加入 **SABR 流支援**，能解析出正確的分段 URL，避免 403。注意：`pyproject.toml` 若用 `==` 釘死版本，`uv add -U yt-dlp` 不會升級它，需改用 `uv add "yt-dlp==<版本>"`。 | 新版會解析 YouTube 產生的 `sabr` 片段 URL，產生有效的下載連結。 |
| **2️⃣ 升級 Python** (可選) | ```bash\nuv python install 3.11\nuv sync   # 重新安裝依賴\n``` | 移除「Python 3.9 已棄用」的警告，確保未來 yt‑dlp 與其他套件不因語法差異而失效。 |
| **3️⃣ 手動指定保守的 format** (若仍失敗) | 在 `backend/services/youtube.py` `download_video` 的 `ydl_opts` 改為：```python\n'format': 'bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]',\n``` | 讓 yt‑dlp 優先挑選單一合併檔（mp4），避免需要分段或 DASH 的 Web‑client 格式。 |
| **4️⃣ 加上 `geo_bypass` / cookies** (若影片受區域或年齡限制) | 在 `ydl_opts` 中加入：```python\n'geo_bypass': True,\n# 'cookies': str(Path('../cookies.txt'))\n``` | 某些影片僅在特定區域可下載或需要登入，`geo_bypass` 會自動繞過區域限制，cookies 則可取得已登入的授權。 |

---

## 問題 2：沒有字幕可用

### 問題描述
即使影片下載成功（有時會用到 Android 客戶端），但某些 YouTube 影片**沒有提供字幕**。

錯誤訊息：
```
ERROR: There are no subtitles for the requested languages
Exception: No subtitles available for this video. Try enabling 'AI字幕生成' option.
```

### 解決方案

#### 選項 A：使用 AI 字幕生成（Whisper）

當 YouTube 沒有字幕時，可使用 OpenAI Whisper 進行語音辨識生成字幕：

1. 在前端勾選「**使用 AI 生成字幕（無字幕或字幕品質不佳時適用）**」
2. 輸入 **OpenAI API Key**（用於 Whisper 語音辨識）
3. 重新執行影片處理

> 注意：Whisper 會消耗 API 額度，但能處理任何影片的音訊。

#### 選項 B：更換 YouTube 影片

有些 YouTube 影片有字幕，有些沒有。嘗試其他影片可能是最快的解決方案。

---

## 實作範例（現行 `download_video` 的 `ydl_opts`）

```python
quality_heights = {"360": 360, "480": 480, "720": 720, "1080": 1080}
max_height = quality_heights.get(quality, 720)

# 優先挑 h264（avc1）以確保最大相容性
video_format = (
    f"bestvideo[height<={max_height}][vcodec^=avc1]+bestaudio[ext=m4a]"
    f"/bestvideo[height<={max_height}]+bestaudio"
    f"/best[height<={max_height}]"
)

ydl_opts = {
    'format': video_format,
    'outtmpl': str(output_path),
    'overwrites': True,          # 既有檔案可能是舊畫質，必須重新下載
    'quiet': False,
    'no_warnings': True,
    'progress_hooks': [progress_hook],
    'geo_bypass': True,
    # 'cookies': str(Path('../cookies.txt')),
}
```

## 2026-11-28 補充：實際踩到的三個坑

| 坑 | 現象 | 修正 |
|---|---|---|
| yt-dlp 預設不覆寫既有檔案 | 影片已存在（360p）時直接跳過，任務「成功」但畫質沒變 | `'overwrites': True` |
| `compress_frame` 預設 `max_width=1280` | 1080p 影格在壓縮階段被縮回 1280×720 | `app.py` 依畫質傳入 1920 |
| android 客戶端優先 | 該客戶端對部分影片只給 360p，成功後不會再試其他客戶端 | 改成預設客戶端優先 |

驗證方式一律用 `ffprobe` 檢查輸出檔，不要只看任務狀態：

```bash
ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0 storage/videos/<video_id>.mp4
```

**後續驗證**
1. 完成 `uv add -U yt-dlp` 後重新啟動後端 (`uv run uvicorn ...`)。
2. 用相同影片 (`-I44R13iLAU`) 再次呼叫 `/api/video/process`。
3. 若仍回傳 403，檢查是否已套用 **手動 format** 或 `geo_bypass`，或改用不受限制的測試影片（例如 `https://www.youtube.com/watch?v=dQw4w9WgXcQ`）。
4. 成功產生 `storage/videos/<video_id>.mp4` 表示問題已解決。

---
*以上分析已於 2026-11-28 以 yt-dlp `2026.11.23` 實測驗證：同一支影片可取得 1920×1080 格式並完成下載、字幕與影格擷取。*