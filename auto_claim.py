#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
auto_claim

自動處理 hellcss.ddns.net 冒險工會任務獎勵領取：
1. 提示輸入帳號與密碼登入。
2. 掃描「系統預設」與「玩家投稿」來源中的「已通過」任務。
3. 篩選 canClaimReward == true 且存在 passedSubmissionId 的任務。
4. 預設只輸出可領取清單與摘要；使用 --yes 才會正式逐一領取。
5. 輸出 JSON 與 Markdown 報告。

Windows 使用方式：python auto_claim.py
Linux/macOS 亦可：python3 auto_claim 或 chmod +x auto_claim 後 ./auto_claim
"""

import argparse
import getpass
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

DEFAULT_BASE = "https://hellcss.ddns.net"
DEFAULT_SOURCES = ["system", "player"]
DEFAULT_STATUSES = ["passed"]
SOURCE_LABELS = {"system": "系統預設", "player": "玩家投稿"}
STATUS_LABELS = {"passed": "已通過"}


class AutoClaimError(RuntimeError):
    """自動領獎流程中的可預期錯誤。"""


def unwrap(resp: requests.Response) -> Any:
    """解析網站 API 包裝格式，遇到錯誤訊息時拋出可讀例外。"""
    try:
        data = resp.json()
    except Exception as exc:
        raise AutoClaimError(f"非 JSON 回應 HTTP {resp.status_code}: {resp.text[:300]}") from exc

    if not (200 <= resp.status_code < 300):
        message = ""
        if isinstance(data, dict):
            err = data.get("Error") or data.get("error") or {}
            if isinstance(err, dict):
                message = err.get("Message") or err.get("message") or ""
            message = message or data.get("Message") or data.get("message") or ""
        raise AutoClaimError(message or f"HTTP {resp.status_code}: {json.dumps(data, ensure_ascii=False)[:300]}")

    if isinstance(data, dict) and (data.get("Success") is False or data.get("success") is False):
        err = data.get("Error") or data.get("error") or {}
        message = ""
        if isinstance(err, dict):
            message = err.get("Message") or err.get("message") or ""
        message = (
            message
            or data.get("Message")
            or data.get("message")
            or json.dumps(data, ensure_ascii=False)[:300]
        )
        raise AutoClaimError(message)

    if isinstance(data, dict) and "Data" in data:
        return data["Data"]
    if isinstance(data, dict) and "data" in data:
        return data["data"]
    return data


def make_session(base: str) -> requests.Session:
    session = requests.Session()
    session.verify = False
    session.headers.update(
        {
            "User-Agent": "Mozilla/5.0 auto_claim/1.0",
            "Accept": "application/json, text/plain, */*",
            "Origin": base,
            "Referer": f"{base}/Challenge",
        }
    )
    return session


def login(base: str, account: str, password: str) -> Tuple[requests.Session, Dict[str, Any]]:
    """登入並回傳已帶 CSRF token 的 session 與使用者資料。

    目前網站前端使用 anime_csrf cookie 與 X-CSRF-Token；此函式也保留 Bearer token
    相容處理，以便舊版或替代 API 回應 JWT token 時仍可運作。
    """
    session = make_session(base)

    csrf_token = ""
    try:
        csrf_payload = unwrap(session.get(f"{base}/api/auth/csrf", timeout=30))
        if isinstance(csrf_payload, dict):
            csrf_token = csrf_payload.get("csrf_token") or csrf_payload.get("csrfToken") or ""
    except Exception:
        csrf_token = ""

    headers = {"X-CSRF-Token": csrf_token} if csrf_token else {}
    login_payload: Optional[Dict[str, Any]] = None
    last_error: Optional[Exception] = None

    # 實際前端使用 account；若站台或舊版 API 使用 username，第二次再嘗試 username。
    for key in ("account", "username"):
        try:
            payload = unwrap(
                session.post(
                    f"{base}/api/auth/login",
                    json={key: account, "password": password},
                    headers=headers,
                    timeout=30,
                )
            )
            login_payload = payload if isinstance(payload, dict) else {}
            break
        except Exception as exc:
            last_error = exc

    if login_payload is None:
        raise AutoClaimError(f"登入失敗：{last_error}")

    next_csrf = (
        login_payload.get("csrf_token")
        or login_payload.get("csrfToken")
        or session.cookies.get("anime_csrf")
    )
    if next_csrf:
        session.headers.update({"X-CSRF-Token": next_csrf})

    jwt_token = (
        login_payload.get("token")
        or login_payload.get("access_token")
        or login_payload.get("jwt")
    )
    if jwt_token:
        session.headers.update({"Authorization": f"Bearer {jwt_token}"})

    me = unwrap(session.get(f"{base}/api/me", timeout=30))
    return session, me if isinstance(me, dict) else {}


def parse_csv(value: str, allowed: Iterable[str], field_name: str) -> List[str]:
    allowed_set = set(allowed)
    result = [x.strip() for x in value.split(",") if x.strip()]
    invalid = [x for x in result if x not in allowed_set]
    if invalid:
        raise AutoClaimError(f"{field_name} 包含不支援的值：{', '.join(invalid)}")
    if not result:
        raise AutoClaimError(f"{field_name} 不能為空")
    return result


def extract_items(payload: Any) -> Tuple[List[Dict[str, Any]], int]:
    """從不同 API 形態取出 items 與 total。"""
    if isinstance(payload, dict):
        items = payload.get("items") or payload.get("Items") or payload.get("records") or payload.get("Records") or []
        total = payload.get("total") or payload.get("Total") or payload.get("count") or payload.get("Count") or len(items)
        return items if isinstance(items, list) else [], int(total or 0)
    if isinstance(payload, list):
        return payload, len(payload)
    return [], 0


def fetch_problem_list(session: requests.Session, base: str, source: str, status: str, page_size: int) -> List[Dict[str, Any]]:
    """分頁抓取指定來源與狀態的任務清單。

    優先使用目前 auto_submit 已驗證的 /api/guild-board/problems；若站台回到舊端點，
    會自動降級嘗試 /api/guild-board。
    """
    items: List[Dict[str, Any]] = []
    page = 1
    endpoint_candidates = ["/api/guild-board/problems", "/api/guild-board"]
    endpoint = endpoint_candidates[0]

    while True:
        url = (
            f"{base}{endpoint}?page={page}&pageSize={page_size}"
            f"&status={status}&sortBy=latest&source={source}"
        )
        try:
            payload = unwrap(session.get(url, timeout=45))
        except Exception:
            if page == 1 and endpoint == endpoint_candidates[0]:
                endpoint = endpoint_candidates[1]
                continue
            raise

        batch, total = extract_items(payload)
        for item in batch:
            if isinstance(item, dict):
                item["_source"] = source
                item["_queryStatus"] = status
                items.append(item)

        if not batch or len(items) >= total:
            break
        page += 1

    return items


def reward_text(item: Dict[str, Any]) -> str:
    parts: List[str] = []
    if (item.get("rewardXp") or 0) > 0:
        parts.append(f"{item.get('rewardXp')} XP")
    if (item.get("rewardGold") or 0) > 0:
        parts.append(f"{item.get('rewardGold')} 金幣")
    reward_items = item.get("rewardItems") or []
    if isinstance(reward_items, list):
        parts.extend(str(x) for x in reward_items if x)
    return "；".join(parts) if parts else "未設定或未回傳獎勵內容"


def collect_targets(
    session: requests.Session,
    base: str,
    sources: List[str],
    statuses: List[str],
    limit: int,
    page_size: int,
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    counts: Dict[str, int] = {}
    targets: List[Dict[str, Any]] = []
    seen_submission_ids = set()

    for source in sources:
        for status in statuses:
            try:
                items = fetch_problem_list(session, base, source, status, page_size)
            except Exception as exc:
                print(f"讀取 {source}/{status} 失敗：{exc}")
                items = []
            counts[f"{source}:{status}"] = len(items)

            for item in items:
                if not isinstance(item, dict):
                    continue
                submission_id = item.get("passedSubmissionId") or item.get("submissionId")
                if not (item.get("canClaimReward") and submission_id):
                    continue
                if submission_id in seen_submission_ids:
                    continue
                seen_submission_ids.add(submission_id)
                item["_source"] = source
                item["_queryStatus"] = status
                targets.append(item)
                if limit > 0 and len(targets) >= limit:
                    return targets, counts

    return targets, counts


def prepare_records(targets: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    total = len(targets)
    for idx, item in enumerate(targets, 1):
        source = item.get("_source") or item.get("source") or "unknown"
        title = item.get("title") or item.get("problemTitle") or item.get("problemId") or "未命名任務"
        submission_id = item.get("passedSubmissionId") or item.get("submissionId")
        problem_id = item.get("problemId") or item.get("id") or ""
        record: Dict[str, Any] = {
            "index": idx,
            "problemId": problem_id,
            "submissionId": submission_id,
            "title": title,
            "source": source,
            "sourceLabel": SOURCE_LABELS.get(source, source),
            "userStatus": item.get("userStatus") or item.get("_queryStatus") or "passed",
            "canClaimReward": bool(item.get("canClaimReward")),
            "rewardClaimedBefore": bool(item.get("rewardClaimed")),
            "reward": {
                "xp": item.get("rewardXp") or 0,
                "gold": item.get("rewardGold") or 0,
                "items": item.get("rewardItems") if isinstance(item.get("rewardItems"), list) else [],
                "text": reward_text(item),
            },
            "claimed": False,
            "status": "ready",
            "message": "",
        }
        print(
            f"[{idx}/{total}] 可領取：{SOURCE_LABELS.get(source, source)} | "
            f"{title} | submission={submission_id} | {record['reward']['text']}"
        )
        records.append(record)
    return records


def claim_records(session: requests.Session, base: str, records: List[Dict[str, Any]], sleep_seconds: float) -> None:
    ready = [r for r in records if r.get("status") == "ready"]
    total = len(ready)
    for idx, record in enumerate(ready, 1):
        submission_id = record.get("submissionId")
        title = record.get("title") or submission_id
        source = record.get("source")
        try:
            print(f"[{idx}/{total}] 正式領取：{SOURCE_LABELS.get(source, source)} | {title}")
            response = unwrap(
                session.post(
                    f"{base}/api/problem-submissions/{requests.utils.quote(str(submission_id), safe='')}/claim-reward",
                    json={},
                    timeout=45,
                )
            )
            record["claimed"] = True
            record["status"] = "claimed"
            if isinstance(response, dict):
                record["response"] = response
                msg = response.get("message") or response.get("Message") or ""
                if msg:
                    record["message"] = str(msg)
            print("  -> 已領取")
        except Exception as exc:
            record["status"] = "claim_error"
            record["message"] = str(exc)
            print(f"  !! 領取失敗：{exc}")
        time.sleep(max(0.0, sleep_seconds))


def summarize(records: List[Dict[str, Any]], counts: Dict[str, int], account: str, execute: bool) -> Dict[str, Any]:
    by_source: Dict[str, Dict[str, int]] = {}
    for record in records:
        source = record.get("source") or "unknown"
        bucket = by_source.setdefault(source, {"ready": 0, "claimed": 0, "errors": 0})
        if record.get("status") in ("ready", "claimed"):
            bucket["ready"] += 1
        if record.get("claimed"):
            bucket["claimed"] += 1
        if record.get("status") == "claim_error":
            bucket["errors"] += 1

    return {
        "account": account,
        "counts": counts,
        "totalClaimable": len(records),
        "claimed": sum(1 for r in records if r.get("claimed")),
        "claimErrors": sum(1 for r in records if r.get("status") == "claim_error"),
        "execute": execute,
        "bySource": by_source,
    }


def escape_table(value: Any, max_len: int = 260) -> str:
    text = str(value if value is not None else "")
    text = text.replace("|", "\\|").replace("\n", " ").replace("\r", " ")
    if len(text) > max_len:
        text = text[: max_len - 3] + "..."
    return text


def write_outputs(
    output_dir: Path,
    account: str,
    records: List[Dict[str, Any]],
    summary: Dict[str, Any],
) -> Tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    safe_account = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in account)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = output_dir / f"auto_claim_result_{safe_account}_{stamp}.json"
    md_path = output_dir / f"auto_claim_report_{safe_account}_{stamp}.md"

    with json_path.open("w", encoding="utf-8") as fh:
        json.dump({"summary": summary, "records": records}, fh, ensure_ascii=False, indent=2)

    lines = [
        "# auto_claim 執行報告",
        "",
        f"帳號：`{account}`。本報告由 `auto_claim` 自動產生。",
        "",
        "| 指標 | 數量 |",
        "|---|---:|",
        f"| 可領取獎勵題目 | {summary['totalClaimable']} |",
        f"| 已正式領取 | {summary['claimed']} |",
        f"| 領取錯誤 | {summary['claimErrors']} |",
        f"| 是否正式執行 | {summary['execute']} |",
        "",
        "## 清單統計",
        "",
        "| 來源/狀態 | 題數 |",
        "|---|---:|",
    ]
    for key, value in summary.get("counts", {}).items():
        source, status = key.split(":", 1)
        lines.append(f"| {SOURCE_LABELS.get(source, source)} / {STATUS_LABELS.get(status, status)} | {value} |")

    lines.extend([
        "",
        "## 可領取與領取結果",
        "",
        "| # | 來源 | 題目 | Submission ID | 獎勵 | 狀態 | 訊息 |",
        "|---:|---|---|---|---|---|---|",
    ])
    for r in records:
        lines.append(
            "| {idx} | {source} | {title} | `{sid}` | {reward} | {status} | {msg} |".format(
                idx=r.get("index"),
                source=escape_table(r.get("sourceLabel")),
                title=escape_table(r.get("title")),
                sid=escape_table(r.get("submissionId"), 120),
                reward=escape_table((r.get("reward") or {}).get("text")),
                status=escape_table(r.get("status")),
                msg=escape_table(r.get("message")),
            )
        )

    errors = [r for r in records if r.get("status") == "claim_error"]
    if errors:
        lines.extend(["", "## 錯誤摘要", "", "| 題目 | 訊息 |", "|---|---|"])
        for r in errors:
            lines.append(f"| {escape_table(r.get('title'))} | {escape_table(r.get('message'))} |")

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path


def ask_credentials(args: argparse.Namespace) -> Tuple[str, str]:
    account = args.account or args.user or input("請輸入帳號：").strip()
    if not account:
        raise AutoClaimError("帳號不能為空")
    password = args.password or args.pass_ or getpass.getpass("請輸入密碼：")
    if not password:
        raise AutoClaimError("密碼不能為空")
    return account, password


def confirm_execution(summary: Dict[str, Any]) -> bool:
    print("\n即將正式領取上述所有可領取獎勵。")
    print("領取獎勵會變更帳號狀態；若只要檢查，請不要確認執行。")
    answer = input("確認繼續？輸入 YES 才會正式領取：").strip()
    return answer == "YES"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="自動領取 hellcss 冒險工會系統預設與玩家投稿的已通過任務獎勵。"
    )
    parser.add_argument("--base", default=DEFAULT_BASE, help=f"網站根網址，預設：{DEFAULT_BASE}")
    parser.add_argument("--account", help="帳號；不提供時會互動提示輸入")
    parser.add_argument("--user", help="帳號別名；等同 --account")
    parser.add_argument("--password", help="密碼；不提供時會互動提示輸入，建議不要在共用終端使用此參數")
    parser.add_argument("--pass", dest="pass_", help="密碼別名；等同 --password")
    parser.add_argument("--sources", default=",".join(DEFAULT_SOURCES), help="來源，以逗號分隔：system,player")
    parser.add_argument("--statuses", default=",".join(DEFAULT_STATUSES), help="狀態，以逗號分隔：passed")
    parser.add_argument("--limit", type=int, default=0, help="最多處理題數；0 表示不限制")
    parser.add_argument("--page-size", type=int, default=100, help="每頁讀取題數，預設 100")
    parser.add_argument("--sleep", type=float, default=0.25, help="每題領取後暫停秒數，預設 0.25")
    parser.add_argument("--output-dir", default="auto_claim_results", help="結果輸出資料夾")
    parser.add_argument("--dry-run", action="store_true", help="只掃描可領取獎勵，不正式領取；這也是預設行為")
    parser.add_argument("--confirm", action="store_true", help="掃描後詢問是否正式領取")
    parser.add_argument("--yes", "-y", action="store_true", help="掃描後不再詢問，直接正式領取")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    try:
        base = args.base.rstrip("/")
        sources = parse_csv(args.sources, DEFAULT_SOURCES, "sources")
        statuses = parse_csv(args.statuses, DEFAULT_STATUSES, "statuses")
        account, password = ask_credentials(args)

        session, me = login(base, account, password)
        display_account = me.get("account") or me.get("username") or account
        print("已登入：", json.dumps({"account": display_account, "name": me.get("name")}, ensure_ascii=False))

        targets, counts = collect_targets(session, base, sources, statuses, args.limit, max(1, args.page_size))
        print("清單統計：", json.dumps(counts, ensure_ascii=False))
        print("可領取獎勵題目數：", len(targets))

        records = prepare_records(targets)
        preliminary_summary = summarize(records, counts, account, execute=False)
        print("檢查摘要：", json.dumps(preliminary_summary, ensure_ascii=False))

        execute = False
        if args.yes:
            execute = True
        elif args.confirm and preliminary_summary["totalClaimable"] > 0:
            execute = confirm_execution(preliminary_summary)
        else:
            print("未正式領取；預設為 dry-run。若要直接領取，請加上 --yes；若要互動確認，請加上 --confirm。")

        if execute and preliminary_summary["totalClaimable"] > 0:
            claim_records(session, base, records, args.sleep)
        elif execute:
            print("沒有可領取獎勵，結束。")

        final_summary = summarize(records, counts, account, execute=execute)
        json_path, md_path = write_outputs(Path(args.output_dir), account, records, final_summary)
        print("結果 JSON：", json_path)
        print("摘要報告：", md_path)
        print("最終摘要：", json.dumps(final_summary, ensure_ascii=False))
        return 0 if final_summary["claimErrors"] == 0 else 2

    except KeyboardInterrupt:
        print("\n已中止。", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"錯誤：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
