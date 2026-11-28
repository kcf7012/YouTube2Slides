# 第五輪最終確認 Review — 未 commit 工作樹（相對 HEAD f0f9d61）

- 日期：2026-11-28（第五輪，最終確認）
- 範圍：工作樹中所有未 commit 改動（`git status` / `git diff`），聚焦第四輪 M1–M4、L1–L9 的修正
- 前序報告：`docs/code-review-2026-11-28.md`（R1）、`-round2.md`（R2）、`-round3.md`（R3）、`-round4.md`（R4）
- 審查方式：唯讀（未修改任何檔案、未開 subagent），測試依指示實跑

## 測試實跑結果

```
cd backend && uv run python -m unittest discover -s tests -t .
.............   (13 tests)
Ran 13 tests in 0.127s
OK
```

`-v` 逐項確認：**13 項全數 `ok`、0 skipped**（含兩個 junction 測試，代表 Windows 上 `mklink /J` 真的有執行、不是被 `skipTest` 放過）。

跑完後檢查：`storage/temp/` 只剩 `.gitkeep`；`storage/frames/` 內容與跑測試前一致（多出的 `KPwutmXXCRA` 是真的跑過一次影片的結果，不是測試造成的——它有 236 張影格與對應的 `storage/results/KPwutmXXCRA.json`）；`git status` 與跑測試前完全相同（`uv run` 未動 `uv.lock`）。

---

## 三項確認結論

### 1. 上述修正是否正確、有無新問題 → 全部正確，沒有新問題

| 修正項 | 驗證方式與結果 |
|---|---|
| `casefold()` 跨平台大小寫（`frame_extractor.py:315`） | Windows：`cleanup_frames('TESTVIDEO01')` 對 `testVideo01/` → 回 2、目錄消失（測試 `test_cleanup_consistent_on_case_insensitive_fs` 會先探測 FS 是否大小寫不敏感，再分別斷言 2/0 → 在 Windows/macOS/Linux 三種 FS 上都成立）。Linux（大小寫敏感）：`resolve()` 不會命中，`is_dir()` False + 舊結構 glob 大小寫敏感 → 乾淨的 0，不會誤刪。**三平台行為一致** |
| Whisper 缺金鑰明確錯誤 + strip + 截斷（`app.py:313-318`、`:349`） | `(request.whisper_api_key or "").strip() or os.getenv(...)`；`use_ai_transcription and not whisper_api_key` 直接 raise，訊息中英分明確寫出「前端未填，backend/.env 也沒有 OPENAI_API_KEY」；raise 位置在內層 `try` **之前**，所以不會被 `except` 吞掉、會正確讓 job 標 `FAILED`（訊息經 `處理失敗: …` 包裝後直接顯示給使用者） |
| 字幕／影格錯誤訊息中文化（`app.py:389-391`、`:472-475`） | 兩處都改成可直接操作的中文（「請改勾『使用 AI 生成字幕』或指定字幕語言」），不再出現「請勾選你已經勾了的東西」那種誤導 |
| `video_slots` import 移到頂部 + `_reset_for_tests`（`app.py:23`、`video_slots.py:26`） | import 群已回到檔案頂部（在任何執行語句之前），E402 消失；`_reset_for_tests` 私有命名 + docstring 標明「Do not use in production」 |
| 測試補大小寫、link-to-other-video、FromPublic mock 隔離（`tests/test_guards.py:42-52, 118-152`） | 大小寫測試用 FS 探測自我調整；`link-to-other-video` 斷言 `testVideo01` 的影格仍在（真的把 name/parent 語意釘住）；`FromPublicTests` 改 `mock.patch.object(paths, "PROJECT_DIR"/"STORAGE_DIR")` + `tempfile.mkdtemp`，**完全不碰正式 storage** |
| `frames_skipped` 前端顯示（`SlideViewer.js:207`） | 顯示在「第 N 張，共 M 張」後方；`undefined > 0` 為 false，舊資料不會出現 `false` 字樣。後端已實測：新產生的 `storage/results/KPwutmXXCRA.json` 內 `result.frames_skipped = 0` 確實存在 |
| README 補測試指令／金鑰信任模型／部分失敗已知限制（`README.md:302-310, 332-336`） | 三者都到位，且與程式行為一致 |

