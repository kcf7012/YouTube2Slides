# 第四輪確認 Review — 未 commit 工作樹（相對 HEAD f0f9d61）

- 日期：2026-11-28（第四輪）
- 範圍：工作樹中所有未 commit 改動（`git status` / `git diff`），目標為第三輪 M1–M4、L1–L13 的修正，另含 Whisper 改用 `backend/.env` 金鑰
- 前序報告：`docs/code-review-2026-11-28.md`（第一輪）、`...-round2.md`、`...-round3.md`
- 審查方式：唯讀閱讀 + 唯讀 Python 求值；測試依指示實跑

## 測試實跑結果

```
cd backend && uv run python -m unittest discover -s tests -t .
...........
Ran 11 tests in 0.164s
OK
```

- 執行後 `git status` 與執行前完全一致（`uv run` 未動 `uv.lock`），`storage/temp/` 只剩 `.gitkeep`，`backend/tests/__pycache__` 已被 `backend/.gitignore` 忽略 → **測試會自我清理，沒有誤刪真實資料**（我另外確認 `CleanupTests` 已改用 `tempfile.mkdtemp`）。

**總結論**：第三輪的 M2、M3/M4、L1、L2、L3、L6、L13、L14 都修對了，測試也從 7 項成長到 11 項並真的釘住了 junction、空 timestamps、slot 三個行為。**M1（大小寫）只修好 Windows，macOS 仍會部分刪除**；Whisper 改 .env 後留下一個「靜默退回 + 誤導訊息」的坑。無高。

---

## 高

**無。**

---

## 中

### M1｜`backend/services/frame_extractor.py:315`／大小寫修正只在 Windows 生效，macOS（預設大小寫不敏感 APFS）仍會「只刪一半」

- **問題**：守衛寫成 `os.path.normcase(video_dir.name) != os.path.normcase(video_id)`。`os.path.normcase` 在 Windows 是 `lower()`，在 POSIX（macOS／Linux）是**恆等函式**（實測 `posixpath.normcase('AbC') == 'AbC'`）。而 `Path.resolve()` 在 Windows 與 macOS 都會回報磁碟上的真實大小寫。因此在 macOS 上，請求帶 `c2zxbxpzqu4`、資料夾實際是 `C2zXbxPzqu4` 時，比較結果仍是不相等 → `cleanup_frames` 回 0；但 `delete_video` 後續的影片、字幕 glob、results JSON（`app.py:888`、`app.py:896`、`app.py:902`）用的是未 resolve 的字串路徑，在大小寫不敏感的 APFS 上照樣命中 → **results 被刪、影格留成永久孤兒**，正是第三輪 M1 描述的症狀。
- **為什麼**：Windows 修好了（實測：在暫存目錄建 `testVideo01/` 後呼叫 `cleanup_frames('TESTVIDEO01')` → 回 1、目錄消失），所以這個缺陷現在只在 macOS 上存在——最難被 CI 抓到的那一半。註解（`frame_extractor.py:310-311`）還特別寫了「Windows/macOS」，與實際行為不符，會誤導下一個人。
- **建議**：改用與平台無關的比較：`video_dir.name.casefold() != video_id.casefold()`（`video_id` 白名單是純 ASCII，`casefold()` 不會有土耳其 i 等問題），或 `os.path.normcase(a).casefold() != os.path.normcase(b).casefold()`。並把註解改成「名稱比較一律 casefold，避免依賴平台 normcase 語意」。

### M2｜`backend/app.py:313-314, 368-374, 383-384`／Whisper 沒 key 時靜默退回 YouTube 字幕，失敗訊息還會誤導使用者

