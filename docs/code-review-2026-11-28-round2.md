# 第二輪 Code Review — `fix/security-path-and-cleanup`

- 日期：2026-11-28（第二輪）
- 分支：`fix/security-path-and-cleanup`
- 審查 commit：`a06a2d2`（video_id 驗證、cleanup/from_public 收緊、擷取前清空）、`c56e7ee`（遷移腳本硬化、備份位置）、`f0f9d61`（文件）
- 前一輪報告：`docs/code-review-2026-11-28.md`（基準 `d0cb126`）
- 審查方式：唯讀（未修改／新增／刪除任何檔案，未開 subagent）。讀 `git show` 三個 commit，實際檢查目前工作樹與 storage 現況；所有「實測」均為唯讀的 Python 求值或 `git` 查詢。

**結論先講**：H1 這一輪**確實被關閉**（17 種繞過嘗試全部落空，兩個入口都驗證）。但這輪引入 **1 個資料層面的新風險（備份可被覆寫）**、**1 個前端刪除流程退化**、以及**清理邏輯在 symlink/junction 下的殘留破口**。

---

## 高

**無。** H1 已關閉，證據見下節。

---

## H1 驗證：繞過嘗試矩陣

`backend/app.py:102-108`

```python
VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")
def is_valid_video_id(video_id: str) -> bool:
    return bool(VIDEO_ID_PATTERN.fullmatch(video_id or ""))
```

入口覆蓋：`app.py:783`（`GET /api/video/{video_id}/download-frames`）、`app.py:835`（`DELETE /api/video/{video_id}`）。`grep "@app\."` 確認整份 app 只有這兩條路由帶 `{video_id}`；`save_result_to_file` 的 `video_id` 來自 `video_info['id']`（yt-dlp，伺服器端），不可由使用者指定。

實測（`re.fullmatch`）：

| 嘗試 | 輸入 | 結果 |
|---|---|---|
| 正常 | `C2zXbxPzqu4` | 通過 |
| 換行結尾（`$` 的經典坑） | `C2zXbxPzqu4\n` | 擋下（`fullmatch` 要求整串匹配） |
| 結尾空白 / tab | `C2zXbxPzqu4 `、`C2zXbxPzqu4\t` | 擋下 |
| URL 編碼穿越 | `..%5c..%5cbackend` | 擋下 |
| 反斜線穿越 | `..\..\backend` | 擋下 |
| 單層 | `.`、`..` | 擋下 |
| 長度 | `ABCDEFGHIJK` / `ABCDEFGHIJKL` | 通過 / 擋下 |
| 全形 CJK | `ｄｋＨｍＥＯｅｗｃＦＥ` | 擋下 |
| Unicode 羅馬數字 C | `Ⅽ2zXbxPzqu4` | 擋下 |
| NUL | `dkHmEOewcFE\x00` | 擋下 |
| 零寬 / NBSP | `\u200b`、`\u00a0` | 擋下 |
| 結尾斜線 | `C2zXbxPzqu4/` | 擋下 |
| 極長（50,000 字元） | `C2zXbxPzqu4` + `x`*50000 | 擋下（單一字元類 + 固定 `{11}`，無回溯風險，線性時間） |

**替代分隔符／短檔名／裝置名**：8.3 短檔名一定含 `~` 與 `.`，裝置名（`CON`/`NUL`/`COM1`）≤ 4 字元，兩者都不可能是「11 碼 `[A-Za-z0-9_-]`」。大小寫不敏感（Windows/macOS）只會對到同一支影片的資料夾，屬預期行為。

→ **H1 關閉。** 但清理函式本身還有一個等值路徑破口（見 M1）。

---

## 中

### M1｜`backend/services/frame_extractor.py:293-301`／containment 檢查允許「等於 base_dir」與「指向同層另一支影片」，`rmtree` 可能刪掉整個 `frames/`

- **問題**：`video_dir = (self.output_dir / video_id).resolve()`，接著只檢查 `video_dir.is_relative_to(base_dir)`。實測 `Path('C:/a/b').is_relative_to(Path('C:/a/b'))` **回傳 True**——也就是「自己」也算「在裡面」。若 `storage/frames/{video_id}` 是指向 `frames/` 本身的 junction/symlink（Windows junction 或 POSIX symlink），`resolve()` 後等於 `base_dir`，於是 `rglob("*")` 數完所有影片的影格後 `rmtree(base_dir)` **刪掉全部影格**。若指向同層另一支影片（`frames/A` → `frames/B`），則是刪掉 B 的全部影格而留下 A 這個 link。
- **為什麼**：這正是上一輪 H1 想消滅的破壞半徑，只是入口從 HTTP 換成檔案系統。遠端不可達（`video_id` 已被白名單鎖住），但本機 symlink/junction 是常見操作（例如把某支影片的影格目錄結到外接碟或測試用別名），一旦存在，一次正常的 DELETE 就會波及無關資料，而 API 還會回報「刪除成功 N 張」。
- **建議**：把 containment 收成「必須是 base_dir 的直接子項且不等於 base_dir」：

  ```python
  if video_dir == base_dir or video_dir.parent != base_dir:
      return 0
  ```

  這樣同時封掉 junction→同層其他影片與 junction→frames 自身兩種情況。