沒有觀察到任何新問題或行為退化：`video_id` 白名單、`from_public` 三道檢查、`cleanup_frames` 的 11 碼 + `resolve` 例外保護 + `is_symlink`/`parent`/`casefold` 三重守衛全部保留；`is_valid_video_id` 仍是 `backend/paths.py` 單一來源，前端 `utils/videoId.js` 有「Keep in sync」註解。

### 2. 測試是否真的 hermetic → 是

- `CleanupTests`：`tempfile.mkdtemp(prefix="frames-test-")` + `FrameExtractor(output_dir=...)`，`tearDown` 整個刪除；`test_empty_timestamps_keep_old_frames` 用空 timestamps，**完全不會呼叫 ffmpeg**（不需要 ffmpeg 執行檔）。
- `FromPublicTests`：`tempfile.mkdtemp` 建出假的 `storage/temp/case/`，並用 `mock.patch.object` 暫時替換 `paths.PROJECT_DIR` / `paths.STORAGE_DIR`（`public_path` / `from_public` 是在呼叫時讀模組全域，所以 mock 有效），`tearDown` 先 `stop()` 再 `rmtree`；正式 `storage/` 完全沒被觸碰（實測跑完 `storage/temp` 只剩 `.gitkeep`）。
- `VideoSlotTests`：只操作行程記憶體中的 `set`，不碰檔案系統。
- junction 測試的清理：`finally` 內 Windows 用 `os.rmdir(link)`（移除 junction 本身，不會遞迴刪到目標）、POSIX 用 `unlink`，目標資料夾與影格都保留 → 不會誤刪真實資料；即使 `mklink` 失敗也是 `skipTest`，不會留下半成品（`tearDown` 的 `rmtree` 會收尾）。

### 3. 是否還有「高」或「中」等級問題 → 沒有

**結論：可以 commit。** 以下是全部剩餘的「低」，都不阻擋提交（建議列為後續 nice-to-have）。

---

## 低

### L1｜`backend/services/frame_extractor.py:5`／`import os` 已成死 import

- **問題**：改用 `casefold()` 之後檔案內已無任何 `os.` 呼叫（實測 grep 為空）。
- **建議**：刪掉這一行（與既有的 `io`、`Tuple` 未使用一起順手清）。

### L2｜`backend/app.py:314-318`／Whisper 缺金鑰的檢查發生在影片下載之後

- **問題**：這個檢查只依賴 `request`，卻排在 `download_video` 完成（`:301`）之後才執行，等於白白下載一次影片才報錯。
- **建議**：把它移到 `process_video()` 端點（可直接回 400，連 job 都不用建），或 `process_video_task` 最前面；順帶能讓「缺金鑰」不必占用 video slot。

### L3｜`frontend/src/components/VideoInput.js:245-247`／Whisper 的說明文字沒更新

- **問題**：仍寫「您的 API Key 僅用於此次請求，不會儲存於伺服器」，沒提到「留空時會改用伺服器 `backend/.env` 的 `OPENAI_API_KEY`」。
- **建議**：補一句「（留空則使用伺服器端設定的金鑰）」，與 README 的說明一致。

### L4｜`backend/app.py:919-924`／預設 `host="0.0.0.0"` + `reload=True`

- **問題**：README 已把它列為已知信任模型（R4 M3 的處理方式），但預設值仍讓整個區網可觸發任務、消耗 `.env` 的 OpenAI 額度；`reload=True` 也讓「同一支影片只能一個任務」的 slot 在檔案變更時整批消失。
- **建議**：預設改 `127.0.0.1`（一行），需要對外時再用環境變數開啟；`reload` 同樣改成環境變數控制。

### L5｜`backend/services/frame_extractor.py:315`／`casefold()` 的 Unicode 摺疊（理論性）

- **問題**：`casefold()` 會做完整 Unicode 大小寫摺疊（Kelvin sign `K` → `k`、`ſ` → `s`），因此一個「以 Unicode 異體字母拼成、摺疊後等於某個 11 碼 id」的目錄，會被視為該影片的資料夾而進入 `rmtree`。
- **為什麼**：需要在本機 `storage/frames/` 內刻意建立這種 11 字元目錄，blast radius 也只在那個目錄內，實務上不成立；提出來只是因為這裡的守衛是安全相關，值得留下判斷依據。
- **建議**：若要做到字面精確，可在 `casefold()` 比較前先確認 `video_id.isascii()`（已有白名單保證）並改用 `lower()`；或用 `os.path.normcase` 加上「FS 是否大小寫不敏感」的偵測結果來決定要不要比大小寫。現行寫法可接受。

