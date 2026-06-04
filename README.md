# HellCSS 冒險工會自動腳本

針對 [hellcss.ddns.net](https://hellcss.ddns.net/) 冒險工會設計的自動化工具，提供 **自動提交任務** 與 **自動領取獎勵** 兩項功能，並附帶圖形化介面（GUI）。

## 功能

| 工具 | 說明 |
|---|---|
| `auto_submit.py` | 自動接受挑戰並提交系統預設與玩家投稿任務 |
| `auto_claim.py` | 自動領取已通過任務的 XP、金幣等獎勵 |
| `gui.py` | 上述兩項工具的 Tkinter 圖形化介面 |

## 環境需求

- Python 3.14+
- 依賴套件：`requests`、`urllib3`

### 安裝依賴

**使用 pip：**

```bash
pip install requests urllib3
```

**使用 uv（本專案預設）：**

```bash
uv sync
```

## 快速開始

### 圖形化介面（推薦）

```bash
python gui.py
```

啟動後登入帳號，即可在「自動提交」與「自動領取」功能頁分別操作。支援儲存帳號密碼（以 Base64 編碼存於 `.user.json`）。

### 命令列：自動提交

```bash
# 預設：掃描可提交題目並顯示摘要，再詢問是否提交
python auto_submit.py

# 掃描完直接提交，不再詢問
python auto_submit.py --yes

# 只掃描，不提交（dry-run）
python auto_submit.py --dry-run
```

### 命令列：自動領取

```bash
# 預設：掃描可領取獎勵並顯示清單（不實際領取）
python auto_claim.py

# 掃描後正式領取
python auto_claim.py --yes

# 掃描後詢問確認再領取
python auto_claim.py --confirm
```

## 參數說明

### auto_submit

| 參數 | 預設值 | 說明 |
|---|---|---|
| `--account` / `--user` | 無 | 登入帳號；不提供時互動輸入 |
| `--password` / `--pass` | 無 | 登入密碼；不提供時互動輸入 |
| `--sources` | `system,player` | 任務來源（`system`、`player`） |
| `--statuses` | `not_started,in_progress` | 任務狀態 |
| `--limit` | `0`（不限） | 最多處理題數 |
| `--sleep` | `0.35` | 每題提交後暫停秒數 |
| `--output-dir` | `auto_submit_results` | 報告輸出資料夾 |
| `--dry-run` | 關閉 | 只掃描，不提交 |
| `--yes` / `-y` | 關閉 | 不詢問確認，直接提交 |

### auto_claim

| 參數 | 預設值 | 說明 |
|---|---|---|
| `--account` / `--user` | 無 | 登入帳號；不提供時互動輸入 |
| `--password` / `--pass` | 無 | 登入密碼；不提供時互動輸入 |
| `--sources` | `system,player` | 任務來源（`system`、`player`） |
| `--limit` | `0`（不限） | 最多處理題數 |
| `--sleep` | `0.25` | 每題領取後暫停秒數 |
| `--output-dir` | `auto_claim_results` | 報告輸出資料夾 |
| `--confirm` | 關閉 | 掃描後詢問是否正式領取 |
| `--yes` / `-y` | 關閉 | 不詢問確認，直接領取 |

## 輸出檔案

每次執行後，腳本會在對應資料夾產生兩份報告（檔名含帳號與時間戳）：

| 類型 | 範例檔名 |
|---|---|
| JSON 詳細紀錄 | `auto_submit_result_帳號_20260604_120000.json` |
| Markdown 摘要 | `auto_submit_report_帳號_20260604_120000.md` |

`auto_claim` 輸出格式相同，檔名前綴為 `auto_claim_`。

## 注意事項

- 腳本使用 `verify=False` 連線（關閉憑證驗證），以配合測試站台的自簽憑證。
- 正式提交與領取獎勵會變更帳號狀態，為不可逆操作。**建議先執行預設 dry-run 或 `--confirm` 確認清單後，再使用 `--yes`。**
- 密碼以 Base64 儲存於 `.user.json`，此檔已列於 `.gitignore`，不會提交至版本控制。

## 專案結構

```
hellcss_ddns_autoscript/
├── auto_submit.py          # 自動提交腳本
├── auto_claim.py           # 自動領取腳本
├── gui.py                  # 圖形化介面
├── pyproject.toml          # 專案設定與依賴
├── doc/
│   ├── auto_submit_usage.md
│   └── auto_claim_usage.md
├── auto_submit_results/    # 提交結果輸出（自動產生）
└── auto_claim_results/     # 領取結果輸出（自動產生）
```
