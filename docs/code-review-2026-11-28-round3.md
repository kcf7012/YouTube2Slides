# 第三輪 Code Review — 未 commit 的工作樹改動（相對 HEAD f0f9d61）

- 日期：2026-11-28（第三輪）
- 範圍：工作樹中尚未 commit 的改動（`git status` / `git diff`），目標是第二輪 M1–M6、L1–L12 的修正
- 前序報告：`docs/code-review-2026-11-28.md`（第一輪）、`docs/code-review-2026-11-28-round2.md`（第二輪）
- 審查方式：唯讀。僅讀 `git diff`、閱讀原始碼，並執行唯讀的 Python 求值；測試以 `PYTHONDONTWRITEBYTECODE=1 ./backend/.venv/Scripts/python.exe -m unittest discover -s tests -t .` 執行（7 項全過，執行後 `storage/frames` 無殘留）。

**總結論**：M1（junction）、M2（併發 slot）、M5（備份唯一性）、L3/L7/L8/L10/L11 都修對了，且修法比我原本建議的更保守（更好）。仍有 **3 個中**：**大小寫造成的部分刪除孤兒影格**（本輪新增檢查引入的副作用）、**空字幕會清空全部舊影格**、**最關鍵的兩項防線（M1/M2）完全沒有測試**。無高。

---

## 高

**無。**

---

## 中

### M1｜`backend/services/frame_extractor.py:300-306`（搭配 `backend/app.py:885-905`）／大小寫不同的 video_id 會「只刪一半」：results/video/字幕被刪、影格永久留成孤兒

- **問題**：`cleanup_frames` 用 `video_dir = raw_dir.resolve()` 後比對 `video_dir.name != video_id`。Windows／macOS 的 `Path.resolve()` 會**回報磁碟上的真實大小寫**（實測 `storage/frames/c2zxbxpzqu4`.resolve().name → `C2zXbxPzqu4`），所以只要請求帶的大小寫與資料夾不同，這三項檢查就全部判定為「不安全」→ `return 0`。但 `delete_video` 後續步驟（`app.py:888` 影片、`app.py:896` 字幕 glob、`app.py:902` results JSON）用的是**未 resolve 的字串路徑**，在大小寫不敏感的檔案系統上照樣命中（實測 `RESULTS_DIR/'c2zxbxpzqu4.json'.exists()` 為 True、`SUBTITLES_DIR.glob('c2zxbxpzqu4*.srt')` 命中 2 個檔）。
- **為什麼**：結果是「results JSON 已刪、影格還在」，API 還會回報 `deleted.frames = 0` 且整包 `message: deleted successfully`。歷史紀錄消失後就再也沒有人知道那些影格屬於誰，`storage/frames/{vid}/` 永遠無法透過 API 清掉（只能手動），而 `download-frames` 因為 400/id 不符也取不到。這是本輪**新增**的退化（`a06a2d2` 是 rmtree 已 resolve 的路徑，大小寫不同也會正確刪除）。
- **建議**：名稱比較改成大小寫不敏感（`os.path.normcase(video_dir.name) != os.path.normcase(video_id)`），或更簡單——`video_dir.parent == base_dir` 已經足以保證 containment，把 `name` 檢查改成「以 `base_dir / video_id` 為準，允許解析後大小寫不同」；`delete_video` 內其餘步驟也統一走 `from_public`/resolve 後的路徑，讓「有無檔案」與「能否刪除」的判斷一致。

### M2｜`backend/services/frame_extractor.py:133`／`timestamps` 為空時 `len(frames) == total_frames`（0 == 0）成立，會把該影片的全部舊影格清光

