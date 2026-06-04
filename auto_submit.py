#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
auto_submit

自動處理 hellcss.ddns.net 冒險工會任務：
1. 提示輸入帳號與密碼登入。
2. 掃描「系統預設」與「玩家投稿」來源中的「未開始」與「進行中」任務。
3. 對「未開始」任務先接受挑戰。
4. 讀取每題最新版本中的可提交 HTML/CSS/JS。
5. 送出提交並輸出 JSON 與 Markdown 報告。

預設流程會先掃描並顯示摘要，再詢問是否正式提交；若要跳過確認，可使用 --yes。
"""

import argparse
import getpass
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

DEFAULT_BASE = "https://hellcss.ddns.net"
DEFAULT_SOURCES = ["system", "player"]
DEFAULT_STATUSES = ["not_started", "in_progress"]
SOURCE_LABELS = {"system": "系統預設", "player": "玩家投稿"}
STATUS_LABELS = {"not_started": "未開始", "in_progress": "進行中"}


class AutoSubmitError(RuntimeError):
    """自動提交流程中的可預期錯誤。"""


def unwrap(resp: requests.Response) -> Any:
    """解析網站 API 包裝格式，遇到錯誤訊息時拋出可讀例外。"""
    try:
        data = resp.json()
    except Exception as exc:
        raise AutoSubmitError(f"非 JSON 回應 HTTP {resp.status_code}: {resp.text[:300]}") from exc

    if isinstance(data, dict) and data.get("Success") is False:
        err = data.get("Error") or {}
        message = (
            err.get("Message")
            or err.get("message")
            or data.get("Message")
            or data.get("message")
            or json.dumps(data, ensure_ascii=False)[:300]
        )
        raise AutoSubmitError(message)

    if isinstance(data, dict) and "Data" in data:
        return data["Data"]
    return data


def make_session(base: str) -> requests.Session:
    session = requests.Session()
    session.verify = False
    session.headers.update(
        {
            "User-Agent": "Mozilla/5.0 auto_submit/1.0",
            "Accept": "application/json, text/plain, */*",
            "Origin": base,
            "Referer": f"{base}/Challenge",
        }
    )
    return session


def login(base: str, account: str, password: str) -> Tuple[requests.Session, Dict[str, Any]]:
    """登入並回傳已帶 CSRF token 的 session 與使用者資料。"""
    session = make_session(base)
    csrf_payload = unwrap(session.get(f"{base}/api/auth/csrf", timeout=30))
    csrf_token = csrf_payload.get("csrf_token")
    if not csrf_token:
        raise AutoSubmitError("無法取得 CSRF token")

    login_payload = unwrap(
        session.post(
            f"{base}/api/auth/login",
            json={"account": account, "password": password},
            headers={"X-CSRF-Token": csrf_token},
            timeout=30,
        )
    )
    token = login_payload.get("csrf_token") or session.cookies.get("anime_csrf")
    if token:
        session.headers.update({"X-CSRF-Token": token})

    me = unwrap(session.get(f"{base}/api/me", timeout=30))
    return session, me


def fetch_problem_list(session: requests.Session, base: str, source: str, status: str) -> List[Dict[str, Any]]:
    """分頁抓取指定來源與狀態的任務清單。"""
    items: List[Dict[str, Any]] = []
    page = 1
    while True:
        url = (
            f"{base}/api/guild-board/problems"
            f"?page={page}&pageSize=100&status={status}&sortBy=latest&source={source}"
        )
        data = unwrap(session.get(url, timeout=45))
        batch = data.get("items") or []
        for item in batch:
            item["_source"] = source
            item["_queryStatus"] = status
        items.extend(batch)

        total = data.get("total") or len(items)
        if len(items) >= total or not batch:
            break
        page += 1
    return items


def latest_version(session: requests.Session, base: str, problem_id: str) -> Dict[str, Any]:
    versions = unwrap(session.get(f"{base}/api/problems/{problem_id}/versions", timeout=45))
    if not versions:
        raise AutoSubmitError("沒有版本資料")
    return versions[0]


def code_from_version(version: Dict[str, Any]) -> Tuple[str, str, str, str]:
    """優先取 goldHtml/goldCss/goldJs；若不存在則使用 starterHtml/starterCss/starterJs。"""
    html_key = "goldHtml" if version.get("goldHtml") is not None else "starterHtml"
    css_key = "goldCss" if version.get("goldCss") is not None else "starterCss"
    js_key = "goldJs" if version.get("goldJs") is not None else "starterJs"
    html = version.get(html_key) or ""
    css = version.get(css_key) or ""
    js = version.get(js_key) or ""
    code_source = "/".join([html_key, css_key, js_key])
    return html, css, js, code_source


def parse_csv(value: str, allowed: Iterable[str], field_name: str) -> List[str]:
    allowed_set = set(allowed)
    result = [x.strip() for x in value.split(",") if x.strip()]
    invalid = [x for x in result if x not in allowed_set]
    if invalid:
        raise AutoSubmitError(f"{field_name} 包含不支援的值：{', '.join(invalid)}")
    if not result:
        raise AutoSubmitError(f"{field_name} 不能為空")
    return result


def collect_targets(
    session: requests.Session,
    base: str,
    sources: List[str],
    statuses: List[str],
    limit: int = 0,
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    counts: Dict[str, int] = {}
    targets: List[Dict[str, Any]] = []
    seen = set()

    for source in sources:
        for status in statuses:
            try:
                items = fetch_problem_list(session, base, source, status)
            except Exception as exc:
                print(f"讀取 {source}/{status} 失敗：{exc}")
                items = []
            counts[f"{source}:{status}"] = len(items)
            for item in items:
                problem_id = item.get("problemId")
                if not problem_id:
                    continue
                key = (source, problem_id)
                if key in seen:
                    continue
                seen.add(key)
                targets.append(item)

    if limit > 0:
        targets = targets[:limit]
    return targets, counts


def prepare_records(session: requests.Session, base: str, targets: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    total = len(targets)
    for idx, item in enumerate(targets, 1):
        problem_id = item.get("problemId")
        source = item.get("_source") or "unknown"
        initial_status = item.get("userStatus") or item.get("_queryStatus") or "unknown"
        title = item.get("title") or problem_id
        record: Dict[str, Any] = {
            "index": idx,
            "problemId": problem_id,
            "title": title,
            "source": source,
            "sourceLabel": SOURCE_LABELS.get(source, source),
            "initialUserStatus": initial_status,
            "initialUserStatusLabel": STATUS_LABELS.get(initial_status, initial_status),
            "accepted": False,
            "submitted": False,
            "status": "pending",
            "message": "",
            "lengths": {},
            "codeSource": "",
        }
        try:
            version = latest_version(session, base, problem_id)
            html, css, js, code_source = code_from_version(version)
            record["lengths"] = {"html": len(html), "css": len(css), "js": len(js)}
            record["codeSource"] = code_source
            record["_html"] = html
            record["_css"] = css
            record["_js"] = js
            if not (html.strip() or css.strip() or js.strip()):
                raise AutoSubmitError("版本沒有可提交的 HTML/CSS/JS")
            record["status"] = "ready"
            print(
                f"[{idx}/{total}] 可提交：{SOURCE_LABELS.get(source, source)}/"
                f"{STATUS_LABELS.get(initial_status, initial_status)} | {title} | "
                f"len={len(html)}/{len(css)}/{len(js)}"
            )
        except Exception as exc:
            record["status"] = "prepare_error"
            record["message"] = str(exc)
            print(f"[{idx}/{total}] 準備失敗：{title} | {exc}")
        records.append(record)
    return records


def submit_records(
    session: requests.Session,
    base: str,
    records: List[Dict[str, Any]],
    sleep_seconds: float,
) -> None:
    ready = [r for r in records if r.get("status") == "ready"]
    total = len(ready)
    for idx, record in enumerate(ready, 1):
        problem_id = record["problemId"]
        title = record["title"]
        initial_status = record.get("initialUserStatus")
        source = record.get("source")
        try:
            print(
                f"[{idx}/{total}] 正式處理：{SOURCE_LABELS.get(source, source)}/"
                f"{STATUS_LABELS.get(initial_status, initial_status)} | {title}"
            )
            if initial_status == "not_started":
                try:
                    unwrap(session.post(f"{base}/api/problems/{problem_id}/accept", json={}, timeout=45))
                    record["accepted"] = True
                except Exception as exc:
                    # 若網站回覆已接受或已在進行中，後續提交仍可能成功，因此保留訊息但不中止。
                    record["message"] += f"accept: {exc}; "

            unwrap(
                session.post(
                    f"{base}/api/problems/{problem_id}/submissions",
                    json={
                        "html": record.pop("_html", ""),
                        "css": record.pop("_css", ""),
                        "js": record.pop("_js", ""),
                    },
                    timeout=60,
                )
            )
            record["submitted"] = True
            record["status"] = "submitted"
            print("  -> 已繳交")
        except Exception as exc:
            # 清掉大字串，避免結果檔過大。
            record.pop("_html", None)
            record.pop("_css", None)
            record.pop("_js", None)
            record["status"] = "submit_error"
            record["message"] += str(exc)
            print(f"  !! 繳交失敗：{exc}")
        time.sleep(max(0.0, sleep_seconds))

    for record in records:
        record.pop("_html", None)
        record.pop("_css", None)
        record.pop("_js", None)


def summarize(records: List[Dict[str, Any]], counts: Dict[str, int], account: str, execute: bool) -> Dict[str, Any]:
    return {
        "account": account,
        "counts": counts,
        "total": len(records),
        "ready": sum(1 for r in records if r.get("status") in ("ready", "submitted")),
        "submitted": sum(1 for r in records if r.get("submitted")),
        "accepted": sum(1 for r in records if r.get("accepted")),
        "prepareErrors": sum(1 for r in records if r.get("status") == "prepare_error"),
        "submitErrors": sum(1 for r in records if r.get("status") == "submit_error"),
        "execute": execute,
    }


def write_outputs(
    output_dir: Path,
    account: str,
    records: List[Dict[str, Any]],
    summary: Dict[str, Any],
) -> Tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    safe_account = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in account)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    json_path = output_dir / f"auto_submit_result_{safe_account}_{stamp}.json"
    md_path = output_dir / f"auto_submit_report_{safe_account}_{stamp}.md"

    with json_path.open("w", encoding="utf-8") as fh:
        json.dump({"summary": summary, "records": records}, fh, ensure_ascii=False, indent=2)

    lines = [
        "# auto_submit 執行報告",
        "",
        f"帳號：`{account}`。本報告由 `auto_submit` 自動產生。",
        "",
        "| 指標 | 數量 |",
        "|---|---:|",
        f"| 掃描到的目標題目 | {summary['total']} |",
        f"| 可提交題目 | {summary['ready']} |",
        f"| 已接受挑戰 | {summary['accepted']} |",
        f"| 已正式繳交 | {summary['submitted']} |",
        f"| 準備階段錯誤 | {summary['prepareErrors']} |",
        f"| 提交階段錯誤 | {summary['submitErrors']} |",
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

    errors = [r for r in records if r.get("status") in ("prepare_error", "submit_error")]
    if errors:
        lines.extend(["", "## 錯誤摘要", "", "| 題目 | 階段 | 訊息 |", "|---|---|---|"])
        for r in errors:
            msg = str(r.get("message", "")).replace("|", "\\|")[:300]
            lines.append(f"| {r.get('title')} | {r.get('status')} | {msg} |")

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path


def ask_credentials(args: argparse.Namespace) -> Tuple[str, str]:
    account = args.account or input("請輸入帳號：").strip()
    if not account:
        raise AutoSubmitError("帳號不能為空")
    password = args.password or getpass.getpass("請輸入密碼：")
    if not password:
        raise AutoSubmitError("密碼不能為空")
    return account, password


def confirm_execution(summary: Dict[str, Any]) -> bool:
    print("\n即將正式接受與繳交上述可提交題目。")
    print("這會建立正式提交紀錄；未開始題目會先執行接受挑戰，可能消耗網站內資源。")
    answer = input("確認繼續？輸入 YES 才會正式提交：").strip()
    return answer == "YES"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="自動提交 hellcss 冒險工會系統預設與玩家投稿的未開始／進行中任務。"
    )
    parser.add_argument("--base", default=DEFAULT_BASE, help=f"網站根網址，預設：{DEFAULT_BASE}")
    parser.add_argument("--account", help="帳號；不提供時會互動提示輸入")
    parser.add_argument("--password", help="密碼；不提供時會互動提示輸入，建議不要在共用終端使用此參數")
    parser.add_argument("--sources", default=",".join(DEFAULT_SOURCES), help="來源，以逗號分隔：system,player")
    parser.add_argument("--statuses", default=",".join(DEFAULT_STATUSES), help="狀態，以逗號分隔：not_started,in_progress")
    parser.add_argument("--limit", type=int, default=0, help="最多處理題數；0 表示不限制")
    parser.add_argument("--sleep", type=float, default=0.35, help="每題提交後暫停秒數，預設 0.35")
    parser.add_argument("--output-dir", default="auto_submit_results", help="結果輸出資料夾")
    parser.add_argument("--dry-run", action="store_true", help="只掃描與檢查可提交內容，不正式提交")
    parser.add_argument("--yes", "-y", action="store_true", help="掃描後不再詢問，直接正式提交")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    try:
        sources = parse_csv(args.sources, DEFAULT_SOURCES, "sources")
        statuses = parse_csv(args.statuses, DEFAULT_STATUSES, "statuses")
        account, password = ask_credentials(args)

        session, me = login(args.base.rstrip("/"), account, password)
        display_account = me.get("account") or me.get("username") or account
        print("已登入：", json.dumps({"account": display_account, "name": me.get("name")}, ensure_ascii=False))

        targets, counts = collect_targets(session, args.base.rstrip("/"), sources, statuses, args.limit)
        print("清單統計：", json.dumps(counts, ensure_ascii=False))
        print("去重後待處理題目數：", len(targets))

        records = prepare_records(session, args.base.rstrip("/"), targets)
        preliminary_summary = summarize(records, counts, account, execute=False)
        print("檢查摘要：", json.dumps(preliminary_summary, ensure_ascii=False))

        execute = False
        if args.dry_run:
            execute = False
        elif preliminary_summary["ready"] <= 0:
            print("沒有可提交題目，結束。")
            execute = False
        elif args.yes:
            execute = True
        else:
            execute = confirm_execution(preliminary_summary)

        if execute:
            submit_records(session, args.base.rstrip("/"), records, args.sleep)
        else:
            print("未正式提交；僅輸出檢查結果。")

        final_summary = summarize(records, counts, account, execute=execute)
        json_path, md_path = write_outputs(Path(args.output_dir), account, records, final_summary)
        print("結果 JSON：", json_path)
        print("摘要報告：", md_path)
        print("最終摘要：", json.dumps(final_summary, ensure_ascii=False))
        return 0 if final_summary["prepareErrors"] == 0 and final_summary["submitErrors"] == 0 else 2

    except KeyboardInterrupt:
        print("\n已中止。", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"錯誤：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