### M2｜`backend/services/frame_extractor.py:94-98`（搭配 `app.py:200-260` 無任務鎖）／擷取前清檔會讓「同一支影片的併發任務」互相毀滅，且清檔失敗會直接讓 job 掛掉

- **問題**：`extract_frames_batch()` 一進來就 `glob("frame_*.jpg")` + `unlink(missing_ok=True)`。`process_video()` 沒有任何 per-video 鎖或去重，兩個 POST 對同一 URL 會產生兩個 job，第二個 job 會刪掉第一個 job 剛寫好的影格。
- **為什麼**：三種具體後果——(a) 先跑的 job 之後 `compress_frame` 找不到檔 → 只印 WARN，結果 JSON 指向已被刪除的檔案 → 該筆歷史永久破圖；(b) 兩次的 timestamp 不同 → 檔名不同 → 資料夾裡兩套影格互混；(c) Windows 上若另一個 job 正持有檔案控制代碼，`unlink` 會丟 `PermissionError`，而這幾行**在 `try/except` 之外**，所以整個 job 直接 `failed`（`missing_ok=True` 只豁免 `FileNotFoundError`）。另外，清檔發生在擷取**之前**：若這次擷取全數失敗，舊影格已經沒了，而舊 result JSON 還指著它們。
- **建議**：改成「每 job 一個暫存子目錄（`frames/{video_id}/.tmp-{job_id}/`）→ 全部成功後再 `os.replace` 換上」，或至少加一把 per-`video_id` 的 `threading.Lock`；清檔搬到「擷取成功後」執行，並把 `unlink` 包進 try/except。

### M3｜`frontend/src/components/Sidebar.js:77-107`（配合 `backend/app.py:835`）／400 讓「沒有合法 videoId」的歷史項目永遠刪不掉

- **問題**：`deleteHistoryItem` 的 id 來源是 `item.videoId || item.result?.video_id || item.jobId`，最後一項是 **UUID（36 字元）**。舊版後端對任何 id 都回 200（`deleted` 全 0），所以本地清理照樣進行；現在回 **400**，`await deleteVideo()` 進 catch → `alert('刪除檔案失敗')` → **`deleteHistoryItemStorage()` 永遠不會執行**，該筆項目卡在側邊欄。`clearAllHistory`（`Sidebar.js:116-131`）會把它算成 `failedCount`，但仍清掉 localStorage 並移除 `lastHistorySync` → 下次 `syncHistoryFromBackend()` 又把它同步回來。
- **為什麼**：後端收緊是對的，但前端把「後端清理」當成「本地清理」的前置條件，兩者的失敗語意沒有分開。這是這輪唯一直接影響使用者的行為退化。
- **建議**：前端把 400/404 視為「後端已無可刪」而繼續清理本地（只對 5xx 才中止）；或在後端把「無效 id」回 200 但 `deleted.frames=0, invalid=true`。長線做法是歷史項目一律以 11 碼 videoId 為鍵。

### M4｜`.gitignore:68-69`／移除 `storage/results-backup-*/` 讓舊備份目錄變成未忽略