- **問題**：`whisper_api_key = request.whisper_api_key or os.getenv("OPENAI_API_KEY")`，接著 `if request.use_ai_transcription and whisper_api_key:`。前端已移除「必須填 key」的驗證（`VideoInput.js` 刪掉的區塊），所以「勾了 AI 字幕生成但沒填 key、`.env` 也沒有」會直接落到 `else` 分支，只記錄 `"下載 YouTube 字幕中..."`，完全沒說「Whisper 因缺少金鑰而略過」。若該影片沒有 YouTube 字幕，最後的錯誤是 `"No subtitles available for this video. Try enabling 'AI字幕生成' option."`——使用者明明已經勾了，訊息卻叫他再勾一次，真正原因（缺 key）從未出現。
- **為什麼**：行為從「前端擋下、明確告知」變成「靜默降級」，而錯誤訊息指向錯誤的解法；使用者只會覺得功能壞了。另外 `VideoInput.js:245-247` 的說明仍寫「您的 API Key 僅用於此次請求，不會儲存於伺服器」，沒有提到留空會改用伺服器 `.env`，與新行為不一致。（本機 `backend/.env` 的 `OPENAI_API_KEY` 已設定，所以這個坑在本機測不出來，換一台乾淨機器才會炸。）
- **建議**：把分支拆開，讓「啟用了但沒金鑰」變成明確錯誤或明確提示：

  ```python
  if request.use_ai_transcription:
      if not whisper_api_key:
          raise Exception("已啟用 AI 字幕生成，但找不到 OpenAI API Key（前端未填，backend/.env 也沒有 OPENAI_API_KEY）")
      ... Whisper 路徑 ...
  else:
      ... YouTube 字幕 ...
  ```

  並同步更新 `VideoInput.js` 的 help text（留空 → 使用伺服器 `.env`）。若刻意要「靜默降級」，至少先 `log_job_progress(message="未提供 OpenAI Key，改用 YouTube 字幕")`。

### M3｜`backend/app.py:313`（搭配 `app.py:925-930` 與 CORS `*`）／`.env` 的 OpenAI 金鑰現在可被 Whisper 消耗，成為額度濫用面

- **問題**：改動前 Whisper 只在 `request.whisper_api_key` 存在時才會呼叫 OpenAI，也就是「只能用呼叫者自己的金鑰」；現在未帶金鑰就自動改用伺服器 `.env` 的金鑰。而 uvicorn 綁 `host="0.0.0.0"`、`allow_origins=["*"]`、端點沒有任何認證。
- **為什麼**：任何能連到 8000 埠的機器（同一個 Wi-Fi 上的裝置）或任何本機瀏覽器開的網頁，都能 POST `/api/video/process` 帶 `use_ai_transcription: true` 而不帶金鑰，直接花掉伺服器主人的 OpenAI 額度。這與既有「AI 翻譯／大綱也吃 `.env` 金鑰」是同一類設計，不是全新破口，但 **Whisper 是這輪新開的同一扇門**，而且音訊轉錄比文字翻譯更貴。
- **建議**：至少在 README 明確寫出這個信任模型（「後端金鑰只給自己人用；請勿綁 0.0.0.0 或公開到區網」）；實務上把預設 host 改成 `127.0.0.1` 是成本最低的收斂，或替 `/api/video/process` 加一個簡單的本機 token。

### M4｜`backend/tests/test_guards.py`（整份）／沒有大小寫案例，也沒有真正釘住 name/parent 這兩行

- **問題**：(a) 沒有任何測試覆蓋「大小寫不同的 video_id」——也就是本輪 M1 修的目標；若補一個 `tmp/testVideo01` + `cleanup_frames('TESTVIDEO01')` 的測試，它在 Windows 會過、**在 macOS 會失敗**，剛好就是 M1 的偵測器。(b) `test_cleanup_rejects_link_to_base` 用 `mklink /J` 建的 junction，`Path.is_symlink()` 對它回傳 True（實測系統上的 `C:\Users\All Users` junction 為 True），所以這個測試可能光靠 `frame_extractor.py:313` 的 `is_symlink()` 就通過；把 `:314`(parent) 與 `:315`(name) 兩行刪掉，測試仍可能全綠。
- **為什麼**：這輪風險最高的兩行（跨平台大小寫、parent containment）沒有被任何斷言釘住；未來重構刪掉它們，CI 不會有任何反應——與第三輪 M3 的結論相同，只是換了一個位置。
- **建議**：(a) 補大小寫測試（上面那兩行）並在測試名稱註明「case-insensitive FS」；(b) 補一個「link 指向另一個影片資料夾」的案例（`tmp_dir/testVideo03` → `tmp_dir/testVideo01`，斷言 `testVideo01` 的影格仍在），這個案例同時被 name 檢查與 is_symlink 覆蓋，但至少把 `parent == base_dir` 的語意固定下來；(c) 若要真正釘住 name/parent，可加一個「把 extractor 的 output_dir 指到 symlink 的父層」之類的測試，或在測試裡直接斷言 `video_dir.parent == base_dir` 的等價行為。