- **問題**：清檔條件是 `if len(frames) == total_frames:`，而 `total_frames = len(timestamps)`。若 `timestamps` 是空清單（`keyframe_timestamps` 由 `subtitle_processor.get_keyframe_timestamps()` 產生，字幕解析結果為 0 段時就是空的，`app.py:476-485` 仍會照常往下走），`frames` 也是空的，條件成立 → 進入清檔迴圈，把所有 `frame_*.jpg`/`*.png` 刪掉，然後 job 以 0 張影格「成功」結束。
- **為什麼**：這正是這個 guard 想防的資料損失，只是漏了「空集合也算全成功」這個邊界。實際情境：某影片先前處理成功，重跑時 yt-dlp 抓到空字幕（或字幕解析失敗），舊影格被刪、新結果 0 張 → 使用者失去可用資料且沒有錯誤訊息。
- **建議**：`if total_frames and len(frames) == total_frames:`；另外在 `timestamps` 為空時直接讓 job 失敗（0 張影格不該是成功狀態）。

### M3｜`backend/tests/test_guards.py`（整份）／最關鍵的兩項防線（M1 junction、M2 slot）完全沒有測試，刪掉也不會紅

- **問題**：測試只覆蓋 `is_valid_video_id`、`from_public`、`cleanup_frames` 的新結構刪除與 traversal 拒絕。把 `frame_extractor.py:304-309` 那三行 containment/symlink 檢查整段刪掉，7 項測試仍然全過——因為 `test_cleanup_rejects_traversal` 的 `.`/`..`/`..\..\backend` 是被 `is_valid_video_id`（`frame_extractor.py:296`）擋下的，根本走不到 containment。`acquire_video_slot`/`release_video_slot`（`app.py:106-118`，含 finally 釋放）也完全沒有測試。
- **為什麼**：L12 的目的就是防回歸，但這一輪風險最高的兩個修法（junction 等值路徑、slot 洩漏）恰好是唯一沒測到的部分；未來重構把 `parent != base_dir` 拿掉，CI 不會有任何反應。
- **建議**：補三類測試——(a) junction/symlink：用 `os.symlink`（POSIX）或 `mklink /J`（Windows，免管理員）建 `frames/<vid>` → `frames/` 與 `frames/<vid>` → `frames/<other>` 兩種，斷言 `cleanup_frames` 回 0 且目標未被動到；建不起來就 `skipTest`，不要靜默放過；(b) slot：`acquire` 兩次必須一 True 一 False、`finally` 後可再取得、`release` 對未持有的 id 是 no-op；(c) `from_public` 的 `C:storage/x`（drive-relative）與 symlink 指向 storage 外的案例。

### M4｜`backend/tests/test_guards.py:32-38, 62-70, 79-80`／測試不 hermetic：直接寫入正式 `storage/`，且依賴真實資料存在

- **問題**：`FromPublicTests` 與 `CleanupTests` 都在 `FRAMES_DIR / "testVideo01"`（= 正式的 `storage/frames/`）建檔再刪檔；`test_cleanup_rejects_traversal` 斷言 `(FRAMES_DIR/".gitkeep").exists()` 與 `(STORAGE_DIR/"videos").is_dir()`。
- **為什麼**：`testVideo01` 是**格式合法的 11 碼 ID**，若真實世界有這麼一支影片，`tearDown` 的 `rmtree` 會把它整批影格刪掉；`.gitkeep`/`storage/videos` 被其他流程動過（例如歷史上的 `video_id="."` bug）時，這個測試會以「cleanup 有問題」的錯誤訊息失敗，指向錯誤的方向。另外測試只能在具有 `ffmpeg`/`PIL` 的 `backend/.venv` 下執行（系統 Python 會 `ModuleNotFoundError: ffmpeg`），且沒有任何文件說明執行方式。
- **建議**：`FrameExtractor(output_dir=tempfile.mkdtemp())` + `tearDown` 清掉整個 temp 目錄，讓測試完全不碰 `storage/`；`.gitkeep`/`videos` 的斷言改成「在同一個 temp 目錄裡建 `.gitkeep` 與 `videos/`，斷言未被刪」；README 補一行 `cd backend && uv run python -m unittest discover -s tests -t .`。

---

## 低

### L1｜`backend/app.py:628-640`／`skipped_frames` 的訊息立刻被下一行覆蓋，使用者看不到