- **問題**：規則從 `storage/results-backup-*/` 換成 `backups/`。跑過**第一版**腳本的人，`storage/results-backup-<stamp>/` 還在硬碟上，而 `storage/results/**` 只涵蓋 `storage/results/` 子目錄，蓋不到 `storage/results-backup-*`。實測 `git check-ignore` 對該路徑已無匹配。
- **為什麼**：該目錄裝的是完整 result JSON（標題、字幕全文、AI 大綱）。`git add -A` / `git add .` 會把它們一起入庫，屬於一次手滑就外洩內容的類型。本機的那份已被人工搬到 `backups/`（`backups/results-20261128-190640/` 內是遷移前快照，仍帶 `..\storage\` 反斜線路徑），但**腳本本身沒有搬移舊備份的能力**，其他使用者不會自動受益。
- **建議**：兩條規則並存一個版本週期（`storage/results-backup-*/` + `backups/`），或在腳本啟動時偵測舊備份目錄並提示。

### M5｜`tools/migrate_frames_to_subdirs.py:128-131`／秒級時間戳 + `dirs_exist_ok=True`：同一秒重跑會把「遷移前」備份覆蓋成「遷移後」內容

- **問題**：`stamp` 只到秒，`shutil.copytree(RESULTS, backup, dirs_exist_ok=True)` 遇到同名目錄會**覆寫**目標檔。上一輪的 L2（同秒重跑 crash）是修好了，但代價是「靜默合併／覆蓋」。
- **為什麼**：備份是唯一回滾點。第二次 `--apply` 在同一秒內（腳本或 CI 連續呼叫）會把已被改寫的 JSON 覆蓋掉原始快照，之後就無法還原成舊格式；而使用者看到的是 `backup created`，不會察覺。
- **建議**：時間戳加微秒（`%Y%m%d-%H%M%S-%f`），或 `if backup.exists(): raise SystemExit("backup exists")`；要保留 `dirs_exist_ok` 就明確加 `--overwrite-backup` 旗標。

### M6｜`backend/app.py:581-589`／壓縮失敗整批靜默跳過，結果完全沒有痕跡

- **問題**：`except Exception` 只印 `[WARN]`，job 仍以 `completed` 結束，result JSON 與 `JobStatusResponse` 都沒有「N 張未壓縮」的欄位。而且這個 `except` 連 `from_public` 的程式性錯誤（`ValueError`、`KeyError`）也一併吞掉。
- **為什麼**：1080p 未壓縮影格（單張 200-300 KB × 最多 679 張）會直接送到前端並留在磁碟，使用者只覺得「變慢、變大」；而真正的 bug（例如路徑契約被改壞）會被靜默掩蓋，回歸時查不到。
- **建議**：只捕捉 `OSError`/`PIL.UnidentifiedImageError`；累計 `frames_compressed` / `frames_skipped` 寫進 result 與 job message；`from_public` 的 `ValueError` 應該讓 job 失敗（那是資料一致性問題，不是圖片問題）。

---

## 低

### L1｜`backend/services/frame_extractor.py:300-301`／`deleted_count` 先數後刪，回報值會說謊

- **問題**：`sum(... rglob if is_file())` 先把數量算好，再 `rmtree(ignore_errors=True)`。`rglob` 也會穿過子目錄裡的 symlink 計數（`is_file()` 跟隨連結），但 `rmtree` 只會 unlink 連結本身。
- **為什麼**：Windows 上被鎖檔時檔案實際沒刪，API 卻回報已刪除；前端顯示的「已刪除 N 張」不可信。
- **建議**：改成 `rmtree` 後比較目錄是否消失，或逐檔刪除並計成功數。

### L2｜`backend/services/frame_extractor.py:304`／舊結構只清 `{video_id}_frame_*.jpg`（上一輪 L10 未修）

- **問題**：`download_all_frames`（`app.py:799`）抓的是 `{video_id}_*.jpg` + `*.png`，範圍更寬。
- **為什麼**：若出現 `{video_id}_thumb_*.jpg` 或 `.png`，會被 ZIP 打包但永遠刪不掉（漏刪）。
- **建議**：兩邊共用同一組 pattern（或抽成 `frame_patterns(video_id)`）。

### L3｜`backend/paths.py:42-47`／`from_public` 允許目錄本身與 Windows drive-relative 前綴

- **問題**：實測結果——正常新舊格式通過；`../storage/...`、`..\storage\...`、`storage/../backend/app.py`、`/etc/passwd`、`.`、`""` 全部 raise；但 `from_public("storage")` **回傳 storage 目錄本身**（沒有「必須是檔案」的檢查），`from_public("C:storage/x")` 也被接受（`Path('C:storage/x').is_absolute()` 為 False，join 後落在專案內，因此安全）。`C:\x`、`D:...` 都被擋。
- **為什麼**：**誤傷檢查結論是不會誤傷**——`public_path()` 產出的一切（`storage/frames|results|subtitles|videos/...`）都通過；舊 `../storage/...` 會被拒，但舊資料從不流進 `from_public`（唯一呼叫點是 `app.py:581`），而且它本來就會解析到錯位置，現在只是變成明確例外（再被 M6 吞掉）。行為改變點：回傳值從「未解析」變成「已 resolve」，對 compress 無影響。寬鬆處在於接受了目錄與 drive-relative 前綴。
- **建議**：加 `if not resolved.is_file(): raise`（或改名為 `from_public_file`），並在 docstring 註明「僅限 storage 之下」。

### L4｜`backend/services/frame_extractor.py:291`／`Path(video_id).name != video_id` 在 POSIX 不擋反斜線

- **問題**：POSIX 上 `Path('a\\b').name` 仍是 `a\b`，所以 `a\b` 這種 id 會通過這一關；後續 `resolve()` 落在 frames 內、目錄不存在 → 無事。
- **為什麼**：這道防線在 POSIX 只擋 `/` 與 `.`/`..`；目前有 11 碼白名單在前面兜著，屬縱深防禦的註解級別，但兩個入口的判斷不一致（一個用正則、一個用 path 語意）容易在重構時走鐘。
- **建議**：改成 `re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id)`，兩個入口共用同一個判斷。

### L5｜`tools/migrate_frames_to_subdirs.py:54,102`／JSON 內的 `video_id` 未驗證

- **問題**：`target = FRAMES / video_id / name` 直接吃 JSON 的值。POSIX 上 `video_id="a/../../evil"` 會在 `relative_to(ROOT)` 就 raise（規劃階段，尚未寫入，**fail safe**）；但 Windows 上 `video_id = "..\..\evil"` 經 join 後詞法路径仍以 storage 開頭，`relative_to(ROOT)` 會通過，於是 `--apply` 會 `mkdir` + `shutil.move` 到 storage 之外。
- **為什麼**：前提是能寫 `storage/results/*.json`（本機權限），故列低；但這正是腳本宣稱「不刪檔、只動 storage 內」的缺口。
- **建議**：套用同一個 11 碼正則，或 `Path(video_id).name == video_id` 且 `video_id not in {".", ".."}`。

### L6｜`tools/migrate_frames_to_subdirs.py:92`／`referenced` 是全域 basename 集合

- **問題**：新格式檔名（`frame_0001_6.62s.jpg`）跨影片不唯一，因此真正的孤兒扁平檔可能因為「別支影片的 result 引用了同名檔」而被誤判為已引用（`orphan_count` 少算、`--include-orphans` 也不會搬）。
- **為什麼**：孤兒預設不動，實害只有統計失真與「加了 `--include-orphans` 卻沒搬」的困惑。
- **建議**：改成 `{(video_id, name)}` 兩層集合。

### L7｜`tools/migrate_frames_to_subdirs.py:141-150`／原子寫入正確，但殘留 `.tmp` 無清理

- **問題**：`path.with_suffix(path.suffix + ".tmp")` → `X.json.tmp`，`os.replace` 正確。崩潰時留下的 `.tmp` 不會被 `load_all_results()`（`glob("*.json")`）撿到（好事），但會被 `/storage` 靜態掛載公開，且無清理機制。
- **為什麼**：無資料風險，只有檔案殘留與輕微資訊暴露。
- **建議**：`--apply` 開頭先清掉 `results/*.json.tmp`。

### L8｜`tools/migrate_frames_to_subdirs.py:124-132`／重跑 `--apply` 仍會產生空備份與空 log

- **問題**：第二次執行 `moves`/`rewrites` 都為 0，但仍會 `copytree` 一份新備份並寫一個空 log（同秒還會撞名，見 M5）。`backups/` 沒有保留策略。
- **為什麼**：無害但累積垃圾，長期會讓 `backups/` 變成第二個 storage。
- **建議**：`if not moves and not rewrites: print("nothing to do"); return`，並考慮保留最近 N 份。

### L9｜`docs/code-review-2026-11-28.md`（「實測資料狀態」段與修復狀態表 M4）／已與現況不符

- **問題**：文件仍寫「`storage/results-backup-20261128-190640/` 存在，且都被 `.gitignore` 命中」。
- **為什麼**：實測該目錄已不存在（被人工搬到 `backups/results-20261128-190640/`），且舊 ignore 規則已被移除，現在**不會**被命中。下一個 agent 照文件推論會得出錯誤結論。
- **建議**：更新為「備份已移至 `backups/results-<stamp>/`；舊 `storage/results-backup-*/` 不再被忽略（見 M4）」。

### L10｜`README.md:297-298`／與專案的 `uv run` 規則不一致

- **問題**：文件寫 `python tools/migrate_frames_to_subdirs.py`，但 `CLAUDE.md` 明訂「所有 Python 命令都必須使用 `uv run` 前綴」。同檔其他段落（第 271、278 行）用的是 `uv run`。
- **為什麼**：照抄的人可能在未啟用 venv 的環境直接失敗，或裝到全域環境。
- **建議**：統一成 `uv run python tools/migrate_frames_to_subdirs.py`。

### L11｜`backend/app.py:515`（既有、非本次 diff）／`request.translate_to` 未驗證就當檔名

- **問題**：`f"{video_id}.{request.translate_to}.translated.srt"`，`translate_to="x/../../evil"` 要穿越必須中間目錄 `{video_id}.x` 存在；實務上不存在 → `open()` 直接 `ENOTDIR` → job failed（fail closed，但可由 API 觸發失敗）。
- **為什麼**：與 H1 同類（使用者字串進路徑），只是這次沒被掃到；一旦有人先建了那個目錄就會變成真的穿越。
- **建議**：對 `translate_to` 加語言代碼白名單（例如 `^[A-Za-z-]{2,10}$`）。

### L12｜仍無 `tests/`（上一輪 L11 部分未修）

- **問題**：這輪新增的三道安全檢查（11 碼正則、containment、`from_public`）沒有回歸測試；`docs` 自己也標了「仍無 tests」。
- **為什麼**：下次重構很容易把 `fullmatch` 換成 `match`、把 `is_relative_to` 換成 `in`，而沒有任何測試會紅。
- **建議**：`test_paths.py`（`from_public` round-trip + 負向）、`test_cleanup.py`（新舊結構、`..`、symlink 等值案例）、`test_video_id.py`（上方繞過矩陣）。

---

## 逐項回覆指定重點

1. **H1 是否真的關閉 → 是。** 兩個入口都驗，17 種繞過嘗試全滅；`fullmatch` + `^...$` 在尾隨換行上也安全；無回溯風險。唯一殘留是同類問題的不同參數（L11）與 `/storage` 靜態掛載（既有）。
2. **cleanup 的 containment / rmtree → 遠端安全，本機 symlink 仍有破口（M1）**：解析後等於 `base_dir` 或指向同層另一支影片時會刪錯；8.3 短檔名與裝置名在 11 碼白名單下不可能成立；大小寫不敏感只會命中同一支影片（可接受）；`ignore_errors=True` 讓回報數量失真（L1）。
3. **`from_public` 是否誤傷正常資料 → 沒有。** 新格式全部通過；舊 `../storage` 被拒但本來就會解析錯，且不流進此函式；額外接受「storage 目錄本身」與 `C:storage/x`（後者仍落在 storage 內），屬寬鬆而非誤傷（L3）。
4. **擷取前清空 vs 併發 → 有衝突（M2）**，且是這輪新增的行為：併發任務互刪、Windows 鎖檔會讓 job 失敗、擷取全失敗時舊影格已先被刪。目前無任何任務鎖或去重。
5. **遷移腳本 → 主要硬化到位**：孤兒預設不動 ✅、備份移出 `/storage` ✅、原子寫入 ✅、目錄/遺失檔檢查 ✅、`relative_to(ROOT)` 取代硬編碼 ✅、統計只算圖片 ✅、重跑安全 ✅。殘留：備份可被同秒覆寫（M5）、舊備份規則被移除（M4）、`video_id` 未驗證（L5）、`referenced` 全域化（L6）、空跑仍建備份（L8）。
6. **新行為退化**：
   - 前端刪除被 400 卡死（M3，使用者可見）
   - 壓縮失敗靜默略過且無痕跡（M6）
   - 舊備份目錄不再被 gitignore（M4）
   - `size_bytes` 修正在邏輯上正確（壓縮後 `stat()`，且在 `Frame(**frame)` 之前），但**既有 JSON 仍是修正前的值**：實測 `C2zXbxPzqu4` 354 張、`soT6SuYzHiY` 679 張，`size_bytes` 與實際檔案全部不符。這不是 bug，是預期——只有重新處理過的影片才會正確；若在意舊資料可寫一次性重算腳本。
   - `assetUrl()` 對舊 `..\storage\...`、正常 `storage/...`、`undefined` 都安全（舊碼遇到 `undefined` 會 TypeError）。

---

## 修復優先序（第二輪）

1. M1（清理誤刪，blast radius = 全部影格）
2. M3（前端刪除卡死，唯一使用者可見退化）
3. M2（併發任務互刪影格）
4. M5（備份被覆寫，失去回滾點）
5. M4（舊備份未忽略，外洩風險）
6. M6（壓縮失敗需可觀測）
7. L3-L5（`from_public` 檔案檢查、影片 id 判斷統一）
8. L1-L2、L6-L12（回報準確性、文件一致性、測試）

---

第三輪 review（修正後的工作樹）見 `docs/code-review-2026-11-28-round3.md`。