---

## 低

### L1｜`backend/tests/test_guards.py:33`／`FromPublicTests` 仍寫入正式 `storage/temp/`

- **問題**：`self.tmp_dir = STORAGE_DIR / "temp" / "frompublic-test"`，在真實 storage 內建目錄（`CleanupTests` 已改用 `tempfile.mkdtemp`）。
- **為什麼**：目前 `TEMP_DIR` 在程式中**只被建立、沒有任何用途**（`grep TEMP_DIR` 只有 `paths.py`），所以實害接近零；但這是「測試會寫正式資料目錄」的唯一殘留，若未來 `storage/temp` 真的被拿來放暫存音訊，就會撞名。
- **建議**：`from_public` 只依賴模組級 `PROJECT_DIR`/`STORAGE_DIR`，可用 `unittest.mock.patch.object(paths, "PROJECT_DIR", tmp)` + `patch.object(paths, "STORAGE_DIR", tmp/"storage")` 讓它完全 hermetic；或至少把子目錄名改成含 pid/隨機後綴。

### L2｜`backend/app.py:465-466`／新增的空 timestamps 錯誤訊息是英文且不可操作

- **問題**：`raise Exception("No subtitles or frames to process")`。
- **為什麼**：同一段流程其他訊息都是中文（`app.py:702` 會包成「處理失敗: …」直接顯示給使用者），這句既語言不一致，也沒告訴使用者該做什麼（是字幕抓不到？還是截圖時間點演算法壞了？）。位置已經很好（在下載與字幕處理之後、AI 翻譯之前，不會浪費翻譯額度）。
- **建議**：改成「這部影片解析不到任何字幕段落，無法產生影格；請改勾『AI 字幕生成』或指定字幕語言」。

### L3｜`backend/app.py:313`／`whisper_api_key` 未 strip，純空白會被當成有效金鑰

- **問題**：`request.whisper_api_key or os.getenv(...)`，前端送 `"  "` 時是 truthy。
- **為什麼**：會帶著空白金鑰呼叫 OpenAI → `AuthenticationError` → 掉進 `except`（`app.py:339`）→ 顯示「Whisper 失敗 (錯誤全文), 改用 YouTube 字幕」，把供應商錯誤字串原樣塞進 UI，使用者難以判斷真正原因（其實只是沒填）。
- **建議**：`(request.whisper_api_key or "").strip() or os.getenv("OPENAI_API_KEY")`；`except` 的訊息只帶例外類型或前 120 字。

### L4｜`backend/app.py:37`／`from video_slots import …` 插在中段的執行語句之後

- **問題**：import 出現在 `os.environ["OPENAI_REASONING_EFFORT"] = …` 之後、其他 import 之前。
- **為什麼**：`video_slots` 沒有任何環境依賴，這行是被上一輪的 `paths` import 群一起搬動時留下的；E402（module level import not at top of file）會讓 lint 抱怨，也讓「為什麼這裡要延後 import」看起來像有隱情。
- **建議**：搬回檔案頂部 import 區（`paths` 之前即可）。

### L5｜`backend/video_slots.py:26-29`／production 模組裡放 test-only helper

- **問題**：`reset_slots()` 只被測試使用（`tests/test_guards.py:115,118`），且會無視 slot 語意直接清空。
- **為什麼**：可接受，但它是「給測試用的後門」出現在正式模組，未來若被誤用（例如想「重置」某支影片）會破壞併發保證。
- **建議**：改名 `_reset_for_tests()`，或在測試裡直接 patch `video_slots._active_video_ids`。