- **問題**：`if skipped_frames: log_job_progress(... message="影格最佳化完成，N 張未壓縮")` 之後緊接著 `log_job_progress(... progress=90, message="影格最佳化完成")`，第二行把 `job["message"]` 蓋掉。
- **為什麼**：`ProcessingStatus` 顯示的是 `job.message`，所以前端只會看到「影格最佳化完成」。訊息確實進了 `job["history"]`（`JobStatusResponse.history` 有回傳），但 `jobs` 只存在記憶體，完成後就無從查證；`ProcessVideoResponse` 也沒有這個欄位。M6 的「可觀測性」因此只做了一半。
- **建議**：把兩則合併（有跳過就只發一則），或把 `skipped_frames` 放進 result（例如 `ProcessVideoResponse.frames_skipped: int = 0`）並寫進 result JSON。

### L2｜`backend/app.py:604-614`／「檔案不見」與「路徑契約錯誤」的處理不一致

- **問題**：`except ValueError: raise`（路徑契約）會讓 job 失敗，但 `frame_path.stat()` 的 `FileNotFoundError`（影格檔不存在的資料不一致情境）走 `except Exception` 被靜默跳過。
- **為什麼**：兩者同屬「result JSON 與磁碟不一致」，卻一個致命、一個靜默；而且被跳過的那張在 JSON 裡仍留著指向不存在檔案的路徑，前端就是破圖。
- **建議**：`except FileNotFoundError: raise`（或計入 `skipped_frames` 但同時把該 frame 從結果中移除，避免前端破圖）。

### L3｜`backend/services/frame_extractor.py:134-138`／清檔的 `unlink` 不在 try/except 內，Windows 鎖檔會讓「已成功擷取」的 job 失敗

- **問題**：`old_frame.unlink(missing_ok=True)` 只豁免 `FileNotFoundError`。Windows 上若另一支程序（或防毒、ffmpeg 尚未釋放）持有檔案，會拋 `PermissionError`，而這裡沒有保護 → 整個 job 在影格都擷取成功後才失敗。
- **為什麼**：比「不清舊檔」更糟——任務失敗、`jobs` 不寫入 result，使用者卻已經付出整段下載與擷取時間。
- **建議**：包 try/except 記錄警告，把清檔視為 best-effort。

### L4｜`backend/services/frame_extractor.py:133`／只要有一張固定失敗，舊孤兒檔就永遠不會被清

- **問題**：`if len(frames) == total_frames` 是「全有全無」的門檻。某些 timestamp 天生取不到畫面（例如等於影片長度、或 ffmpeg seek 落點無關鍵幀），每次重跑都會少那張 → 條件永遠不成立 → 第一輪 M1 的「孤兒檔累積」問題原地復活。
- **為什麼**：磁碟只增不減，且 `download-frames` 會把孤兒一起打包。
- **建議**：改成「刪除所有不在 `written_names` 內、且 mtime 早於本次執行開始時間的檔案」——這樣部分成功也能清、同時不會誤刪本次剛寫的檔。

### L5｜`backend/services/frame_extractor.py:305`／`raw_dir.is_symlink()` 不是可靠的 junction 偵測，註解卻讓它看起來像主防線

- **問題**：實測 `C:/Users/All Users`（junction）`is_symlink()` 為 **True**，但 `C:/Users/Default User`（同為 reparse point）為 **False**。也就是說 `is_symlink()` 對某些 reparse tag 會漏判。
- **為什麼**：結論上 **M1 仍然是安全的**——真正兜住的是 `video_dir.name == video_id` 且 `video_dir.parent == base_dir`：任何解析到 `frames/` 本身（name 變成 `frames`）或 `frames/<別支影片>`（name 不符）或 storage 外（parent 不符）的路徑都會被拒。但如果未來有人「簡化」成只留 `is_symlink()`，破口就會回來。
- **建議**：加註解明講「name + parent 才是主要防線，`is_symlink()` 只是 belt-and-braces」，並在測試裡用 name/parent 的案例（見 M3）把它釘住。