### L6｜`backend/services/frame_extractor.py:326-331`／舊結構 glob 仍用 `except Exception`

- **問題**：新結構（`:138-141`）已收斂成 `except OSError`，舊結構刪除仍是 `except Exception`。
- **建議**：統一成 `except OSError`，讓「哪些失敗會被吞掉」的規則一致。

### L7｜`backend/tests/test_guards.py:42-52`／patch 用 `start()/stop()` 而非 `addCleanup`

- **問題**：若 `setUp` 在啟動第二個 patch 時失敗，第一個 patch 不會被 `stop()`（`unittest` 在 `setUp` 拋錯時不執行 `tearDown`），會污染後續測試的 `paths` 全域。
- **建議**：`self.addCleanup(patcher.stop)`，或 `with mock.patch.object(...)` 包住整個測試。

### L8｜`backend/services/frame_extractor.py:133`／部分失敗時仍不清舊影格（已知限制）

- **問題**：`if total_frames and len(frames) == total_frames` 是全有全無；只要有一個 timestamp 天生取不到畫面，每次重跑都少那張 → 舊孤兒檔永不清理。
- **為什麼**：這是刻意的安全取捨（寧留孤兒也不誤刪），README 已記錄為已知限制，故不阻擋。
- **建議**：未來改成「刪除 mtime 早於本次執行開始、且不在 `written_names` 內的檔案」，即可同時保有安全與整潔。

### L9｜commit 收尾／5 個 untracked 檔案要一起進版控

- **問題**：`backend/video_slots.py`、`backend/tests/`（`__init__.py` + `test_guards.py`；`__pycache__/` 已被 `backend/.gitignore` 忽略）、`frontend/src/utils/videoId.js`、`docs/code-review-2026-11-28-round2.md`、`-round3.md`、`-round4.md` 全是 untracked；`docs/code-review-2026-11-28.md` 這輪只改了一行（R1 文件的修復狀態表未反映 R4/R5 的結論）。
- **建議**：`git add -A` 後用 `git status --short` 覆核一次（確認沒有把 `storage/`、`backups/`、`.env` 帶進來），並在 commit message 列出「安全收斂 + 遷移腳本硬化 + 測試 + Whisper 金鑰回退」四個主軸。

---

## 提交前 checklist（建議）

1. `git add -A` → `git status --short`：確認只有上列 11 個 modified + 6 個 untracked，沒有 `storage/**`、`backups/`、`backend/.env`。
2. `cd backend && uv run python -m unittest discover -s tests -t .` → 13 tests OK（本輪已驗）。
3. `cd backend && uv run python tools/../tools/migrate_frames_to_subdirs.py`（dry-run）→ 應印 `moves planned : 0`、`json rewrites : 0`、`orphan frames : 0`，證明遷移已無待做事項。
4. commit message 建議：
   `🐛 fix: 收斂影格路徑與併發處理（video_id 白名單、cleanup 防誤刪、遷移腳本硬化、Whisper 金鑰回退）`
5. （可選）commit 後再把 L1–L7 當成獨立的 `chore:` 清掃。

---

## 五輪總結

- R1：H1（`video_id` 未驗證 → Windows 任意刪檔）已修；4 中 11 低。
- R2：H1 確認關閉；新增 6 中（junction 等值路徑、併發互刪、前端 400 卡死、舊備份未忽略、備份可覆寫、壓縮失敗無痕）。
- R3：M1/M2/M5/L2-L3/L6-L8/L10-L11 修好；新增 3 中（大小寫部分刪除、空 timestamps 清空、測試未釘住關鍵防線）。
- R4：上述修好，但大小寫只在 Windows 生效、Whisper 靜默降級；4 中 9 低。
- R5（本輪）：**0 高 0 中**，9 低（皆為死 import、訊息/文件、預設 host、理論性 Unicode 摺疊、已知限制與 commit 收尾）。13 項測試 hermetic 且全綠。

**可以 commit。**