### L6｜`backend/services/frame_extractor.py:133`／部分失敗時仍永不清舊影格（第三輪 L4 未處理）

- **問題**：`if total_frames and len(frames) == total_frames:` 是全有全無。
- **為什麼**：只要有一個 timestamp 天生取不到畫面（等於影片長度、seek 落點無關鍵幀），每次重跑都少那張 → 條件永不成立 → 孤兒檔只增不減（第一輪 M1 的磁碟問題部分復活）。這次修正是保守的取捨（寧可留孤兒也不誤刪），方向正確，但建議明確記錄為已知限制。
- **建議**：第二階段可改成「刪除 mtime 早於本次執行開始、且不在 `written_names` 的檔案」，就能同時保住「不誤刪」與「清乾淨」。

### L7｜`backend/models/schemas.py:107` + `frontend/`（無對應顯示）／`frames_skipped` 只進 JSON，前端完全沒用到

- **問題**：`ProcessVideoResponse.frames_skipped` 已寫入 result JSON 與 job 訊息（`app.py:615-622` 合併訊息後不再被覆蓋，L1 第三輪已解），但 `SlideViewer`/`ProcessingStatus` 都沒有讀它。
- **為什麼**：後端可觀測性已達成（JSON + job message 都對），但使用者端仍是零感知；若真的發生整批壓縮失敗，畫面只看得出「圖片比較大」。
- **建議**：`ProcessingStatus` 完成時若 `result.frames_skipped > 0` 顯示一行提示；或在 `SlideViewer` 標題列顯示。

### L8｜`backend/app.py:110-114`／排版殘留

- **問題**：`ensure_dirs()` 之後留下 3 個空行再接 `def save_result_to_file`。
- **為什麼**：純風格；這個檔案接下來還會被改，殘留的空行會讓 diff 噪音變大。
- **建議**：整理成 PEP8 的兩個空行。

### L9｜`README.md` / `docs/`／仍沒有「怎麼跑測試」的說明，round2/round3 文件也還沒 commit

- **問題**：第三輪 M4 建議的 `cd backend && uv run python -m unittest discover -s tests -t .` 沒有寫進 README；`docs/code-review-2026-11-28-round2.md`、`-round3.md` 仍是 untracked。
- **為什麼**：本輪測試能跑起來是因為命令寫在 handoff 訊息裡；下一個人不會知道。三份 review 文件若不一起 commit，會變成「本機才有的知識」。
- **建議**：README 的「文件索引」或開發段落補一行測試指令；commit 時把 round2/round3 一起納入。

---

## 逐項回覆指定重點

1. **M1 大小寫是否真的修好（normcase）→ Windows 修好，macOS 沒有，Linux 無此問題（但行為也不一致）。**
   - Windows：實測 `cleanup_frames('TESTVIDEO01')` 對 `testVideo01/` → 回 1、目錄消失 → **正確**。
   - macOS：`os.path.normcase` 是恆等函式，`resolve()` 又會回報真實大小寫 → 比較仍不相等 → 回 0，而 results/影片/字幕在 APFS 上照樣被刪 → **第三輪 M1 症狀原封不動**（中 M1）。
   - Linux：檔案系統大小寫敏感，`resolve()` 不會命中大小寫不同的目錄，整支 DELETE 是乾淨的 no-op（frames/results/video 都不動）→ 一致但與 macOS 不同。
   - 修正成本極低：`casefold()` 取代 `normcase()` 就三平台一致。