### L6｜`backend/services/frame_extractor.py:301`／symlink 迴圈會讓 DELETE 回 400，而不是乾淨的 0

- **問題**：若 `frames/<vid>` 是自我指向的連結（或迴圈），`raw_dir.resolve()` 會拋 `RuntimeError("Symlink loop")`，未在此捕捉 → 冒泡到 `delete_video` 的 `except Exception` → 400。
- **為什麼**：語意上「沒有可刪的東西」應該是 200 + 0，現在變成錯誤回應；也讓 `cleanup_frames` 這個「永不拋例外」的隱含契約失效。
- **建議**：`try: video_dir = raw_dir.resolve() except (OSError, RuntimeError): return 0`。

### L7｜`backend/services/frame_extractor.py:323`（對應 L2 修正）／舊結構 glob 範圍變寬，刪得比以前多

- **問題**：從 `{video_id}_frame_*.jpg` 擴大到 `{video_id}_*.jpg` + `{video_id}_*.png`，與 `download-frames` 一致（這是對的），但任何以 `{video_id}_` 開頭、語意上不是影格的檔案（例如未來加 `{video_id}_thumb.jpg`、`{video_id}_contact_sheet.png`）也會被一併刪掉。
- **為什麼**：目前沒有這類檔案，所以無實害；但這是一個「刪除範圍」的語意擴張，沒有記錄在任何地方（README/CLAUDE.md 只寫 `frame_{序號}_{時間}s.jpg`）。
- **建議**：在 commit message 或 README 的 storage 說明補一句「以 `{video_id}_` 開頭的檔案都會被視為該影片的舊影格」。

### L8｜`frontend/src/components/Sidebar.js:88-103`／後端失敗仍清本地，導致檔案殘留與下次同步「復活」時資料夾分類遺失

- **問題**：單筆刪除現在只要後端拋錯就只 `console.warn`，然後照樣 `deleteHistoryItemStorage(index)`。但後端失敗代表 results JSON 還在，下次 `syncHistoryFromBackend()` 會把該筆重新加回來，而 `historyManager` 的合併邏輯只保留**本地仍存在**項目的 `folderId`，復活的那筆會變成 `folderId: null`。
- **為什麼**：使用者看到「已刪除」→ 隔天又出現，而且原本整理好的資料夾分類沒了；磁碟上的檔案也還在（無提示）。
- **建議**：後端失敗時給一則輕量提示（「本機已移除；伺服器檔案將於下次重試」），或把待刪 id 記進 localStorage，下次啟動時重試。

### L9｜`frontend/src/components/Sidebar.js:81, 119`／11 碼正則在前端重複兩次，成為後端 `paths.VIDEO_ID_PATTERN` 的第二份實作

- **問題**：`/^[A-Za-z0-9_-]{11}$/` 硬寫在兩個函式內。
- **為什麼**：後端若把規則改成「允許其他平台的 id」，前端會靜默地不再呼叫後端刪除（只刪本地），變成另一種殘留。
- **建議**：抽成 `frontend/src/utils/videoId.js` 的 `isBackendVideoId()`，並在註解指向 `backend/paths.py`。

### L10｜`backend/app.py:100-118`／slot 只在單一 process 內有效，而 `__main__` 用 `reload=True`

- **問題**：`_active_video_jobs` 是行程內的 `set`。`app.py:925-930` 的 `uvicorn.run(..., reload=True)` 會啟動 reloader 子行程；任何檔案變更都會重啟 → `jobs` 與 slot 一起消失（正在跑的任務與其鎖都蒸發），若未來改用多 worker／gunicorn，這道鎖則完全失效。
- **為什麼**：目前單一 worker 的開發情境下可用（`reload=True` 本來就只適合開發）；但「同一支影片只能一個任務」這個保證是寫在程式語意裡的，卻有環境前提沒被記錄。
- **建議**：在 `acquire_video_slot` 的 docstring 註明「per-process only」；生產環境關掉 `reload`；需要跨行程時改用 `storage/temp/{video_id}.lock`（`os.open(O_CREAT|O_EXCL)`）。

