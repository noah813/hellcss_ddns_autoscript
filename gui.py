#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HellCSS 冒險工會自動腳本 - GUI 介面"""

import sys
import json
import threading
import base64
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
from pathlib import Path
from typing import Any, Dict, List, Optional

import auto_submit as submit_mod
import auto_claim as claim_mod

USER_FILE = Path(".user.json")
BASE_URL = "https://hellcss.ddns.net"
DARK_BG = "#1e1e1e"
DARK_FG = "#d4d4d4"


# ── 帳號儲存 ──────────────────────────────────────────────────────────────

def _encode_pw(pw: str) -> str:
    return base64.b64encode(pw.encode("utf-8")).decode("ascii")


def _decode_pw(encoded: str) -> str:
    try:
        return base64.b64decode(encoded.encode("ascii")).decode("utf-8")
    except Exception:
        return encoded


def load_users() -> List[Dict[str, str]]:
    if not USER_FILE.exists():
        return []
    try:
        return json.loads(USER_FILE.read_text(encoding="utf-8")).get("saved_users", [])
    except Exception:
        return []


def save_user(account: str, password: str) -> None:
    users = load_users()
    for u in users:
        if u.get("account") == account:
            u["password"] = _encode_pw(password)
            break
    else:
        users.append({"account": account, "password": _encode_pw(password)})
    USER_FILE.write_text(
        json.dumps({"saved_users": users}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


# ── stdout 重定向 ─────────────────────────────────────────────────────────

class WidgetRedirector:
    """將 stdout 的 print 輸出導向指定 Text widget，同時保留原本 stdout。"""

    def __init__(self, widget: tk.Text):
        self.widget = widget
        self._orig = sys.__stdout__

    def write(self, text: str):
        if self._orig:
            try:
                self._orig.write(text)
            except Exception:
                pass
        self.widget.after(0, self._insert, text)

    def _insert(self, text: str):
        self.widget.configure(state=tk.NORMAL)
        self.widget.insert(tk.END, text)
        self.widget.see(tk.END)
        self.widget.configure(state=tk.DISABLED)

    def flush(self):
        if self._orig:
            try:
                self._orig.flush()
            except Exception:
                pass


# ── 主應用程式 ────────────────────────────────────────────────────────────

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("HellCSS 冒險工會自動腳本")
        self.minsize(640, 500)
        self.resizable(True, True)

        self.session: Optional[Any] = None
        self.account: str = ""
        self.stop_event = threading.Event()
        self._active_run_btn: Optional[tk.Button] = None
        self._active_stop_btn: Optional[tk.Button] = None
        self._active_status: Optional[tk.Label] = None

        self._frames: Dict[str, tk.Frame] = {}
        self._build_all()
        self._switch("login")

    # ── 框架切換 ──────────────────────────────────────────────────────────

    def _build_all(self):
        self._build_login()
        self._build_main()
        self._build_submit()
        self._build_claim()

    def _switch(self, name: str):
        for f in self._frames.values():
            f.pack_forget()
        self._frames[name].pack(fill=tk.BOTH, expand=True)

    # ── 登入頁 ────────────────────────────────────────────────────────────

    def _build_login(self):
        f = tk.Frame(self, padx=50, pady=40)
        self._frames["login"] = f

        tk.Label(f, text="HellCSS 冒險工會自動腳本", font=("", 15, "bold")).pack(pady=(0, 6))
        tk.Label(f, text="請登入您的帳號", fg="gray").pack(pady=(0, 22))

        form = tk.Frame(f)
        form.pack()

        tk.Label(form, text="帳號：", anchor="e").grid(row=0, column=0, sticky="e", pady=7)
        self._acct_var = tk.StringVar()
        self._acct_combo = ttk.Combobox(form, textvariable=self._acct_var, width=26)
        self._acct_combo.grid(row=0, column=1, pady=7)
        self._acct_combo.bind("<<ComboboxSelected>>", self._autofill_pw)

        tk.Label(form, text="密碼：", anchor="e").grid(row=1, column=0, sticky="e", pady=7)
        self._pw_var = tk.StringVar()
        self._pw_entry = tk.Entry(form, textvariable=self._pw_var, show="●", width=28)
        self._pw_entry.grid(row=1, column=1, pady=7)
        self._pw_entry.bind("<Return>", lambda _e: self._do_login())

        self._remember_var = tk.BooleanVar(value=True)
        tk.Checkbutton(f, text="記住此帳號密碼", variable=self._remember_var).pack(pady=5)

        self._login_btn = tk.Button(
            f, text="登 入", command=self._do_login,
            bg="#43A047", fg="white", font=("", 11, "bold"),
            padx=40, pady=6, cursor="hand2",
        )
        self._login_btn.pack(pady=14)

        self._login_msg = tk.Label(f, text="", fg="red", wraplength=420)
        self._login_msg.pack()

        self._refresh_combo()

    def _refresh_combo(self):
        users = load_users()
        accounts = [u["account"] for u in users if u.get("account")]
        self._acct_combo["values"] = accounts
        if accounts:
            self._acct_combo.set(accounts[0])
            self._autofill_pw(None)

    def _autofill_pw(self, _event):
        acct = self._acct_var.get()
        for u in load_users():
            if u.get("account") == acct:
                self._pw_var.set(_decode_pw(u.get("password", "")))
                return

    def _do_login(self):
        acct = self._acct_var.get().strip()
        pw = self._pw_var.get()
        if not acct:
            self._login_msg.config(text="請輸入帳號")
            return
        if not pw:
            self._login_msg.config(text="請輸入密碼")
            return

        self._login_btn.config(state=tk.DISABLED, text="登入中…")
        self._login_msg.config(text="連線中…", fg="#1565C0")

        def worker():
            try:
                session, me = submit_mod.login(BASE_URL, acct, pw)
                display = me.get("account") or me.get("username") or acct
                if self._remember_var.get():
                    save_user(acct, pw)
                self.after(0, self._on_login_ok, session, display)
            except Exception as exc:
                self.after(0, self._on_login_fail, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_login_ok(self, session, display_account):
        self.session = session
        self.account = display_account
        self._login_btn.config(state=tk.NORMAL, text="登 入")
        self._login_msg.config(text="", fg="red")
        self._refresh_combo()
        self._welcome_lbl.config(text=f"歡迎，{self.account}！")
        self._switch("main")

    def _on_login_fail(self, msg):
        self._login_btn.config(state=tk.NORMAL, text="登 入")
        self._login_msg.config(text=f"登入失敗：{msg}", fg="red")

    # ── 主選單 ────────────────────────────────────────────────────────────

    def _build_main(self):
        f = tk.Frame(self, padx=50, pady=40)
        self._frames["main"] = f

        self._welcome_lbl = tk.Label(f, text="歡迎！", font=("", 13, "bold"))
        self._welcome_lbl.pack(pady=(0, 28))

        cards = tk.Frame(f)
        cards.pack(expand=True)

        self._make_card(
            cards,
            title="自動提交",
            desc="自動接受挑戰並提交\n系統預設與玩家投稿任務",
            color="#1E88E5",
            cmd=lambda: self._switch("submit"),
        ).grid(row=0, column=0, padx=18, pady=10, sticky="nsew")

        self._make_card(
            cards,
            title="自動領取",
            desc="自動領取已通過任務\n的獎勵（XP、金幣等）",
            color="#FB8C00",
            cmd=lambda: self._switch("claim"),
        ).grid(row=0, column=1, padx=18, pady=10, sticky="nsew")

        tk.Button(
            f, text="登出", command=self._logout,
            fg="gray", cursor="hand2", relief=tk.FLAT, font=("", 9),
        ).pack(pady=(24, 0))

    def _make_card(self, parent, title, desc, color, cmd):
        card = tk.Frame(parent, relief=tk.GROOVE, bd=2, padx=28, pady=20)
        tk.Label(card, text=title, font=("", 13, "bold")).pack()
        tk.Label(card, text=desc, fg="gray", justify=tk.CENTER).pack(pady=10)
        tk.Button(
            card, text="開始使用", command=cmd,
            bg=color, fg="white", cursor="hand2", padx=18, pady=5,
        ).pack()
        return card

    def _logout(self):
        self.session = None
        self.account = ""
        self._pw_var.set("")
        self._switch("login")

    # ── 自動提交頁 ────────────────────────────────────────────────────────

    def _build_submit(self):
        f = tk.Frame(self)
        self._frames["submit"] = f

        self._add_header(f, "自動提交", lambda: self._switch("main"))

        opts = tk.LabelFrame(f, text="選項", padx=14, pady=10)
        opts.pack(fill=tk.X, padx=15, pady=10)

        tk.Label(opts, text="來源：").grid(row=0, column=0, sticky="w", pady=4)
        self._sub_src_sys = tk.BooleanVar(value=True)
        self._sub_src_ply = tk.BooleanVar(value=True)
        tk.Checkbutton(opts, text="系統預設", variable=self._sub_src_sys).grid(row=0, column=1, sticky="w")
        tk.Checkbutton(opts, text="玩家投稿", variable=self._sub_src_ply).grid(row=0, column=2, sticky="w")

        tk.Label(opts, text="狀態：").grid(row=1, column=0, sticky="w", pady=4)
        self._sub_st_ns = tk.BooleanVar(value=True)
        self._sub_st_ip = tk.BooleanVar(value=True)
        tk.Checkbutton(opts, text="未開始", variable=self._sub_st_ns).grid(row=1, column=1, sticky="w")
        tk.Checkbutton(opts, text="進行中", variable=self._sub_st_ip).grid(row=1, column=2, sticky="w")

        self._sub_dryrun = tk.BooleanVar(value=False)
        self._sub_yes = tk.BooleanVar(value=False)
        tk.Checkbutton(opts, text="Dry-run（只掃描，不提交）", variable=self._sub_dryrun).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=4
        )
        tk.Checkbutton(opts, text="直接提交（不再詢問確認）", variable=self._sub_yes).grid(
            row=2, column=2, columnspan=2, sticky="w", pady=4
        )

        tk.Label(opts, text="限制題數：").grid(row=3, column=0, sticky="w", pady=4)
        self._sub_limit = tk.IntVar(value=0)
        tk.Spinbox(opts, from_=0, to=9999, textvariable=self._sub_limit, width=7).grid(row=3, column=1, sticky="w")
        tk.Label(opts, text="（0＝不限）", fg="gray").grid(row=3, column=2, sticky="w")

        tk.Label(opts, text="暫停秒數：").grid(row=4, column=0, sticky="w", pady=4)
        self._sub_sleep = tk.StringVar(value="0.35")
        tk.Entry(opts, textvariable=self._sub_sleep, width=8).grid(row=4, column=1, sticky="w")

        ctrl = tk.Frame(f)
        ctrl.pack(fill=tk.X, padx=15, pady=5)
        self._sub_run_btn = tk.Button(
            ctrl, text="▶  執行", command=self._run_submit,
            bg="#43A047", fg="white", font=("", 10, "bold"), cursor="hand2", padx=14,
        )
        self._sub_run_btn.pack(side=tk.LEFT)
        self._sub_stop_btn = tk.Button(
            ctrl, text="■  停止", command=self._stop_task,
            bg="#e53935", fg="white", cursor="hand2", padx=14, state=tk.DISABLED,
        )
        self._sub_stop_btn.pack(side=tk.LEFT, padx=8)
        self._sub_status = tk.Label(ctrl, text="", fg="#1565C0")
        self._sub_status.pack(side=tk.LEFT)

        tk.Label(f, text="輸出：").pack(anchor="w", padx=15)
        self._sub_out = scrolledtext.ScrolledText(
            f, state=tk.DISABLED, font=("Consolas", 9),
            bg=DARK_BG, fg=DARK_FG, height=14,
        )
        self._sub_out.pack(fill=tk.BOTH, expand=True, padx=15, pady=(0, 15))

    def _run_submit(self):
        if not self.session:
            messagebox.showerror("錯誤", "請先登入")
            return
        sources = (["system"] if self._sub_src_sys.get() else []) + (["player"] if self._sub_src_ply.get() else [])
        statuses = (["not_started"] if self._sub_st_ns.get() else []) + (["in_progress"] if self._sub_st_ip.get() else [])
        if not sources:
            messagebox.showwarning("警告", "請至少選擇一個來源")
            return
        if not statuses:
            messagebox.showwarning("警告", "請至少選擇一個狀態")
            return

        self._clear_out(self._sub_out)
        self._set_running(self._sub_run_btn, self._sub_stop_btn, self._sub_status)
        args = {
            "sources": sources, "statuses": statuses,
            "dry_run": self._sub_dryrun.get(), "yes": self._sub_yes.get(),
            "limit": self._sub_limit.get(),
            "sleep": self._safe_float(self._sub_sleep.get(), 0.35),
        }
        redir = WidgetRedirector(self._sub_out)
        self._run_in_thread(self._exec_submit, args, redir)

    def _exec_submit(self, args: dict, redir: WidgetRedirector):
        old = sys.stdout
        sys.stdout = redir
        try:
            base = BASE_URL
            targets, counts = submit_mod.collect_targets(
                self.session, base, args["sources"], args["statuses"], args["limit"]
            )
            print("清單統計：", json.dumps(counts, ensure_ascii=False))
            print("待處理題目數：", len(targets))

            if self.stop_event.is_set():
                print("\n已停止。")
                return

            records = submit_mod.prepare_records(self.session, base, targets)
            summary0 = submit_mod.summarize(records, counts, self.account, execute=False)
            print("摘要：", json.dumps(summary0, ensure_ascii=False))

            execute = False
            if args["dry_run"]:
                print("\nDry-run 模式，不正式提交。")
            elif summary0["ready"] <= 0:
                print("\n無可提交題目，結束。")
            elif args["yes"]:
                execute = True
            else:
                execute = self._ask_confirm(
                    "確認提交",
                    f"共 {summary0['ready']} 題可提交。\n"
                    "未開始題目將先接受挑戰，會建立正式提交紀錄。\n\n確認繼續？",
                )

            if self.stop_event.is_set():
                print("\n已停止。")
                return

            if execute:
                submit_mod.submit_records(self.session, base, records, args["sleep"])
            else:
                print("未正式提交。")

            summary1 = submit_mod.summarize(records, counts, self.account, execute=execute)
            jp, mp = submit_mod.write_outputs(
                Path("auto_submit_results"), self.account, records, summary1
            )
            print("\n結果 JSON：", jp)
            print("摘要報告：", mp)
            print("最終摘要：", json.dumps(summary1, ensure_ascii=False))
            print("\n✔ 完成！")
        except Exception as exc:
            print(f"\n錯誤：{exc}")
        finally:
            sys.stdout = old

    # ── 自動領取頁 ────────────────────────────────────────────────────────

    def _build_claim(self):
        f = tk.Frame(self)
        self._frames["claim"] = f

        self._add_header(f, "自動領取", lambda: self._switch("main"))

        opts = tk.LabelFrame(f, text="選項", padx=14, pady=10)
        opts.pack(fill=tk.X, padx=15, pady=10)

        tk.Label(opts, text="來源：").grid(row=0, column=0, sticky="w", pady=4)
        self._clm_src_sys = tk.BooleanVar(value=True)
        self._clm_src_ply = tk.BooleanVar(value=True)
        tk.Checkbutton(opts, text="系統預設", variable=self._clm_src_sys).grid(row=0, column=1, sticky="w")
        tk.Checkbutton(opts, text="玩家投稿", variable=self._clm_src_ply).grid(row=0, column=2, sticky="w")

        self._clm_dryrun = tk.BooleanVar(value=True)
        self._clm_yes = tk.BooleanVar(value=False)
        tk.Checkbutton(opts, text="Dry-run（只掃描，不領取）", variable=self._clm_dryrun).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=4
        )
        tk.Checkbutton(opts, text="直接領取（不再詢問確認）", variable=self._clm_yes).grid(
            row=1, column=2, columnspan=2, sticky="w", pady=4
        )

        tk.Label(opts, text="限制題數：").grid(row=2, column=0, sticky="w", pady=4)
        self._clm_limit = tk.IntVar(value=0)
        tk.Spinbox(opts, from_=0, to=9999, textvariable=self._clm_limit, width=7).grid(row=2, column=1, sticky="w")
        tk.Label(opts, text="（0＝不限）", fg="gray").grid(row=2, column=2, sticky="w")

        tk.Label(opts, text="暫停秒數：").grid(row=3, column=0, sticky="w", pady=4)
        self._clm_sleep = tk.StringVar(value="0.25")
        tk.Entry(opts, textvariable=self._clm_sleep, width=8).grid(row=3, column=1, sticky="w")

        ctrl = tk.Frame(f)
        ctrl.pack(fill=tk.X, padx=15, pady=5)
        self._clm_run_btn = tk.Button(
            ctrl, text="▶  執行", command=self._run_claim,
            bg="#FB8C00", fg="white", font=("", 10, "bold"), cursor="hand2", padx=14,
        )
        self._clm_run_btn.pack(side=tk.LEFT)
        self._clm_stop_btn = tk.Button(
            ctrl, text="■  停止", command=self._stop_task,
            bg="#e53935", fg="white", cursor="hand2", padx=14, state=tk.DISABLED,
        )
        self._clm_stop_btn.pack(side=tk.LEFT, padx=8)
        self._clm_status = tk.Label(ctrl, text="", fg="#1565C0")
        self._clm_status.pack(side=tk.LEFT)

        tk.Label(f, text="輸出：").pack(anchor="w", padx=15)
        self._clm_out = scrolledtext.ScrolledText(
            f, state=tk.DISABLED, font=("Consolas", 9),
            bg=DARK_BG, fg=DARK_FG, height=14,
        )
        self._clm_out.pack(fill=tk.BOTH, expand=True, padx=15, pady=(0, 15))

    def _run_claim(self):
        if not self.session:
            messagebox.showerror("錯誤", "請先登入")
            return
        sources = (["system"] if self._clm_src_sys.get() else []) + (["player"] if self._clm_src_ply.get() else [])
        if not sources:
            messagebox.showwarning("警告", "請至少選擇一個來源")
            return

        self._clear_out(self._clm_out)
        self._set_running(self._clm_run_btn, self._clm_stop_btn, self._clm_status)
        args = {
            "sources": sources,
            "dry_run": self._clm_dryrun.get(), "yes": self._clm_yes.get(),
            "limit": self._clm_limit.get(),
            "sleep": self._safe_float(self._clm_sleep.get(), 0.25),
        }
        redir = WidgetRedirector(self._clm_out)
        self._run_in_thread(self._exec_claim, args, redir)

    def _exec_claim(self, args: dict, redir: WidgetRedirector):
        old = sys.stdout
        sys.stdout = redir
        try:
            base = BASE_URL
            targets, counts = claim_mod.collect_targets(
                self.session, base, args["sources"], ["passed"], args["limit"], 100
            )
            print("清單統計：", json.dumps(counts, ensure_ascii=False))
            print("可領取題目數：", len(targets))

            if self.stop_event.is_set():
                print("\n已停止。")
                return

            records = claim_mod.prepare_records(targets)
            summary0 = claim_mod.summarize(records, counts, self.account, execute=False)
            print("摘要：", json.dumps(summary0, ensure_ascii=False))

            execute = False
            if args["dry_run"] and not args["yes"]:
                print("\nDry-run 模式，不正式領取。")
            elif summary0["totalClaimable"] <= 0:
                print("\n無可領取獎勵，結束。")
            elif args["yes"]:
                execute = True
            else:
                execute = self._ask_confirm(
                    "確認領取",
                    f"共 {summary0['totalClaimable']} 題可領取獎勵。\n"
                    "領取後將變更帳號狀態。\n\n確認繼續？",
                )

            if self.stop_event.is_set():
                print("\n已停止。")
                return

            if execute and summary0["totalClaimable"] > 0:
                claim_mod.claim_records(self.session, base, records, args["sleep"])
            elif not execute:
                print("未正式領取。")

            summary1 = claim_mod.summarize(records, counts, self.account, execute=execute)
            jp, mp = claim_mod.write_outputs(
                Path("auto_claim_results"), self.account, records, summary1
            )
            print("\n結果 JSON：", jp)
            print("摘要報告：", mp)
            print("最終摘要：", json.dumps(summary1, ensure_ascii=False))
            print("\n✔ 完成！")
        except Exception as exc:
            print(f"\n錯誤：{exc}")
        finally:
            sys.stdout = old

    # ── 共用工具 ──────────────────────────────────────────────────────────

    def _add_header(self, parent: tk.Frame, title: str, back_cmd):
        bar = tk.Frame(parent, bg="#37474F")
        bar.pack(fill=tk.X)
        tk.Label(bar, text=f"  {title}", font=("", 12, "bold"), bg="#37474F", fg="white").pack(
            side=tk.LEFT, padx=10, pady=10
        )
        tk.Button(
            bar, text="← 返回", command=back_cmd,
            bg="#546E7A", fg="white", relief=tk.FLAT, cursor="hand2",
        ).pack(side=tk.RIGHT, padx=12, pady=9)

    def _clear_out(self, widget: tk.Text):
        widget.configure(state=tk.NORMAL)
        widget.delete(1.0, tk.END)
        widget.configure(state=tk.DISABLED)

    def _set_running(self, run_btn: tk.Button, stop_btn: tk.Button, status_lbl: tk.Label):
        self.stop_event.clear()
        self._active_run_btn = run_btn
        self._active_stop_btn = stop_btn
        self._active_status = status_lbl
        run_btn.config(state=tk.DISABLED)
        stop_btn.config(state=tk.NORMAL)
        status_lbl.config(text="執行中…", fg="#1565C0")

    def _task_done(self):
        if self._active_run_btn:
            self._active_run_btn.config(state=tk.NORMAL)
        if self._active_stop_btn:
            self._active_stop_btn.config(state=tk.DISABLED)
        if self._active_status:
            stopped = self.stop_event.is_set()
            self._active_status.config(
                text="已停止" if stopped else "已完成",
                fg="#e53935" if stopped else "#2E7D32",
            )

    def _stop_task(self):
        self.stop_event.set()
        if self._active_status:
            self._active_status.config(text="正在停止…", fg="#e65100")

    def _run_in_thread(self, func, args: dict, redir: WidgetRedirector):
        def worker():
            try:
                func(args, redir)
            finally:
                self.after(0, self._task_done)

        threading.Thread(target=worker, daemon=True).start()

    def _ask_confirm(self, title: str, msg: str) -> bool:
        """從工作執行緒安全地在主執行緒顯示確認對話框。"""
        result: List[bool] = [False]
        done = threading.Event()

        def ask():
            result[0] = messagebox.askyesno(title, msg)
            done.set()

        self.after(0, ask)
        done.wait()
        return result[0]

    @staticmethod
    def _safe_float(value: str, default: float) -> float:
        try:
            return float(value)
        except (ValueError, TypeError):
            return default


if __name__ == "__main__":
    App().mainloop()
