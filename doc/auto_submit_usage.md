# auto_submit 使用說明

`auto_submit` 是一個可重複使用的命令列腳本，用於登入 `https://hellcss.ddns.net/`，掃描冒險工會中「系統預設」與「玩家投稿」來源下的「未開始」與「進行中」任務，並依序完成接受挑戰與正式繳交。

| 功能 | 說明 |
|---|---|
| 帳密輸入 | 執行後會提示輸入帳號與密碼；密碼使用隱藏輸入。 |
| 任務範圍 | 預設處理 `system,player` 兩種來源，以及 `not_started,in_progress` 兩種狀態。 |
| 未開始任務 | 會先呼叫接受挑戰流程，再提交 HTML/CSS/JS。 |
| 進行中任務 | 會直接提交 HTML/CSS/JS。 |
| 解答來源 | 優先使用題目版本中的 `goldHtml/goldCss/goldJs`，若不存在則退回 `starterHtml/starterCss/starterJs`。 |
| 安全確認 | 預設會先掃描與檢查，顯示摘要後要求輸入 `YES` 才正式提交。 |
| 結果輸出 | 會在 `auto_submit_results/` 下產生 JSON 詳細紀錄與 Markdown 摘要報告。 |

## 基本使用方式

最一般的使用方式如下。程式會提示輸入帳號與密碼，掃描完成後再詢問是否正式提交。

```bash
cd /home/ubuntu
./auto_submit
```

若只想檢查目前有多少任務可以提交，不建立正式提交紀錄，可以使用檢查模式。

```bash
cd /home/ubuntu
./auto_submit --dry-run
```

若你已確認要自動提交，而且希望掃描完成後不再停下來詢問，可以使用 `--yes`。此模式仍會先掃描與檢查，接著直接提交所有可提交題目。

```bash
cd /home/ubuntu
./auto_submit --yes
```

## 常用進階參數

| 參數 | 範例 | 說明 |
|---|---|---|
| `--sources` | `--sources system` | 限定來源；可用值為 `system`、`player`。 |
| `--statuses` | `--statuses not_started` | 限定狀態；可用值為 `not_started`、`in_progress`。 |
| `--limit` | `--limit 10` | 最多處理前 10 題，適合測試。 |
| `--sleep` | `--sleep 0.5` | 每題提交後等待 0.5 秒，降低請求過快風險。 |
| `--output-dir` | `--output-dir reports` | 指定結果輸出資料夾。 |
| `--account` | `--account your_id` | 直接指定帳號；不指定則互動輸入。 |

## 注意事項

正式提交會建立網站提交紀錄；對於「未開始」題目，腳本會先接受挑戰，因此可能消耗網站內相關資源。若網站已有待批改提交，部分題目可能被網站拒絕重複提交，這類情況會記錄在結果 JSON 與 Markdown 報告中。