### L11｜`backend/app.py:280-282`／重複提交變成「任務失敗」，訊息是英文且無指示

- **問題**：`raise Exception("This video is already being processed")` → 該 job 被標成 `FAILED`，訊息混在中文進度訊息之中。
- **為什麼**：使用者看到紅字「處理失敗: This video is already being processed」，不知道是要等、還是要重試；前端也沒有重試按鈕的引導。
- **建議**：訊息改成「此影片正在處理中，請等待目前任務完成」，並考慮把狀態標成 `PENDING`-like 或回 409 讓前端能辨識。

### L12｜`tools/migrate_frames_to_subdirs.py:58`／無效 video_id 的 result 被靜默跳過

- **問題**：`if not video_id or not VIDEO_ID_PATTERN.fullmatch(str(video_id)): continue`——符合 L5 的硬化，但沒有任何輸出。
- **為什麼**：該筆 result 不會被改寫，其影格會被算進孤兒（預設不動），使用者看到 `flat frame files`/`orphan frames` 數字卻不知原因。
- **建議**：印出 `skipped result (invalid video_id): {file} ({video_id!r})`。

### L13｜`backend/paths.py:35-57`／`from_public` 的語意已從「轉路徑」變成「取得 storage 內既有的檔案」，docstring 沒更新

- **問題**：新增了 `parts[0] == "storage"`、`len(parts) >= 2`、`is_file()` 三道檢查，但 docstring 仍只寫「Turn a public path back into an absolute path」。
- **為什麼**：**誤傷檢查結論：正常流程完全不受影響**——實測 19 個合法語言、`public_path()` 產出的 `storage/{frames,results,subtitles,videos}/...` 全部通過，唯一呼叫端 `app.py:604` 讀的是剛擷取、必然存在的檔案。但未來若有人拿它組「寫入目標」就會炸在 `is_file()`，而 docstring 不會警告他。
- **建議**：docstring 補「必須存在且位於 storage 之下；不可用於建構寫入路徑（另加 `to_public_target()`）」。

### L14｜`backend/paths.py:10-14`／常數與函式插在 `BACKEND_DIR` 等路徑常數之前

- **問題**：`VIDEO_ID_PATTERN`/`is_valid_video_id` 定義在檔案最上方，`BACKEND_DIR`~`TEMP_DIR` 在其後；`app.py` 也留了三個空行的斷行痕跡（`app.py:120-123`）。
- **為什麼**：純風格，但這個檔案是所有路徑的唯一來源，閱讀順序被打斷會讓下一個人再往裡面塞無關的東西。
- **建議**：把 id 驗證相關的程式碼移到檔案尾端（或獨立成 `backend/video_ids.py`）。

### L15｜`docs/code-review-2026-11-28-round2.md` 仍未 commit，且各輪文件的「修復狀態」尚未回填本輪結果

- **問題**：round2 報告是 untracked；round1/round2 文件裡的修復狀態表停在第二輪的結論。
- **為什麼**：這三份文件是下一個 agent 判斷「哪些已修、哪些沒修」的唯一依據，狀態不對就會重做或漏修。
- **建議**：commit 時一併納入 round2/round3，並在 round2 文件尾端補一行「第三輪結果見 round3」。

---

## 逐項回覆指定重點