2. **M2 空 timestamps → 修好了，邊界只剩「部分失敗」。** `if total_frames and len(frames) == total_frames`（`frame_extractor.py:133`）擋掉 0==0；`app.py:465` 的 `if not keyframe_timestamps: raise` 是第二道防線，且位置在下載/字幕之後、AI 翻譯之前（不浪費額度）。測試 `test_empty_timestamps_keep_old_frames` 用空清單直接呼叫、完全不會碰到 ffmpeg，是真的有效。殘留：部分失敗不清舊檔（低 L6）。
3. **M3/M4 測試 → 大致 hermetic，junction/slot 有被釘住，不會誤刪真實資料。** `CleanupTests` 用 `tempfile.mkdtemp` + `FrameExtractor(output_dir=...)`，11 項測試跑完 `storage/` 零殘留；junction 測試建不起來會 `skipTest`（而不是靜默通過），且 `finally` 會把 junction `os.rmdir` 掉。缺口：`FromPublicTests` 仍寫 `storage/temp`（低 L1）、沒有大小寫測試、junction 測試可能只驗到 `is_symlink()` 而沒驗到 name/parent（中 M4）。slot 測試（`test_second_acquire_fails_until_release`、`test_release_unknown_id_is_noop`）正確覆蓋了取得/釋放/冪等；但「job 失敗時 finally 是否釋放」只能靠人工檢視 `app.py:705-707`，沒有自動測試（可接受）。
4. **Whisper 改 .env → 沒 key 時訊息不清楚，且有額度面的行為變化。** 沒 key 時是**靜默降級**到 YouTube 字幕（無提示），最後若沒有字幕則給出「請勾選 AI 字幕生成」的誤導訊息（中 M2）。安全面：`.env` 金鑰可被任何能連到 8000 埠的 client 消耗，且主機綁 `0.0.0.0` + CORS `*`（中 M3）。另 `whisper_api_key` 未 strip，純空白會被當有效金鑰並把供應商錯誤原文顯示到 UI（低 L3）。
5. **L1 `frames_skipped` → 正確；L2/L3/L6 例外處理 → 一致了。** `frames_skipped` 進 `ProcessVideoResponse`（`schemas.py:107`）→ `result_dict` → result JSON，且 `optimize_message` 合併後不再被下一行覆蓋（第三輪 L1 解決）。`except (ValueError, FileNotFoundError): raise`（`app.py:594`）讓「路徑契約錯」與「檔案遺失」都變成任務失敗，其餘例外才計入 `skipped_frames` → 語意一致。`stale` 清檔包了 `except OSError`（`frame_extractor.py:138-141`）→ Windows 鎖檔不再炸掉整個 job（第三輪 L3 解決）。`resolve()` 包了 `except (OSError, RuntimeError)`（`:304-308`）→ symlink 迴圈回 0 而不是 400（第三輪 L6 解決）。唯一小不一致：舊結構刪除仍用 `except Exception`（較寬），無害。
6. **新問題/退化 → 4 個中、9 個低，無高。** 新問題集中在兩處：大小寫修正的平台不對稱（中 M1）、Whisper 的靜默降級與額度面（中 M2/M3）。其餘是既有的收尾項（測試 hermetic、註解、訊息語言、文件）。**沒有新的安全破口**：`video_id` 白名單、`from_public` 三道檢查、`cleanup_frames` 的 11 碼 + `resolve` try + parent/name 檢查都還在，且 `is_valid_video_id` 已統一到 `paths.py`（`app.py` 與 `frame_extractor.py` 共用同一份，第三輪 L4 解決）；`from_public` 的 docstring 也補上了「不要用它建寫入路徑」（第三輪 L13 解決）。

---

## 修復優先序（第四輪）

1. M1（macOS 上仍會產生永久孤兒影格；改成 `casefold()` 一行即可）
2. M2（Whisper 缺金鑰時要明確報錯，不要靜默降級到會誤導的訊息）
3. M4（補大小寫測試，順手把 name/parent 語意釘住）
4. M3（README 說明金鑰信任模型；考慮預設綁 `127.0.0.1`）
5. L1、L6（測試 hermetic、部分失敗的清檔策略）
6. L3、L2、L7（strip 金鑰、訊息中文化、前端顯示 `frames_skipped`）
7. L4、L5、L8、L9（import 位置、test helper 命名、排版、文件與 commit 收尾）
