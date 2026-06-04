# `auto_claim` 使用說明

`auto_claim` 是用來批次領取 `https://hellcss.ddns.net/` 冒險工會已通過任務獎勵的 Python 腳本。它會登入帳號、掃描系統預設與玩家投稿來源中狀態為「已通過」的任務，並只挑選網站回傳 `canClaimReward = true` 且存在 `passedSubmissionId` 的任務進行領取。為避免誤操作，腳本預設只做檢查與產生報告；必須明確加入 `--yes`，才會直接呼叫領獎 API。

> 領獎 API 會變更帳號狀態。第一次使用時，建議先執行預設 dry-run 模式，確認可領取清單無誤後，再使用 `--yes` 正式領取。

## 檔案與相容性

本次交付包含兩個相同內容的腳本檔名。`auto_claim` 是符合需求的主檔名，已在 Linux 環境設定為可執行；`auto_claim.py` 則是 Windows 使用者更直覺的副本，可直接以 `python auto_claim.py` 執行。

| 檔案 | 用途 | 建議執行方式 |
|---|---|---|
| `auto_claim` | 主要交付檔，可在 Linux/macOS 直接執行 | `./auto_claim` 或 `python3 auto_claim` |
| `auto_claim.py` | Windows 友善檔名，內容與 `auto_claim` 相同 | `python auto_claim.py` |
| `auto_claim_usage.md` | 本使用說明 | 以 Markdown 檢視 |

## 安裝依賴

腳本使用 Python 3 與 `requests`、`urllib3` 套件。在 Windows 或一般 Python 環境中，請先安裝依賴：

```bash
pip install requests urllib3
```

如果系統同時安裝多個 Python 版本，可能需要改用：

```bash
python -m pip install requests urllib3
```

## 基本使用流程

預設執行時，腳本會互動式詢問帳號與密碼。密碼輸入會使用隱藏輸入，不會直接顯示在終端機畫面上。

```bash
python auto_claim.py
```

此模式只會登入、掃描並輸出檢查結果，不會正式領取獎勵。若確認清單正確，可使用 `--yes` 直接執行正式領取：

```bash
python auto_claim.py --yes
```

如果希望掃描後由終端機再次詢問確認，可以使用 `--confirm`：

```bash
python auto_claim.py --confirm
```

## 常用命令範例

以下範例展示不同情境下的執行方式。基於安全考量，不建議在共用電腦或會保存 shell history 的環境中直接使用密碼參數；較安全的方式是讓腳本互動式詢問密碼。

| 情境 | 命令 |
|---|---|
| Windows 預設檢查模式 | `python auto_claim.py` |
| Windows 直接正式領取 | `python auto_claim.py --yes` |
| Windows 掃描後詢問確認 | `python auto_claim.py --confirm` |
| 指定帳號但互動輸入密碼 | `python auto_claim.py --account c111151164 --yes` |
| 限制只檢查前 10 筆 | `python auto_claim.py --limit 10` |
| 只處理系統預設來源 | `python auto_claim.py --sources system --yes` |
| 只處理玩家投稿來源 | `python auto_claim.py --sources player --yes` |
| 指定輸出資料夾 | `python auto_claim.py --output-dir my_claim_results --yes` |

## 參數說明

`auto_claim` 的參數設計盡量與既有 `auto_submit` 工具保持一致。沒有提供帳號或密碼時，腳本會改用互動式提示輸入。

| 參數 | 預設值 | 說明 |
|---|---|---|
| `--base` | `https://hellcss.ddns.net` | 網站根網址。通常不需要修改。 |
| `--account` | 無 | 登入帳號；不提供時互動提示輸入。 |
| `--user` | 無 | `--account` 的別名。 |
| `--password` | 無 | 登入密碼；不提供時互動提示輸入。 |
| `--pass` | 無 | `--password` 的別名。 |
| `--sources` | `system,player` | 掃描來源，可用逗號分隔，支援 `system` 與 `player`。 |
| `--statuses` | `passed` | 掃描狀態。此工具預設只處理已通過任務。 |
| `--limit` | `0` | 最多處理題數；`0` 表示不限制。 |
| `--page-size` | `100` | 清單 API 每頁讀取題數。 |
| `--sleep` | `0.25` | 每題領取後暫停秒數，避免過快連續請求。 |
| `--output-dir` | `auto_claim_results` | JSON 與 Markdown 報告輸出資料夾。 |
| `--dry-run` | 關閉，但預設行為等同 dry-run | 僅掃描可領取獎勵，不正式領取。 |
| `--confirm` | 關閉 | 掃描後詢問是否正式領取。 |
| `--yes`, `-y` | 關閉 | 掃描後不再詢問，直接正式領取。 |

## 輸出檔案

每次執行後，腳本會在輸出資料夾產生一份 JSON 結果與一份 Markdown 摘要報告。檔名會包含帳號與時間戳，避免覆蓋舊結果。

| 輸出類型 | 檔名範例 | 內容 |
|---|---|---|
| JSON 結果 | `auto_claim_result_c111151164_20260604_104200.json` | 包含完整 summary 與 records，可供程式後續分析。 |
| Markdown 報告 | `auto_claim_report_c111151164_20260604_104200.md` | 包含可讀摘要、來源統計、每題領取狀態與錯誤摘要。 |

## 判斷與領取邏輯

腳本會針對每個來源讀取 `passed` 狀態的任務清單，然後只將符合領獎條件的項目列入處理目標。判斷條件與網站前端按鈕一致，亦即任務資料必須同時滿足 `canClaimReward` 為真，以及具有 `passedSubmissionId`。

正式領取時，腳本會逐一呼叫以下路徑，其中 `{submissionId}` 會替換為任務卡片回傳的 `passedSubmissionId`：

```text
POST /api/problem-submissions/{submissionId}/claim-reward
```

## 注意事項

腳本會關閉自簽憑證警告，並使用 `verify=False` 連線至網站。這是為了符合目前測試站台的 HTTPS 憑證狀態；若未來網站改用有效公開憑證，可再調整為標準驗證模式。

此外，正式領取獎勵是不可忽略的帳號狀態變更。若不確定清單是否正確，請先使用預設模式或 `--confirm`，避免直接使用 `--yes`。