1. **M1 junction/symlink 是否還有繞過 → 沒有找到。** 真正的防線是 `video_dir.name == video_id` 且 `video_dir.parent == base_dir`：`frames/<vid>` → `frames/` 自身（name 變 `frames`）、→ `frames/<別支>`（name 不符）、→ storage 外（parent 不符）全部被拒；8.3 短檔名需含 `~`、裝置名 ≤4 字元，在 11 碼白名單下不可能。`is_symlink()` 對某些 reparse point 會漏判（實測 `Default User`），但屬多餘的 belt-and-braces（L5）。**新問題**是大小寫 canonicalize 造成的部分刪除（M1 中）。
2. **M2 併發 slot 是否洩漏/誤放/死鎖 → 實作正確。** `acquire` 失敗不會設 `holds_slot`；`finally` 保證成功與失敗都釋放；`discard` 冪等；`_video_jobs_lock` 只保護兩個 set 操作、無巢狀、無回呼 → 不會死鎖；`release` 不可能誤放別人的 slot（因為 acquire 已排除重複）。限制只在「per-process」（L10）與「重複提交變成失敗」（L11）。
3. **M3 前端刪除 → 主要問題已解，但留了新尾巴。** 無效 id 不再呼叫後端（不會 400 卡死），本地一定會清；風險是「後端暫時失敗仍清本地」→ 檔案殘留 + 下次同步復活且資料夾分類遺失（L8）。沒有誤刪有效項目的路徑：`deleteHistoryItemStorage(index)` 用的是當前 history 陣列的 index，與後端結果無關；`clearAllHistory` 對無效 id 直接跳過且不計錯誤。
4. **M5 備份唯一性 → OK。** `%Y%m%d-%H%M%S-%f`（微秒）+ 移除 `dirs_exist_ok` + 「沒有要搬就 return」→ 不可能撞名，也修掉 L8 的空備份；`.json.tmp` 會在備份前先清掉（L7 修正，且順序正確）。**M6 可觀測性 → 一半。** `except ValueError: raise` 確定會讓 job 失敗（外層 `except Exception` 捕捉後設 `FAILED`，`finally` 仍釋放 slot；`compress_frame` 會把 PIL 例外包成 `Exception`，所以 ValueError 只可能來自 `from_public`，語意正確）。但 `skipped_frames` 訊息被下一行覆蓋（L1），result 也沒有欄位。
5. **L3 `from_public` 是否誤傷 → 沒有。** 實測：正常路徑通過；`../storage/...`、`..\storage\...`、`storage/../backend/app.py`、`/etc/passwd`、`.`、`""`、`storage`、`outside/x.jpg`、`C:/Windows/win.ini`、`C:storage/x`（drive-relative，`parts[0]` 為 `C:`）全部 raise；`is_file()` 讓目錄與不存在的檔案也被拒。唯一呼叫端是壓縮迴圈（讀取剛擷取的檔案），不受影響；語意變窄但 docstring 未更新（L13）。
6. **L12 測試是否真能防回歸 → 部分能、部分不能。** 能防：`is_valid_video_id` 的 13 種壞輸入、`from_public` 的 6 種壞路徑與「非檔案」、`cleanup_frames` 的刪除數與 traversal 拒絕。不能防：**containment/symlink 三行（刪掉測試仍全綠）**、**slot 的取得與 finally 釋放**、舊扁平 glob、`skipped_frames`、遷移腳本的四項修正、前端刪除流程。另有兩個品質問題：測試寫入正式 `storage/`（M4 中）與依賴 `.gitkeep`/`storage/videos` 存在（L 級真實資料依賴）。沒有發現「測錯東西」的假測試——斷言都對應真實現象（`test_cleanup_removes_nested_frames` 期望回 2 與新的 before/remaining 計數一致）。
7. **新問題/行為退化 → 4 項**：大小寫部分刪除（中 M1）、空字幕清空影格（中 M2）、後端失敗仍清本地（低 L8）、清檔 unlink 未保護（低 L3）；另有訊息被覆蓋（低 L1）與 symlink loop 回 400（低 L6）。沒有新的安全破口。

---

## 修復優先序（第三輪）

1. M2（空 timestamps 清空影格，資料損失）
2. M1（大小寫部分刪除，產生永久孤兒）
3. M3 + M4（把 M1/M2 兩道防線釘進測試，並改用 temp 目錄）
4. L3、L4（清檔 best-effort + 部分成功也能清）
5. L1（`skipped_frames` 寫進 result）
6. L8、L9（前端刪除殘留與正則去重）
7. L5、L6、L2、L10–L15（註解、防禦性 try、文件與收尾）
