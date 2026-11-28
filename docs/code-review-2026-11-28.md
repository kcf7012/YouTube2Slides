# 影格子資料夾 + 遷移腳本 Code Review

- 日期：2026-11-28
- 基準：main HEAD `d0cb126`，base `f5591f5`
- 審查範圍：`2e7ef80`（影格改為每支影片一個子資料夾）、`d0cb126`（遷移腳本與 .gitignore）
- 審查方式：讀 `git show 2e7ef80`、`git show d0cb126`，比對 `backend/app.py`、`backend/paths.py`、`backend/services/frame_extractor.py`、`frontend/src/components/SlideViewer.js`、`tools/migrate_frames_to_subdirs.py`、`.gitignore`、`starlette/routing.py`、`uvicorn/protocols/http/*`，並對現有 storage 做唯讀檢查（未修改任何檔案；只跑過遷移腳本的 dry-run）。

## 實測資料狀態（唯讀）

- `storage/results/*.json` 共 6 筆、2010 張影格，**0 張路徑失效、0 個反斜線路徑**，遷移確實生效。
- `storage/frames/` 只剩 `.gitkeep`，無殘留扁平影格。
- `storage/frames-migration-20261128-190640.log` 存在（已被 `*.log` 忽略）；遷移備份已移至 `backups/results-20261128-190640/`。舊位置 `storage/results-backup-*/` 的忽略規則已補回（見第二輪 M4）。
- 舊 result JSON 原貌為 `..\storage\frames\{video_id}_frame_0001_11.98s.jpg`；新 JSON 為 `storage/frames/{video_id}/frame_0001_6.62s.jpg`（`C2zXbxPzqu4` 是改動後才處理的，檔名已無 video_id 前綴）。
- 遷移腳本重跑 dry-run 輸出：`flat frame files : 1`（實際是 `.gitkeep`）、`moves planned : 0`、`json rewrites : 0`。

---

## 高

### H1｜`backend/app.py:814-831`（搭配 `backend/services/frame_extractor.py:283-295`）／`video_id` 未驗證就被拼進檔案路徑，Windows 上可造成專案內任意目錄的檔案被刪除

- **問題**：`DELETE /api/video/{video_id}` 直接把 URL 參數傳給 `cleanup_frames(video_id)`，函式內 `self.output_dir / video_id` 後立刻 `glob("*")` 逐一 `unlink()`。Starlette 的 `str` 轉換器 regex 是 `[^/]+`（`starlette/routing.py:137`），但 **uvicorn 會先 `unquote` 整個 path**（`uvicorn/protocols/http/h11_impl.py:201`、`httptools_impl.py:259`），所以 `%5c` 這種編碼會變成真正的反斜線，且不含 `/` 因此能通過路由匹配。
- **為什麼**：實測 `FRAMES_DIR / '..\..\backend'` 在 Windows 上 `is_dir=True`（解析為 `C:\...\storage\frames\..\..\backend`）。也就是說 `DELETE /api/video/..%5c..%5cbackend` 會進入「新結構」分支，把 `backend/` 底下所有檔案（`app.py`、`services/*.py`、`.env`…）全部 `unlink`，只有子目錄會失敗。`video_id="."` 會刪掉 `storage/frames/.gitkeep`；`video_id=".."` 會刪 `storage/` 頂層檔案（含 migration log）。本服務沒有認證且 `allow_origins=["*"]`。POSIX 上因反斜線是檔名字元，傷害僅限 `.` / `..`（等於 `frames/` 或 `storage/` 上一層）。
- **附帶**：`app.py:831` `VIDEOS_DIR / f"{video_id}.mp4"` 與 `app.py:838` 字幕 glob 同樣可被 `..\..\x.mp4` 帶出目錄；`app.py:772-783` 的 `download-frames` 同源（可列舉／打包專案內任意目錄的 jpg）。
- **建議**：入口處用 `re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id)` 擋掉（YouTube ID 就是這個字元集）；`cleanup_frames` 內再加縱深防禦：`Path(video_id).name == video_id`、`video_id not in {".", ".."}`、`(FRAMES_DIR / video_id).resolve().is_relative_to(FRAMES_DIR.resolve())`；且不要對整個目錄 `glob("*")`，改成 `glob("frame_*.jpg")` + `glob("*.png")`。

---

## 中

### M1｜`backend/services/frame_extractor.py:89-96`／重新處理同一支影片時不清空該影片資料夾，孤兒影格永久累積

- **問題**：`video_dir.mkdir(parents=True, exist_ok=True)` 之後直接寫入 `frame_{i+1:04d}_{timestamp:.2f}s.jpg`，沒有先清掉舊檔。字幕斷行策略／AI 翻譯變動會讓 timestamp 改變 → 舊檔名不同 → 新舊並存。
- **為什麼**：孤兒檔永遠不會被 result JSON 引用，但會被 `app.py:778-783` 的 `download-frames`（純目錄列舉）一起打包給使用者，且只有呼叫 DELETE 端點才會清掉，磁碟只增不減。
- **建議**：擷取前先 `for f in video_dir.glob("frame_*.jpg"): f.unlink()`，或先寫到暫存目錄再整體替換。

### M2｜`backend/paths.py:33-35` `from_public()`（本 commit 在 `app.py:573` 首次使用）／新 API 完全不驗證輸入

- **問題**：`PROJECT_DIR / rel_path` 沒有處理 `\`、沒有拒絕絕對路徑、沒有拒絕 `..`。傳入舊格式 `..\storage\frames\x.jpg` 時，Windows 會解析成專案**上一層**的 `storage\frames\x.jpg`（Windows 路徑把反斜線當分隔符且 `..` 會被 API 正規化），POSIX 則變成含反斜線的單一檔名 → 不存在。
- **為什麼**：目前唯一呼叫點 `app.py:573` 只處理「剛擷取」的新格式路徑，所以**現在不可達**；但 `compress_frame` 的例外是 raise 上去的（`frame_extractor.py:204`），一旦哪天有人拿 JSON 內的路徑回呼，整個 job 會直接 `failed`，而不是跳過單張。等於把「舊格式相容」的保證押在呼叫端自律。
- **建議**：`from_public` 內 `rel = rel_path.replace("\\", "/")`、拒絕 `Path(rel).is_absolute()` 與任何 `..` 段，回傳 `resolved` 後 assert 在 `STORAGE_DIR` 之內；`app.py:573` 改成 try/except 單張跳過。

### M3｜`tools/migrate_frames_to_subdirs.py:75-84`／孤兒扁平檔會被「復活」搬進新資料夾

- **問題**：第二輪用檔名前綴 `_frame_` 猜 `video_id`，把「沒有 result 引用」的扁平檔搬進 `FRAMES/{video_id}/`。但新格式檔名已去掉 video_id 前綴，所以這些過期影格不會被覆蓋，只會並存於資料夾中。
- **為什麼**：遷移後資料夾裡會混入不被引用、UI 看不到但 `/storage` 直連得到、且會被 ZIP 打包的過期影格——正是 M1 的來源。不刪檔本身是對的，但「搬到使用中的資料夾」等於製造混亂。
- **建議**：孤兒檔改搬到 `storage/frames/_orphans/`（或 `storage/orphan-frames/`），或加 `--include-orphans` 旗標並預設只列出不動。

### M4｜`tools/migrate_frames_to_subdirs.py:99-102`／備份與 log 放在 `storage/` 內，等於透過 `/storage` 靜態掛載對外公開

- **問題**：`app.py:83` `app.mount("/storage", StaticFiles(directory=str(STORAGE_DIR)))` 公開整個 storage；`storage/results-backup-<timestamp>/*.json`（完整標題、大綱、字幕）與 `frames-migration-*.log`（檔名清單）都可被 `GET /storage/results-backup-.../C2zXbxPzqu4.json` 讀取。
- **為什麼**：本機工具風險低，但任何網頁（CORS `*`、無認證）都能讀；且備份會無限累積。
- **建議**：備份改放專案根的 `backups/`（並同步 `.gitignore`），或至少別放在被 mount 的 `storage/` 底下。

---

## 低

### L1｜`tools/migrate_frames_to_subdirs.py:86`／`flat frame files` 統計把 `.gitkeep` 算成影格

- **問題**：`sum(1 for p in FRAMES.iterdir() if p.is_file())` 把 `.gitkeep` 也算進去。實測輸出 `flat frame files : 1`，但實際上 `storage/frames/` 一張扁平影格都沒有。
- **為什麼**：會誤導使用者以為還沒遷移完，重複執行 `--apply`。
- **建議**：`if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png"}`。

### L2｜`tools/migrate_frames_to_subdirs.py:99-101`／同一秒重跑 `--apply` 會炸

- **問題**：備份名只到秒，`shutil.copytree(RESULTS, backup)` 沒有 `dirs_exist_ok=True` → 第二次（同秒）`FileExistsError`，且是在「已算出 moves 之後」才炸。
- **為什麼**：使用者會看到 traceback 而非明確指引，且無法判斷是否已部分執行。
- **建議**：加 `dirs_exist_ok=True`，或時間戳加毫秒／序號。

### L3｜`tools/migrate_frames_to_subdirs.py:111-112`／results JSON 非原子覆寫

- **問題**：`path.write_text(...)` 直接截斷後寫；中斷會留下半截 JSON，`app.py:120-135` `load_all_results()` 會印錯誤並跳過該筆。
- **為什麼**：該影片從歷史消失（備份還在，但使用者不會知道）；`json.loads` 在 `--apply` 前若遇到壞檔也是直接 traceback。
- **建議**：寫 `*.json.tmp` 後 `os.replace()`；並在 `--apply` 前先把解析錯誤的檔案列出來。

### L4｜`tools/migrate_frames_to_subdirs.py:54`／public path 前綴硬編碼 `storage/frames/`

- **問題**：`new_path = f"storage/frames/{video_id}/{name}"` 與 `paths.public_path()` 重複實作。
- **為什麼**：storage 若改名或改位置（`paths.py` 已是唯一來源），兩邊就會不一致。
- **建議**：`new_path = (target.relative_to(ROOT)).as_posix()`。

### L5｜`tools/migrate_frames_to_subdirs.py:39,76`／缺目錄存在性檢查與「引用但找不到檔」的靜默

- **問題**：`RESULTS` 不存在 → `RESULTS.glob` 靜默 0 筆（看起來「沒東西要遷」）；接著 `FRAMES.iterdir()` 直接 `FileNotFoundError` traceback。反之，result 引用但實體檔已不存在時完全沉默。
- **為什麼**：使用者無法分辨「已完成」「資料夾不存在」「影格已遺失」。
- **建議**：開頭檢查兩個目錄並給人話錯誤；另列出「有引用但找不到檔案」的影格。

### L6｜`backend/services/frame_extractor.py:292-295`／`rmdir()` 靜默 `pass`，`glob("*")` 對子目錄會失敗

- **問題**：目錄內若有子目錄（例如手動分類）或被 Windows 鎖檔，`unlink()` 丟 `IsADirectoryError`/`PermissionError` 只印警告，`rmdir` 失敗直接吞掉。
- **為什麼**：留下半空的目錄殼，且刪除數量統計會低估。
- **建議**：`shutil.rmtree(video_dir, ignore_errors=True)`（前提是 H1 的路徑驗證先做好）。

### L7｜`backend/services/frame_extractor.py:113` + `backend/paths.py:26`／`public_path()` 的 `resolve().relative_to(PROJECT_DIR)` 可能丟 `ValueError`

- **問題**：`path.resolve()` 會解析 symlink，再要求位於 `PROJECT_DIR` 之下。
- **為什麼**：若 `storage/` 被 symlink 到專案外（macOS `/tmp`、外接碟、iCloud 最佳化目錄），`relative_to` 會 raise → 整個 job failed。舊寫法（直接組 `FRAMES_DIR / filename`）沒有這個風險。
- **建議**：fallback 到 `os.path.relpath`，或在 `paths.py` 明確規定 storage 不可外連。

### L8｜`frontend/src/components/SlideViewer.js:51,223,267`／舊格式可讀性靠瀏覽器 URL 正規化

- **問題**：舊 path `..\storage\frames\x.jpg` 經 `.replace(/\\/g,"/")` 變成 `http://localhost:8000/../storage/...`，是靠瀏覽器把 `..` 正規化掉才正確（實測 `new URL()` 會正規化成 `/storage/...`）。
- **為什麼**：這是隱性依賴；任何不正規化的 client（proxy `--path-as-is`、未來改走字串拼接的 fetch）就會 404。遷移後已無此類路徑，但相容性沒有寫進契約。
- **建議**：前端把 `frame.path` 一律當「專案根相對路徑」處理（`new URL(frame.path, API_BASE_URL + '/')` 或剝掉開頭 `../`），別依賴瀏覽器修正。

### L9｜`backend/services/frame_extractor.py:108`（既有問題，非本次引入）／`size_bytes` 是壓縮前大小

- **問題**：先 `stat()` 記大小，之後 `app.py:573` 才 `compress_frame` 原地覆寫。
- **為什麼**：JSON 內 `size_bytes` 與實際檔案不符。本次同時動了這兩段，順帶記錄。
- **建議**：壓縮後重抓 `stat()`。

### L10｜`backend/app.py:783` vs `frame_extractor.py:298`／新舊格式 glob 寬度不一致

- **問題**：`download-frames` 舊結構 fallback 抓 `{video_id}_*.jpg`（更寬），`cleanup_frames` 只抓 `{video_id}_frame_*.jpg`。
- **為什麼**：若哪天出現 `{video_id}_thumb_*.jpg`，會被下載但不會被刪。目前無實際檔案符合，屬一致性問題。
- **建議**：兩邊統一用同一組 pattern（或抽成 `frame_patterns(video_id)`）。

### L11｜文件與測試缺口

- **問題**：`README.md` / `docs/` 完全沒提到 `tools/migrate_frames_to_subdirs.py`（`grep -rn "migrate_frames" --include=*.md` 零命中）；`tests/` 目錄不存在，本次改動無任何自動化測試。
- **為什麼**：使用者升級後若已搬檔只會看到破圖，卻不知道要跑腳本；清理邏輯沒有回歸保護。
- **建議**：README 加「升級：先 dry-run 再 `--apply`」，並補 `cleanup_frames` 單元測試（含 `video_id=".."` 的負向案例）。

---

## 逐項回覆指定重點

1. **舊扁平影格與舊 result JSON 是否仍可讀？** 是。`cleanup_frames` 兩個分支、`download-frames` 兩段 fallback、前端三處都用 `frame.path`，且舊 `..\storage\...` 在瀏覽器會被正規化成 `/storage/...`（已驗證）。**破口**是 M1/M3：重複處理 + 遷移腳本會讓過期影格混入新資料夾；以及 L8 的隱性依賴。
2. **`cleanup_frames` 誤刪／漏刪**：新結構會 `glob("*")` 無差別刪除 → 配合 H1 是誤刪主因；`video_id=""` 走不到（路由不會匹配空段），但 `.` / `..` / `..\..\x` 走得到。漏刪：目錄內子目錄與鎖檔只印警告（L6）。
3. **遷移腳本**：不刪檔（正確）、有備份（正確，但位置對外公開 M4）、重複執行安全（第二次 dry-run 實測 `moves 0 / rewrites 0`；`--apply` 同秒重跑會炸 L2）。JSON 結構假設 `data["result"]` 與本專案寫入格式一致、`video_id` 取 `result` 或頂層都對，但缺目錄／解析錯誤處理（L3/L5）。
4. **Windows / macOS 路徑**：`public_path` 產 posix 路徑 → 好；`from_public` 不處理反斜線（M2）；遷移腳本用 `as_posix()` → 好；`cleanup_frames` 的 glob 在 macOS 上遇反斜線 video_id 無害（反斜線是檔名字元），Windows 才是災難（H1）。
5. **`app.py:573` `from_public(frame['path'])`**：對新格式正確（`public_path` → `from_public` 互為反函式）；對舊格式不正確（反斜線 + `..` 會指到錯位置或直接 raise），只是實務上不會走到，風險見 M2。

---

## 修復狀態（2026-11-28 稍晚）

| 項目 | 狀態 | 處理 |
|---|---|---|
| H1 | ✅ 已修 | `video_id` 在 DELETE / download-frames 入口以 `^[A-Za-z0-9_-]{11}$` 驗證；`cleanup_frames` 內再加檔名、`.`/`..`、resolve containment 檢查，改用 `rmtree` |
| M1 | ✅ 已修 | 擷取前清掉該影片資料夾的 `frame_*.jpg` / `*.png` |
| M2 | ✅ 已修 | `from_public()` 拒絕空字串、絕對路徑、`..` 與 storage 外的路徑；單張壓縮失敗改為記錄後跳過，並更新 `size_bytes` |
| M3 | ✅ 已修 | 孤兒檔預設不搬，需 `--include-orphans` |
| M4 | ✅ 已修 | 備份改放專案根 `backups/`，`.gitignore` 同步；既有備份已移出 `storage/` |
| L1–L5 | ✅ 已修 | 統計只算圖片、`dirs_exist_ok`、原子寫入、`relative_to(ROOT)`、目錄與遺失檔檢查 |
| L6 | ✅ 已修 | 使用 `shutil.rmtree(ignore_errors=True)` |
| L8 | ✅ 已修 | 前端新增 `assetUrl()`，主動去掉 `../` 與反斜線 |
| L9 | ✅ 已修 | 壓縮後重抓 `stat().st_size` |
| L7 | ⏳ 未修 | storage 若 symlink 到專案外仍可能失敗，目前視為不支援 |
| L10 | ⏳ 未修 | 新舊 glob 寬度不一致，無實際檔案受影響 |
| L11 | 部分 | README 已補遷移說明；仍無 `tests/` |

## 後續輪次

第二到第五輪的審查與修復見 `docs/code-review-2026-11-28-round2.md` 至 `-round5.md`。

## 修復優先序

1. H1（安全，Windows 可刪檔）
2. M1（資料整潔，磁碟只增不減）
3. M2（API 契約硬化）
4. M3 / M4（遷移策略與備份位置）
5. L1-L5（腳本小修）
6. L6-L11（清理健壯性、文件、測試）
