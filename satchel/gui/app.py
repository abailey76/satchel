"""Desktop window, built on Tkinter (ships with Python, so no extra dependencies)."""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog
import tkinter as tk
from tkinter import ttk

from .. import APP_NAME, __version__
from ..config import SettingsStore
from ..errors import (build_report, log, log_dir, log_exception, new_issue_url, save_report,
                      setup_logging)
from ..flavors import Flavor
from ..installs import Installation, detect_installations, installation_from_path
from ..manager import InstalledRow, Manager, count_addons
from ..net import ALLOWED_HOST_SUFFIXES
from ..paths import app_data_dir, backups_dir
from ..sources import RemoteAddon
from . import theme as T

SOURCE_LABELS = {"tukui": "Tukui", "wowi": "WoWInterface", "github": "GitHub"}


def open_path(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def fmt_date(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(ts)) if ts else ""


def fmt_count(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.0f}k"
    return str(n) if n else ""


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_NAME}: WoW addon manager")
        self.geometry("1180x740")
        self.minsize(940, 560)

        self.store = SettingsStore()
        self.mgr = Manager(self.store)
        self.installs: list[Installation] = []
        self.inst: Installation | None = None
        self.rows: list[InstalledRow] = []
        self.updates: dict[str, RemoteAddon] = {}
        self.browse_results: list[RemoteAddon] = []
        self._events: queue.Queue = queue.Queue()
        self._busy = 0

        self.fonts = T.apply(self)
        try:
            self._icon = T.window_icon(self)
            self.iconphoto(True, self._icon)
        except tk.TclError:
            pass
        self._build()
        self.after(100, self._pump)
        self.after(50, self._startup)

    # ---------------------------------------------------------------- plumbing
    def run_bg(self, label: str, fn, on_done=None) -> None:
        """Run fn(progress) in a worker thread; call on_done(result) back on the UI thread."""
        self._busy += 1
        self._set_status(label, -1)

        def progress(msg: str, frac: float) -> None:
            self._events.put(("progress", msg, frac))

        def worker():
            try:
                result = fn(progress)
                self._events.put(("done", on_done, result, None))
            except Exception as e:  # logged locally and shown to the user, never sent anywhere
                log_exception(label.rstrip("…"), e)
                self._events.put(("done", None, None, (label.rstrip("…"), e)))

        threading.Thread(target=worker, daemon=True).start()

    def _pump(self) -> None:
        try:
            while True:
                ev = self._events.get_nowait()
                if ev[0] == "progress":
                    self._set_status(ev[1], ev[2])
                elif ev[0] == "done":
                    _, cb, result, err = ev
                    self._busy = max(0, self._busy - 1)
                    if err is not None:
                        self._set_status("Error", 0)
                        what, exc = err
                        self.show_error(f"{what} didn't work.", str(exc))
                    else:
                        if self._busy == 0:
                            self._set_status("Ready", 0)
                        if cb:
                            cb(result)
                    self._refresh_netlog()
        except queue.Empty:
            pass
        self.after(100, self._pump)

    def _set_status(self, msg: str, frac: float) -> None:
        self.status_var.set(msg)
        if self._busy == 0:
            self.progress.stop()
            self.progress.pack_forget()
            return
        if not self.progress.winfo_ismapped():
            self.progress.pack(side="right", padx=24)
        if frac < 0:
            self.progress.configure(mode="indeterminate")
            self.progress.start(12)
        else:
            self.progress.stop()
            self.progress.configure(mode="determinate", value=frac * 100)

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        # Sidebar: brand, game picker, navigation, offline switch.
        side = tk.Frame(self, bg=T.INK, width=232)
        side.grid(row=0, column=0, sticky="ns")
        side.pack_propagate(False)
        head = tk.Frame(side, bg=T.INK)
        head.pack(fill="x", padx=20, pady=(20, 22))
        logo = tk.Canvas(head, width=30, height=30, bg=T.INK, highlightthickness=0)
        logo.pack(side="left")
        T.draw_logo(logo, 1, 1, 28)
        tk.Label(head, text=APP_NAME, bg=T.INK, fg="#FFFFFF", font=self.fonts.wordmark).pack(side="left", padx=(10, 0))

        tk.Label(side, text="Game", bg=T.INK, fg=T.INK_MUTED, font=self.fonts.small).pack(anchor="w", padx=20)
        self.games_frame = tk.Frame(side, bg=T.INK)
        self.games_frame.pack(fill="x", pady=(4, 0))
        self.inst_path = tk.Label(side, text="", bg=T.INK, fg=T.INK_MUTED, font=self.fonts.small,
                                  anchor="w", justify="left", wraplength=190)
        self.inst_path.pack(fill="x", padx=20, pady=(4, 0))
        links = tk.Frame(side, bg=T.INK)
        links.pack(fill="x", padx=20, pady=(6, 22))
        self._side_link(links, "Add folder", self._add_install).pack(side="left")
        self._side_link(links, "Find installs", self._detect).pack(side="left", padx=(16, 0))

        self.nav: dict[str, dict] = {}
        for key, label in [("installed", "Installed"), ("browse", "Get addons"), ("backups", "Backups"),
                           ("network", "Privacy & network"), ("settings", "Settings")]:
            self.nav[key] = self._nav_item(side, key, label)

        foot = tk.Frame(side, bg=T.INK)
        foot.pack(side="bottom", fill="x", padx=20, pady=18)
        self.offline_var = tk.BooleanVar(value=self.store.settings.offline_mode)
        ttk.Checkbutton(foot, text="Offline mode", variable=self.offline_var, style="Sidebar.TCheckbutton",
                        command=self._toggle_offline).pack(anchor="w")
        self._side_link(foot, "Report a problem", self.open_report).pack(anchor="w", pady=(10, 0))
        tk.Label(foot, text=f"Version {__version__}\nNo ads, no tracking", bg=T.INK, fg=T.INK_MUTED,
                 font=self.fonts.small, justify="left").pack(anchor="w", pady=(8, 0))

        # Main area: one page at a time, status bar underneath.
        main = ttk.Frame(self)
        main.grid(row=0, column=1, sticky="nsew")
        self.flavor_strip = tk.Frame(main, bg=T.LINE, height=4)
        self.flavor_strip.pack(fill="x")
        self.flavor_pills: list[tk.Label] = []
        self.page_host = ttk.Frame(main)
        self.page_host.pack(fill="both", expand=True)
        self.pages: dict[str, ttk.Frame] = {}
        self.current_page = ""
        self._build_installed()
        self._build_browse()
        self._build_backups()
        self._build_network()
        self._build_settings()

        tk.Frame(main, bg=T.LINE, height=1).pack(fill="x")
        bottom = tk.Frame(main, bg=T.SURFACE)
        bottom.pack(fill="x")
        self.status_var = tk.StringVar(value="Ready")
        tk.Label(bottom, textvariable=self.status_var, bg=T.SURFACE, fg=T.MUTED, font=self.fonts.small,
                 anchor="w").pack(side="left", padx=24, pady=8)
        self.progress = ttk.Progressbar(bottom, length=200)
        self.show_page("installed")

    def _side_link(self, parent, text: str, command) -> tk.Label:
        lab = tk.Label(parent, text=text, bg=T.INK, fg=T.INK_TEXT, font=self.fonts.small, cursor="hand2")
        lab.bind("<Button-1>", lambda e: command())
        lab.bind("<Enter>", lambda e: lab.configure(fg="#FFFFFF", font=self.fonts.small))
        lab.bind("<Leave>", lambda e: lab.configure(fg=T.INK_TEXT))
        return lab

    def _nav_item(self, parent, key: str, label: str) -> dict:
        row = tk.Frame(parent, bg=T.INK, cursor="hand2")
        row.pack(fill="x")
        bar = tk.Frame(row, bg=T.INK, width=4)
        bar.pack(side="left", fill="y")
        lab = tk.Label(row, text=label, bg=T.INK, fg=T.INK_TEXT, font=self.fonts.nav, anchor="w",
                       padx=16, pady=9, cursor="hand2")
        lab.pack(side="left", fill="x", expand=True)
        badge = tk.Label(row, text="", bg=T.BRASS, fg="#FFFFFF", font=self.fonts.strong, padx=7, cursor="hand2")
        item = {"row": row, "bar": bar, "label": lab, "badge": badge}

        def paint(hover: bool) -> None:
            selected = self.current_page == key
            bg = T.INK_RAISED if (selected or hover) else T.INK
            for w in (row, lab):
                w.configure(bg=bg)
            bar.configure(bg=T.VERDIGRIS if selected else bg)
            lab.configure(fg="#FFFFFF" if selected else T.INK_TEXT)
        item["paint"] = paint
        for w in (row, lab, badge, bar):
            w.bind("<Button-1>", lambda e, k=key: self.show_page(k))
            w.bind("<Enter>", lambda e: paint(True))
            w.bind("<Leave>", lambda e: paint(False))
        return item

    def _set_badge(self, key: str, count: int) -> None:
        badge = self.nav[key]["badge"]
        if count:
            badge.configure(text=str(count))
            badge.pack(side="right", padx=(0, 16))
        else:
            badge.pack_forget()

    def _page(self, key: str, title: str, subtitle: str, game_pill: bool = False) -> tuple[ttk.Frame, ttk.Frame]:
        """A page with a title, a one-line description and room for its main actions.
        Pages about the selected game show its name in that game's colour."""
        page = ttk.Frame(self.page_host, padding=(28, 24, 28, 16))
        self.pages[key] = page
        head = ttk.Frame(page)
        head.pack(fill="x", pady=(0, 16))
        text = ttk.Frame(head)
        text.pack(side="left", fill="x", expand=True)
        title_row = ttk.Frame(text)
        title_row.pack(anchor="w")
        ttk.Label(title_row, text=title, style="Title.TLabel").pack(side="left")
        if game_pill:
            pill = tk.Label(title_row, text="", bg=T.LINE, fg="#FFFFFF", font=self.fonts.strong, padx=9, pady=2)
            pill.pack(side="left", padx=(14, 0), pady=(4, 0))
            self.flavor_pills.append(pill)
        ttk.Label(text, text=subtitle, style="Muted.TLabel").pack(anchor="w", pady=(2, 0))
        actions = ttk.Frame(head)
        actions.pack(side="right", anchor="s")
        return page, actions

    def show_page(self, key: str) -> None:
        for k, page in self.pages.items():
            if k != key:
                page.pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        self.current_page = key
        for item in self.nav.values():
            item["paint"](False)
        if key == "network":
            self._refresh_netlog()

    def _tree(self, parent, columns: list[tuple[str, str, int]], select="extended") -> ttk.Treeview:
        border = tk.Frame(parent, bg=T.LINE)
        border.pack(fill="both", expand=True)
        frame = tk.Frame(border, bg=T.SURFACE)
        frame.pack(fill="both", expand=True, padx=1, pady=1)
        tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", selectmode=select)
        for cid, label, width in columns:
            tree.heading(cid, text=label, anchor="w", command=lambda c=cid: self._sort(tree, c))
            tree.column(cid, width=width, anchor="w", stretch=cid in ("name", "summary", "url", "status"))
        sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        tree.tag_configure("odd", background=T.STRIPE)
        tree.tag_configure("update", foreground=T.BRASS, font=self.fonts.strong)
        tree.tag_configure("warn", foreground=T.RUST)
        tree.tag_configure("muted", foreground=T.MUTED)
        tree.wrapper = border  # type: ignore[attr-defined]
        return tree

    @staticmethod
    def _zebra(tree: ttk.Treeview) -> None:
        for n, iid in enumerate(tree.get_children("")):
            tags = [t for t in tree.item(iid, "tags") if t != "odd"]
            if n % 2:
                tags.append("odd")
            tree.item(iid, tags=tags)

    def _sort(self, tree: ttk.Treeview, col: str) -> None:
        items = [(tree.set(i, col), i) for i in tree.get_children("")]
        reverse = getattr(tree, "_sort_rev", {}).get(col, False)

        def key(v):
            s = v[0].replace("k", "000").replace("M", "000000").replace(".", "")
            return (0, int(s)) if s.isdigit() else (1, v[0].lower())
        items.sort(key=key, reverse=reverse)
        for idx, (_, i) in enumerate(items):
            tree.move(i, "", idx)
        tree._sort_rev = {col: not reverse}  # type: ignore[attr-defined]
        self._zebra(tree)

    # --------------------------------------------------------------- installed
    def _build_installed(self) -> None:
        tab, head = self._page("installed", "Installed", "Everything in this game's AddOns folder.", game_pill=True)
        self.update_all_btn = ttk.Button(head, text="Update all", style="Accent.TButton",
                                         command=self._update_all, state="disabled")
        self.update_all_btn.pack(side="right")
        ttk.Button(head, text="Check for updates", command=self._check_updates).pack(side="right", padx=(0, 8))
        ttk.Button(head, text="Identify unmanaged", command=self._identify).pack(side="right", padx=(0, 8))

        bar = self.inst_bar = ttk.Frame(tab)
        bar.pack(fill="x", pady=(0, 10))
        self.filter_var = tk.StringVar()
        self.filter_var.trace_add("write", lambda *_: self._render_installed())
        ttk.Label(bar, text="Filter").pack(side="left")
        ttk.Entry(bar, textvariable=self.filter_var, width=28).pack(side="left", padx=(8, 16))
        self.inst_summary = ttk.Label(bar, style="Muted.TLabel")
        self.inst_summary.pack(side="left")
        ttk.Button(bar, text="Open AddOns folder", style="Link.TButton",
                   command=lambda: self.inst and open_path(self.inst.addons_dir)).pack(side="right")
        ttk.Button(bar, text="Install from URL", style="Link.TButton",
                   command=self._install_url).pack(side="right", padx=(0, 18))

        # Shown after an update check when some addons aren't managed (so weren't checked).
        self.inst_notice = tk.Frame(tab, bg=T.BRASS_TINT)
        self.inst_notice_text = tk.Label(self.inst_notice, bg=T.BRASS_TINT, fg=T.TEXT, font=self.fonts.body,
                                         anchor="w", justify="left", padx=14, pady=8)
        self.inst_notice_text.pack(side="left", fill="x", expand=True)
        self.inst_notice.bind("<Configure>", lambda e: self.inst_notice_text.configure(
            wraplength=max(200, e.width - 200)))
        notice_link = tk.Label(self.inst_notice, text="Identify unmanaged", bg=T.BRASS_TINT, fg=T.VERDIGRIS,
                               font=self.fonts.strong, cursor="hand2", padx=14)
        notice_link.pack(side="right")
        notice_link.bind("<Button-1>", lambda e: self._identify())

        self.inst_body = ttk.Frame(tab)
        self.inst_body.pack(fill="both", expand=True)
        self.inst_tree = self._tree(self.inst_body, [
            ("name", "Addon", 210), ("version", "Installed", 100), ("latest", "Available", 100),
            ("source", "Source", 105), ("author", "Author", 130), ("status", "Status", 220),
        ])
        self.inst_tree.bind("<Button-3>", self._installed_menu)
        self.inst_tree.bind("<Button-2>", self._installed_menu)  # macOS right-click
        self.inst_tree.bind("<Double-1>", lambda e: self._open_web_selected())

        # Shown instead of the table until a game folder is added.
        self.inst_empty = ttk.Frame(self.inst_body, padding=(0, 60))
        ttk.Label(self.inst_empty, text="Add your World of Warcraft folder", style="Section.TLabel").pack()
        ttk.Label(self.inst_empty, style="Muted.TLabel", justify="center", text=(
            "Satchel couldn't find the game on its own. Choose the game folder,\n"
            "for example World of Warcraft/_retail_ or _classic_era_.")).pack(pady=(6, 14))
        row = ttk.Frame(self.inst_empty)
        row.pack()
        ttk.Button(row, text="Add folder", style="Accent.TButton", command=self._add_install).pack(side="left")
        ttk.Button(row, text="Search again", command=self._detect).pack(side="left", padx=(8, 0))

        actions = self.inst_actions = ttk.Frame(tab)
        actions.pack(fill="x", pady=(12, 0))
        for text, cmd in [("Update", self._update_selected), ("Pin or unpin", self._pin_selected),
                          ("Roll back", self._rollback_selected), ("Website", self._open_web_selected),
                          ("Stop managing", self._release_selected)]:
            ttk.Button(actions, text=text, command=cmd).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Remove", command=self._remove_selected).pack(side="right")

    def _selected_rows(self) -> list[InstalledRow]:
        idx = {str(i): r for i, r in enumerate(self.rows)}
        return [idx[i] for i in self.inst_tree.selection() if i in idx]

    def _render_installed(self) -> None:
        tree = self.inst_tree
        tree.delete(*tree.get_children())
        q = self.filter_var.get().strip().lower()
        n_managed = n_updates = 0
        for i, r in enumerate(self.rows):
            if q and q not in r.name.lower() and not any(q in f.lower() for f in r.folders):
                continue
            upd = self.updates.get(r.managed.key) if r.managed else None
            status = []
            tags = []
            if r.managed:
                n_managed += 1
                if r.managed.pinned:
                    status.append("Pinned")
                    tags.append("muted")
            elif self.mgr.last_check:
                status.append("Not managed, not checked")
                tags.append("muted")
            if upd:
                n_updates += 1
                status.insert(0, "Update available")
                tags = ["update"]
            if r.missing_deps:
                status.append(f"Missing: {', '.join(r.missing_deps)}")
                tags = ["warn"]
            if r.missing_folders:
                status.append(f"Folders missing: {', '.join(r.missing_folders)}")
                tags = ["warn"]
            if len(r.folders) > 1:
                status.append(f"{len(r.folders)} folders")
            tree.insert("", "end", iid=str(i), tags=tags, values=(
                r.name, r.version, upd.version if upd else "", r.source_label, r.author, ", ".join(status)))
        self._zebra(tree)
        updates = len(self.updates)
        total = n_managed + count_addons([f for r in self.rows if not r.managed for f in r.folders])
        self.inst_summary.configure(text=(
            f"{total} addon{'s' if total != 1 else ''}, {n_managed} managed by Satchel"
            + (f", {updates} with updates" if updates else "")))
        self.update_all_btn.configure(state="normal" if self.updates else "disabled",
                                      text=f"Update all ({updates})" if updates else "Update all")
        self._set_badge("installed", updates)

    def _reload_installed(self) -> None:
        if not self.inst:
            self.rows = []
            self.inst_tree.wrapper.pack_forget()
            self.inst_bar.pack_forget()
            self.inst_actions.pack_forget()
            self.inst_empty.pack(fill="both", expand=True)
        else:
            self.inst_empty.pack_forget()
            self.inst_tree.wrapper.pack(fill="both", expand=True)
            if not self.inst_bar.winfo_manager():
                self.inst_bar.pack(fill="x", pady=(0, 10), before=self.inst_body)
                self.inst_actions.pack(fill="x", pady=(12, 0), after=self.inst_body)
            self.rows = self.mgr.installed(self.inst)
        self._render_installed()

    def _installed_menu(self, event) -> None:
        iid = self.inst_tree.identify_row(event.y)
        if not iid:
            return
        if iid not in self.inst_tree.selection():
            self.inst_tree.selection_set(iid)
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="Update", command=self._update_selected)
        m.add_command(label="Pin / Unpin", command=self._pin_selected)
        m.add_command(label="Roll back to previous version", command=self._rollback_selected)
        m.add_separator()
        m.add_command(label="Open website", command=self._open_web_selected)
        m.add_command(label="Open folder", command=self._open_folder_selected)
        m.add_separator()
        m.add_command(label="Stop managing (keep files)", command=self._release_selected)
        m.add_command(label="Remove", command=self._remove_selected)
        m.tk_popup(event.x_root, event.y_root)

    def _check_updates(self, quiet: bool = False) -> None:
        if not self.inst:
            return
        inst = self.inst

        def done(updates):
            self.updates = updates
            self._reload_installed()
            if self.mgr.update_errors and not quiet:
                self.show_error("Some sources couldn't be checked for updates.", "\n".join(
                    f"{SOURCE_LABELS.get(k, k)}: {v}" for k, v in self.mgr.update_errors.items()))
            if not quiet:
                self._set_status(self._update_summary(updates), 0)
            self._show_unmanaged_notice()
        self.run_bg("Checking for updates…", lambda p: self.mgr.check_updates(inst), done)

    def _update_summary(self, updates: dict) -> str:
        """Say exactly what was checked, so "up to date" never covers addons Satchel didn't check."""
        c = self.mgr.last_check
        checked, pinned = c.get("checked", 0), c.get("pinned", 0)
        plural = lambda n, word: f"{n} {word}{'s' if n != 1 else ''}"
        if updates:
            text = f"{plural(len(updates), 'update')} available"
        elif checked:
            text = f"All {plural(checked, 'managed addon')} are up to date" if checked > 1 \
                else "Your 1 managed addon is up to date"
        else:
            text = "No addons are managed by Satchel yet, so none were checked"
        if pinned:
            text += f". {plural(pinned, 'pinned addon')} skipped"
        return text

    def _show_unmanaged_notice(self) -> None:
        n = self.mgr.last_check.get("unmanaged", 0)
        if n and self.inst:
            self.inst_notice_text.configure(text=(
                f"{n} addon{'s' if n != 1 else ''} {'aren' if n != 1 else 'isn'}'t managed by Satchel, "
                f"so {'they weren' if n != 1 else 'it wasn'}'t checked for updates."))
            if not self.inst_notice.winfo_manager():
                self.inst_notice.pack(fill="x", pady=(0, 10), before=self.inst_body)
        else:
            self.inst_notice.pack_forget()

    def _apply_updates(self, updates: dict[str, RemoteAddon]) -> None:
        if not self.inst or not updates:
            return
        inst = self.inst

        def done(failures):
            for k in updates:
                self.updates.pop(k, None)
            self._reload_installed()
            if failures:
                self.show_error("Some updates failed. The other addons were updated.",
                                "\n".join(f"{n}: {e}" for n, e in failures))
            else:
                self._set_status(f"Updated {len(updates)} addon{'s' if len(updates) != 1 else ''}", 1)
        self.run_bg("Updating…", lambda p: self.mgr.update_all(inst, updates, p), done)

    def _update_all(self) -> None:
        self._apply_updates(dict(self.updates))

    def _update_selected(self) -> None:
        sel = {r.managed.key: self.updates[r.managed.key] for r in self._selected_rows()
               if r.managed and r.managed.key in self.updates}
        if not sel:
            messagebox.showinfo(APP_NAME, "No updates for the selected addons. Try “Check for updates” first.",
                                parent=self)
            return
        self._apply_updates(sel)

    def _remove_selected(self) -> None:
        rows = self._selected_rows()
        if not rows or not self.inst:
            return
        names = "\n".join(f"• {r.name}" for r in rows[:15])
        backup = " A backup copy is kept." if self.store.settings.keep_addon_backups else ""
        if not messagebox.askyesno(APP_NAME, f"Remove these addons?{backup}\n\n{names}", parent=self):
            return
        inst = self.inst

        def work(p):
            for r in rows:
                p(f"Removing {r.name}…", -1)
                self.mgr.remove(inst, r)
        self.run_bg("Removing…", work, lambda _: self._reload_installed())

    def _pin_selected(self) -> None:
        if not self.inst:
            return
        for r in self._selected_rows():
            if r.managed:
                self.mgr.set_pinned(self.inst, r.managed.key, not r.managed.pinned)
                if not r.managed.pinned:
                    self.updates.pop(r.managed.key, None)
        self._reload_installed()

    def _rollback_selected(self) -> None:
        rows = [r for r in self._selected_rows() if r.managed]
        if not rows or not self.inst:
            return
        r = rows[0]
        if not self.mgr.addon_backups(self.inst, r.managed.key):
            messagebox.showinfo(APP_NAME, f"There is no earlier copy of {r.name} to go back to.", parent=self)
            return
        if not messagebox.askyesno(APP_NAME, f"Restore the previous version of {r.name}?\n\n"
                                   "It will be pinned so it isn't updated again until you unpin it.",
                                   parent=self):
            return
        inst = self.inst
        self.run_bg(f"Rolling back {r.name}…", lambda p: self.mgr.rollback(inst, r.managed.key),
                    lambda v: (self.updates.pop(r.managed.key, None), self._reload_installed(),
                               self._set_status(f"{r.name} restored ({v})", 1)))

    def _release_selected(self) -> None:
        if not self.inst:
            return
        for r in self._selected_rows():
            if r.managed:
                self.mgr.release(self.inst, r.managed.key)
                self.updates.pop(r.managed.key, None)
        self._reload_installed()

    def _open_web_selected(self) -> None:
        for r in self._selected_rows()[:1]:
            if r.managed and r.managed.web_url:
                webbrowser.open(r.managed.web_url)

    def _open_folder_selected(self) -> None:
        if self.inst:
            for r in self._selected_rows()[:1]:
                if r.folders:
                    open_path(self.inst.addons_dir / r.folders[0])

    def _identify(self) -> None:
        if not self.inst:
            return
        inst = self.inst

        def work(p):
            self.mgr.catalog.refresh()
            return self.mgr.identify(inst)

        def done(matches):
            skipped = list(self.mgr.identify_skipped)
            unfound = list(self.mgr.identify_unfound)
            if not matches and not skipped and not unfound:
                messagebox.showinfo(APP_NAME, "None of the unmanaged addons were found on Tukui, WoWInterface "
                                    "or GitHub.\n\nKeep updating them with the app you installed them with. "
                                    "You can still remove them here.", parent=self)
                return
            IdentifyDialog(self, matches, skipped, unfound, lambda chosen: self._adopt(inst, chosen))
        self.run_bg("Matching installed addons…", work, done)

    def _adopt(self, inst: Installation, chosen) -> None:
        for folders, addon in chosen:
            self.mgr.adopt(inst, folders, addon)
        self.inst_notice.pack_forget()
        self._reload_installed()
        self._check_updates()

    def _install_url(self) -> None:
        url = simpledialog.askstring(APP_NAME, "Paste a Tukui, WoWInterface or GitHub addon URL\n(for GitHub, owner/repo also works):", parent=self)
        if not url:
            return
        for src in self.mgr.sources.values():
            rid = src.id_from_url(url.strip())
            if rid:
                addon = self.mgr.catalog.get(f"{src.id}:{rid}") or RemoteAddon(source=src.id, id=rid, name=rid)
                self._install(addon)
                return
        messagebox.showerror(APP_NAME, "That doesn't look like a Tukui, WoWInterface or GitHub addon URL "
                             "(or that source is turned off in Settings).", parent=self)

    # ------------------------------------------------------------------ browse
    def _build_browse(self) -> None:
        tab, head = self._page("browse", "Get addons",
                               "Search Tukui, WoWInterface and GitHub. Search runs on your computer, "
                               "so what you type is never sent anywhere.", game_pill=True)
        ttk.Button(head, text="Refresh lists", command=lambda: self._refresh_catalog(force=True)).pack(side="right")
        bar = ttk.Frame(tab)
        bar.pack(fill="x", pady=(0, 6))
        self.search_var = tk.StringVar()
        e = ttk.Entry(bar, textvariable=self.search_var, width=40)
        e.pack(side="left", padx=(0, 16))
        e.bind("<Return>", lambda _: self._search())
        self.search_var.trace_add("write", lambda *_: self._debounced_search())
        self.src_vars = {}
        for sid, label in SOURCE_LABELS.items():
            v = tk.BooleanVar(value=True)
            self.src_vars[sid] = v
            ttk.Checkbutton(bar, text=label, variable=v, command=self._search).pack(side="left", padx=(0, 14))
        self.outdated_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Show outdated", variable=self.outdated_var,
                        command=self._search).pack(side="left", padx=(10, 0))

        info = ttk.Frame(tab)
        info.pack(fill="x", pady=(0, 10))
        self.result_count = ttk.Label(info, style="Muted.TLabel")
        self.result_count.pack(side="left")
        self.catalog_age = ttk.Label(info, style="Muted.TLabel")
        self.catalog_age.pack(side="right")

        body = ttk.Frame(tab)
        body.pack(fill="both", expand=True)
        # Detail panel on the right, results on the left.
        panel_border = tk.Frame(body, bg=T.LINE)
        panel_border.pack(side="right", fill="y", padx=(16, 0))
        panel = tk.Frame(panel_border, bg=T.SURFACE, width=300)
        panel.pack(fill="both", expand=True, padx=1, pady=1)
        panel.pack_propagate(False)
        self.details = tk.Text(panel, wrap="word", relief="flat", borderwidth=0, highlightthickness=0,
                               background=T.SURFACE, foreground=T.TEXT, font=self.fonts.body,
                               padx=18, pady=16, cursor="arrow", spacing3=4)
        self.details.tag_configure("name", font=self.fonts.section, spacing3=2)
        self.details.tag_configure("meta", foreground=T.MUTED, font=self.fonts.small, spacing3=12)
        self.details.tag_configure("label", foreground=T.MUTED, font=self.fonts.small, spacing1=8)
        self.details.tag_configure("note", foreground=T.BRASS, font=self.fonts.small, spacing1=10)
        for fv, colour in T.FLAVOR_COLORS.items():
            self.details.tag_configure(f"flavor_{fv}", foreground=colour, font=self.fonts.strong)
        btns = tk.Frame(panel, bg=T.SURFACE)
        btns.pack(side="bottom", fill="x", padx=18, pady=16)
        self.install_btn = ttk.Button(btns, text="Install", style="Accent.TButton",
                                      command=self._install_selected_browse, state="disabled")
        self.install_btn.pack(side="left")
        self.web_btn = ttk.Button(btns, text="Website", command=self._browse_web, state="disabled")
        self.web_btn.pack(side="left", padx=(8, 0))
        self.details.pack(fill="both", expand=True)

        results = ttk.Frame(body)
        results.pack(side="left", fill="both", expand=True)
        self.browse_tree = self._tree(results, [
            ("name", "Addon", 200), ("author", "Author", 130), ("source", "Source", 110),
            ("updated", "Updated", 100),
        ])
        self.browse_tree.bind("<<TreeviewSelect>>", lambda e: self._show_details())
        self.browse_tree.bind("<Double-1>", lambda e: self._install_selected_browse())
        self._show_details()
        self._search_after = None

    def _debounced_search(self) -> None:
        if self._search_after:
            self.after_cancel(self._search_after)
        self._search_after = self.after(250, self._search)

    def _search(self) -> None:
        sources = {s for s, v in self.src_vars.items() if v.get()}
        flavor = self.inst.flavor if self.inst else None
        self.browse_results = self.mgr.catalog.search(self.search_var.get(), flavor, sources,
                                                       include_outdated=self.outdated_var.get())
        installed = {r.managed.key for r in self.rows if r.managed}
        tree = self.browse_tree
        tree.delete(*tree.get_children())
        for i, a in enumerate(self.browse_results):
            tree.insert("", "end", iid=str(i), tags=["muted"] if a.key in installed else [], values=(
                a.name + ("  (installed)" if a.key in installed else ""), a.author,
                SOURCE_LABELS.get(a.source, a.source), fmt_date(a.updated)))
        ages = []
        short = {"tukui": "Tukui", "wowi": "WoWI", "github": "GitHub"}
        for sid in self.mgr.sources:
            t = self.mgr.catalog.fetched_at.get(sid)
            if sid in self.mgr.catalog.errors:
                ages.append(f"{short[sid]}: refresh failed")
            elif t:
                ages.append(f"{short[sid]} {int((time.time() - t) / 3600)}h")
            else:
                ages.append(f"{short[sid]}: not downloaded")
        self._zebra(tree)
        n = len(self.browse_results)
        self.result_count.configure(text=f"{n} addon{'s' if n != 1 else ''}" + (
            f" for {self.inst.flavor.label}" if self.inst else ""))
        self.catalog_age.configure(text="Lists updated: " + ", ".join(ages))

    def _selected_browse(self) -> RemoteAddon | None:
        sel = self.browse_tree.selection()
        return self.browse_results[int(sel[0])] if sel else None

    def _show_details(self) -> None:
        a = self._selected_browse()
        d = self.details
        d.configure(state="normal")
        d.delete("1.0", "end")
        if not a:
            d.insert("end", "Select an addon to see what it is and which games it supports.", "meta")
        else:
            if a.flavors:
                compat = None
            elif a.game_versions:
                compat = f"Outdated. Last listed for {', '.join(a.game_versions[:4])}."
            else:
                compat = "Not stated by the source."
            d.insert("end", a.name + "\n", "name")
            by = f"by {a.author}, " if a.author else ""
            d.insert("end", f"{by}on {SOURCE_LABELS.get(a.source, a.source)}\n", "meta")
            d.insert("end", (a.summary or "No description in the addon list.") + "\n")
            d.insert("end", "Supports\n", "label")
            if compat is None:
                order = [f for f in Flavor if f.value in a.flavors]
                for n, f in enumerate(order):
                    d.insert("end", f.label, f"flavor_{f.value}")
                    if n < len(order) - 1:
                        d.insert("end", ", ")
                d.insert("end", "\n")
            else:
                d.insert("end", compat + "\n")
            if a.downloads:
                d.insert("end", "Downloads\n", "label")
                d.insert("end", f"{a.downloads:,}\n")
            if a.version:
                d.insert("end", "Latest version\n", "label")
                d.insert("end", a.version + (f", {fmt_date(a.updated)}" if a.updated else "") + "\n")
            d.insert("end", "Folders\n", "label")
            d.insert("end", (", ".join(a.folders) or "Known after download.") + "\n")
            if a.source == "github":
                d.insert("end", "Satchel looks up the latest release and the right file for your game "
                                "on GitHub when you install.\n", "note")
            if a.source == "wowi" and self.inst and self.inst.flavor != Flavor.RETAIL:
                d.insert("end", "WoWInterface usually only provides the Retail file of an addon.\n", "note")
        d.configure(state="disabled")
        state = "normal" if a else "disabled"
        self.install_btn.configure(state=state)
        self.web_btn.configure(state="normal" if a and a.web_url else "disabled")

    def _browse_web(self) -> None:
        a = self._selected_browse()
        if a and a.web_url:
            webbrowser.open(a.web_url)

    def _install_selected_browse(self) -> None:
        a = self._selected_browse()
        if a:
            self._install(a)

    def _install(self, addon: RemoteAddon) -> None:
        if not self.inst:
            messagebox.showinfo(APP_NAME, "Choose a WoW installation first.", parent=self)
            return
        inst = self.inst
        if (addon.source == "wowi" and inst.flavor != Flavor.RETAIL
                and self.store.settings.warn_wowi_classic):
            if not messagebox.askyesno(APP_NAME, "WoWInterface usually only provides the Retail version of an "
                                       f"addon through its API, and this is a {inst.flavor.label} install.\n\n"
                                       "Install anyway?", parent=self):
                return
        if addon.source == "github" and self.store.settings.warn_github_unreviewed:
            if not messagebox.askyesno(APP_NAME, (
                    "GitHub releases come straight from their authors. No addon site reviews them, and "
                    "anyone can publish one.\n\nSatchel checks that the file matches the checksum GitHub "
                    "publishes and that the archive is safe to unpack, but it can't vouch for what the addon "
                    "does. Install addons only from authors you trust.\n\n"
                    "Continue? (This reminder won't appear again.)"), parent=self):
                return
            self.store.settings.warn_github_unreviewed = False
            self._setting_vars["warn_github_unreviewed"].set(False)
            self.store.save()
        if addon.supports(inst.flavor) is False:
            if not messagebox.askyesno(APP_NAME, f"{addon.name} isn't listed as compatible with the current "
                                       f"{inst.flavor.label} version. It may be outdated.\n\nInstall anyway?",
                                       parent=self):
                return
        self.run_bg(f"Installing {addon.name}…", lambda p: self.mgr.install(inst, addon, p),
                    lambda rec: (self.updates.pop(rec.key, None), self._reload_installed(), self._search(),
                                 self._set_status(f"Installed {rec.name} {rec.version}", 1)))

    def _refresh_catalog(self, force: bool = False) -> None:
        def done(_):
            self._search()
            errors = self.mgr.catalog.errors
            if errors:
                names = ", ".join(SOURCE_LABELS.get(k, k) for k in errors)
                self._set_status(f"Couldn't refresh {names}", 0)
                if force:   # the user clicked Refresh, so show the whole message
                    self.show_error("Some addon lists couldn't be refreshed. Satchel keeps using the last "
                                    "copy it downloaded.", "\n".join(
                                        f"{SOURCE_LABELS.get(k, k)}: {v}" for k, v in errors.items()))
        self.run_bg("Downloading addon lists…", lambda p: self.mgr.catalog.refresh(force), done)

    # ----------------------------------------------------------------- backups
    def _build_backups(self) -> None:
        tab, head = self._page("backups", "Backups",
                               "Copies of your WTF folder, which holds addon settings, keybinds and macros.",
                               game_pill=True)
        ttk.Button(head, text="Back up now", style="Accent.TButton", command=self._backup_now).pack(side="right")
        bar = ttk.Frame(tab)
        bar.pack(fill="x", pady=(0, 10))
        ttk.Label(bar, style="Muted.TLabel", text=(
            "Restoring never deletes your current WTF folder. It's renamed, so you can go back.")).pack(side="left")
        ttk.Button(bar, text="Open backups folder", style="Link.TButton",
                   command=lambda: open_path(backups_dir())).pack(side="right")
        self.backup_tree = self._tree(tab, [("name", "Backup", 420), ("size", "Size", 100), ("when", "Created", 180)],
                                      select="browse")
        actions = ttk.Frame(tab)
        actions.pack(fill="x", pady=(12, 0))
        ttk.Button(actions, text="Restore selected", command=self._restore_wtf).pack(side="left")
        self._backup_files: list[Path] = []

    def _render_backups(self) -> None:
        tree = self.backup_tree
        tree.delete(*tree.get_children())
        self._backup_files = self.mgr.wtf_backups(self.inst) if self.inst else []
        for i, p in enumerate(self._backup_files):
            st = p.stat()
            tree.insert("", "end", iid=str(i), values=(
                p.name, f"{st.st_size / 1_048_576:.1f} MB", time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))))
        self._zebra(tree)

    def _backup_now(self) -> None:
        if self.inst:
            inst = self.inst
            self.run_bg("Backing up WTF…", lambda p: self.mgr.backup_wtf(inst), lambda _: self._render_backups())

    def _restore_wtf(self) -> None:
        sel = self.backup_tree.selection()
        if not sel or not self.inst:
            return
        backup = self._backup_files[int(sel[0])]
        if not messagebox.askyesno(APP_NAME, f"Restore {backup.name}?\n\nClose World of Warcraft first. "
                                   "Your current WTF folder will be renamed, not deleted.", parent=self):
            return
        inst = self.inst
        self.run_bg("Restoring WTF…", lambda p: self.mgr.restore_wtf(inst, backup),
                    lambda moved: messagebox.showinfo(APP_NAME, f"Restored. Previous WTF folder kept at:\n{moved}",
                                                      parent=self))

    # ----------------------------------------------------------------- network
    def _build_network(self) -> None:
        tab, head = self._page("network", "Privacy & network",
                               "What Satchel sends, where it goes, and a log of every request this session.")
        hosts = ", ".join(ALLOWED_HOST_SUFFIXES)
        facts = ttk.Frame(tab)
        facts.pack(fill="x", pady=(0, 14))
        for heading, text in [
            ("Never collected", "No ads, analytics, crash reports or accounts, and no background service."),
            ("Only these hosts", f"{hosts}, and their subdomains. GitHub is contacted only while "
                                 "its source is on."),
            ("Only when you ask", "Nothing is sent until you check for updates, refresh the lists or install "
                                  "something, unless you turn on checking at startup. Requests carry no "
                                  "cookies or identifiers."),
        ]:
            col = ttk.Frame(facts)
            col.pack(side="left", fill="both", expand=True, padx=(0, 24))
            ttk.Label(col, text=heading, style="Strong.TLabel").pack(anchor="w")
            ttk.Label(col, text=text, style="Muted.TLabel", wraplength=270, justify="left").pack(anchor="w", pady=(2, 0))
        self.net_tree = self._tree(tab, [("when", "Time", 90), ("status", "Result", 160),
                                         ("bytes", "Bytes", 100), ("url", "URL", 600)], select="browse")

    def _refresh_netlog(self) -> None:
        tree = self.net_tree
        tree.delete(*tree.get_children())
        for e in reversed(self.mgr.http.log):
            tree.insert("", "end", values=(time.strftime("%H:%M:%S", time.localtime(e.when)),
                                           e.status, f"{e.bytes:,}", e.url))
        self._zebra(tree)

    def _toggle_offline(self) -> None:
        self.store.settings.offline_mode = self.offline_var.get()
        self.store.save()
        self.offline_settings_var.set(self.offline_var.get())

    # ---------------------------------------------------------------- settings
    def _build_settings(self) -> None:
        tab, head = self._page("settings", "Settings", "Changes are saved as you make them.")
        cols = ttk.Frame(tab)
        cols.pack(fill="both", expand=True)
        left = ttk.Frame(cols)
        left.pack(side="left", fill="both", expand=True, padx=(0, 32))
        right = ttk.Frame(cols)
        right.pack(side="left", fill="both", expand=True)
        tab = left
        s = self.store.settings
        self._setting_vars: dict[str, tk.Variable] = {}

        def check(key, label):
            v = tk.BooleanVar(value=getattr(s, key))
            self._setting_vars[key] = v
            ttk.Checkbutton(tab, text=label, variable=v, command=self._save_settings).pack(anchor="w", pady=2)
            return v

        ttk.Label(tab, text="Sources", style="Section.TLabel").pack(anchor="w", pady=(0, 4))
        self.source_enable_vars = {}
        for sid, label in SOURCE_LABELS.items():
            v = tk.BooleanVar(value=sid in s.enabled_sources)
            self.source_enable_vars[sid] = v
            ttk.Checkbutton(tab, text=f"Use {label}", variable=v, command=self._save_settings).pack(anchor="w", pady=2)
        ttk.Label(tab, text="Satchel never contacts a source that's off. Restart Satchel to apply.",
                  style="Muted.TLabel").pack(anchor="w", pady=(2, 0))

        ttk.Label(tab, text="Network", style="Section.TLabel").pack(anchor="w", pady=(12, 4))
        check("check_updates_on_launch", "Check for addon updates when Satchel starts")
        self.offline_settings_var = check("offline_mode", "Offline mode (block all network access)")
        row = ttk.Frame(tab)
        row.pack(anchor="w", pady=(2, 10))
        ttk.Label(row, text="Reuse the downloaded addon list for").pack(side="left")
        ttl = tk.IntVar(value=s.catalog_ttl_hours)
        self._setting_vars["catalog_ttl_hours"] = ttl
        ttk.Spinbox(row, from_=1, to=720, width=5, textvariable=ttl, command=self._save_settings).pack(side="left", padx=4)
        ttk.Label(row, text="hours").pack(side="left")

        tab = right
        ttk.Label(tab, text="Safety", style="Section.TLabel").pack(anchor="w", pady=(0, 4))
        check("backup_wtf_before_update", "Back up WTF (settings) before updating")
        check("keep_addon_backups", "Keep old copies so updates can be rolled back")
        check("warn_wowi_classic", "Warn about WoWInterface addons in Classic")
        check("warn_github_unreviewed", "Remind me that GitHub releases aren't reviewed")
        row = ttk.Frame(tab)
        row.pack(anchor="w", pady=(2, 10))
        ttk.Label(row, text="Backups to keep for each addon and for WTF").pack(side="left")
        ret = tk.IntVar(value=s.backup_retention)
        self._setting_vars["backup_retention"] = ret
        ttk.Spinbox(row, from_=1, to=50, width=5, textvariable=ret, command=self._save_settings).pack(side="left", padx=4)

        ttk.Label(tab, text="Storage", style="Section.TLabel").pack(anchor="w", pady=(12, 4))
        ttk.Label(tab, text=f"Satchel keeps its files in {app_data_dir()}", style="Muted.TLabel",
                  wraplength=380, justify="left").pack(anchor="w")
        ttk.Button(tab, text="Open data folder", style="Link.TButton",
                   command=lambda: open_path(app_data_dir())).pack(anchor="w", pady=4)

    def _save_settings(self) -> None:
        s = self.store.settings
        for key, v in self._setting_vars.items():
            try:
                setattr(s, key, v.get())
            except tk.TclError:
                pass  # half-typed number in a spinbox
        s.enabled_sources = [sid for sid, v in self.source_enable_vars.items() if v.get()]
        self.offline_var.set(s.offline_mode)
        self.store.save()

    # ----------------------------------------------------------- installations
    def _startup(self) -> None:
        s = self.store.settings
        if not s.installations:
            found = detect_installations()
            s.installations = [str(i.path) for i in found]
            self.store.save()
        self._load_installs()
        self._search()
        if s.check_updates_on_launch and not s.offline_mode and self.inst:
            self.run_bg("Starting up…", lambda p: self.mgr.catalog.refresh(), lambda _: (self._search(),
                                                                                         self._check_updates(quiet=True)))

    def _load_installs(self) -> None:
        s = self.store.settings
        self.installs = [i for i in (installation_from_path(Path(p)) for p in s.installations) if i]
        if not self.installs:
            self.inst = None
            self.inst_path.configure(text="No game folder yet")
            self._render_games()
            self._apply_flavor()
            self._reload_installed()
            return
        idx = next((n for n, i in enumerate(self.installs) if str(i.path) == s.selected_installation), 0)
        self._select_install(idx)

    def _select_install(self, idx: int) -> None:
        if idx < 0 or idx >= len(self.installs):
            return
        self.inst = self.installs[idx]
        self.inst_path.configure(text=str(self.inst.path))
        self.mgr.last_check = {}          # results belong to the previous game
        self.inst_notice.pack_forget()
        self._render_games()
        self._apply_flavor()
        self.store.settings.selected_installation = str(self.inst.path)
        self.store.save()
        self.updates = {}
        self._reload_installed()
        self._render_backups()
        self._search()

    # ------------------------------------------------------------ error reporting
    def report_callback_exception(self, exc, val, tb) -> None:
        """Called by Tk when code behind a button or menu raises. Log it and tell the user."""
        log_exception("Unexpected error in the window", val.with_traceback(tb))
        self.show_error("Something unexpected went wrong.", f"{exc.__name__}: {val}")

    def report_context(self) -> dict[str, str]:
        s = self.store.settings
        ctx = {
            "Game": f"{self.inst.flavor.label} ({self.inst.product})" if self.inst else "none selected",
            "Sources": ", ".join(self.mgr.sources) or "none",
            "Offline mode": "on" if s.offline_mode else "off",
            "Managed addons": str(sum(1 for r in self.rows if r.managed)),
        }
        for sid in self.mgr.sources:
            t = self.mgr.catalog.fetched_at.get(sid)
            ctx[f"{SOURCE_LABELS.get(sid, sid)} list"] = (
                f"refresh failed: {self.mgr.catalog.errors[sid]}" if sid in self.mgr.catalog.errors
                else f"{int((time.time() - t) / 3600)}h old" if t else "not downloaded")
        return ctx

    def make_report(self, error: str = "") -> str:
        return build_report(self.report_context(), error, list(self.mgr.http.log))

    def show_error(self, headline: str, details: str) -> None:
        log.warning("%s %s", headline, details)
        ErrorDialog(self, headline, details)

    def open_report(self) -> None:
        ReportDialog(self, self.make_report())

    def copy_to_clipboard(self, text: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update()

    def _game_label(self, inst: Installation) -> str:
        same = [i for i in self.installs if i.flavor == inst.flavor]
        if len(same) == 1:
            return inst.flavor.label
        extra = inst.product.strip("_").replace("_", " ")
        return f"{inst.flavor.label} ({extra})" if extra else f"{inst.flavor.label} ({inst.path.parent.name})"

    def _render_games(self) -> None:
        """Sidebar list of game folders, each marked with its game version's colour."""
        for child in self.games_frame.winfo_children():
            child.destroy()
        for idx, inst in enumerate(self.installs):
            colour = T.flavor_color(inst.flavor.value)
            selected = inst is self.inst
            bg = T.INK_RAISED if selected else T.INK
            row = tk.Frame(self.games_frame, bg=bg, cursor="hand2")
            row.pack(fill="x")
            bar = tk.Frame(row, bg=colour if selected else bg, width=4)
            bar.pack(side="left", fill="y")
            dot = tk.Canvas(row, width=12, height=12, bg=bg, highlightthickness=0, cursor="hand2")
            dot.create_oval(1, 1, 11, 11, fill=colour, outline="")
            dot.pack(side="left", padx=(16, 0))
            lab = tk.Label(row, text=self._game_label(inst), bg=bg, fg="#FFFFFF" if selected else T.INK_TEXT,
                           font=self.fonts.body, anchor="w", padx=10, pady=6, cursor="hand2")
            lab.pack(side="left", fill="x", expand=True)
            widgets = (row, bar, dot, lab)

            def hover(on: bool, ws=widgets, sel=selected, b=bg) -> None:
                if sel:
                    return
                c = T.INK_RAISED if on else b
                for w in ws[0], ws[2], ws[3]:
                    w.configure(bg=c)
                ws[1].configure(bg=c)
            for w in widgets:
                w.bind("<Button-1>", lambda e, i=idx: self._select_install(i))
                w.bind("<Enter>", lambda e, h=hover: h(True))
                w.bind("<Leave>", lambda e, h=hover: h(False))

    def _apply_flavor(self) -> None:
        """Tint the window with the selected game's colour."""
        if self.inst:
            colour = T.flavor_color(self.inst.flavor.value)
            self.flavor_strip.configure(bg=colour)
            for pill in self.flavor_pills:
                pill.configure(text=self.inst.flavor.label, bg=colour)
                if not pill.winfo_manager():
                    pill.pack(side="left", padx=(14, 0), pady=(4, 0))
        else:
            self.flavor_strip.configure(bg=T.LINE)
            for pill in self.flavor_pills:
                pill.pack_forget()

    def _add_install(self) -> None:
        d = filedialog.askdirectory(title="Choose a WoW game folder (e.g. _retail_ or _classic_era_)", parent=self)
        if not d:
            return
        inst = installation_from_path(Path(d))
        if not inst:
            found = detect_installations([Path(d)])
            if not found:
                messagebox.showerror(APP_NAME, "That folder doesn't look like a World of Warcraft game folder.",
                                     parent=self)
                return
        new = [inst] if inst else found
        s = self.store.settings
        for i in new:
            if str(i.path) not in s.installations:
                s.installations.append(str(i.path))
        s.selected_installation = str(new[0].path)
        self.store.save()
        self._load_installs()

    def _detect(self) -> None:
        found = detect_installations()
        s = self.store.settings
        added = [str(i.path) for i in found if str(i.path) not in s.installations]
        s.installations += added
        self.store.save()
        self._load_installs()
        messagebox.showinfo(APP_NAME, f"Found {len(found)} installation(s); {len(added)} new.", parent=self)


def _folder_text(folders: list[str]) -> str:
    if len(folders) <= 2:
        return ", ".join(folders)
    return f"{folders[0]} and {len(folders) - 1} more folders"


class IdentifyDialog(tk.Toplevel):
    """Lets the user confirm which suggested matches to start managing, and explains any
    addons that were found but deliberately left out."""

    def __init__(self, app: App, matches, skipped, unfound, on_ok) -> None:
        super().__init__(app)
        self.title(f"{APP_NAME}: identify unmanaged addons")
        self.configure(background=T.PAGE)
        self.transient(app)
        self.geometry(f"780x{min(680, max(520, app.winfo_height() - 40))}")
        self.minsize(640, 420)
        body = ttk.Frame(self, padding=(24, 20, 24, 8))
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Identify unmanaged addons", style="Title.TLabel").pack(anchor="w")
        ttk.Label(body, style="Muted.TLabel", wraplength=700, justify="left", text=(
            "Tick the addons Satchel should manage. Nothing is downloaded or changed now. The next "
            "update check offers a newer version if the source has one.")).pack(anchor="w", pady=(2, 12))

        border = tk.Frame(body, bg=T.LINE)
        border.pack(fill="both", expand=True)
        canvas = tk.Canvas(border, highlightthickness=0, background=T.SURFACE)
        sb = ttk.Scrollbar(border, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=T.SURFACE)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", padx=(0, 1), pady=1)
        canvas.pack(side="left", fill="both", expand=True, padx=(1, 0), pady=1)
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure("all", width=e.width))
        enable_wheel_scrolling(self, canvas)

        self.vars = []
        if matches:
            tk.Label(inner, text="Can be managed", bg=T.SURFACE, fg=T.TEXT, font=app.fonts.section,
                     anchor="w").pack(fill="x", padx=14, pady=(12, 0))
            tk.Label(inner, text="Found with an up-to-date copy. Untick any you'd rather keep "
                                 "managing elsewhere.", bg=T.SURFACE, fg=T.MUTED, font=app.fonts.small,
                     anchor="w").pack(fill="x", padx=14, pady=(0, 4))
        for folders, addon in matches:
            v = tk.BooleanVar(value=True)
            self.vars.append((v, folders, addon))
            row = tk.Frame(inner, bg=T.SURFACE)
            row.pack(fill="x", padx=14, pady=3)
            tk.Checkbutton(row, variable=v, bg=T.SURFACE, activebackground=T.SURFACE,
                           highlightthickness=0, bd=0).pack(side="left", anchor="n")
            text = tk.Frame(row, bg=T.SURFACE)
            text.pack(side="left", fill="x", expand=True, padx=(6, 0))
            src = SOURCE_LABELS.get(addon.source, addon.source)
            version = f", latest {addon.version}" if addon.version else ""
            tk.Label(text, text=addon.name, bg=T.SURFACE, fg=T.TEXT, font=app.fonts.strong,
                     anchor="w").pack(fill="x")
            tk.Label(text, text=f"From {src}{version}. Installed as {_folder_text(folders)}.",
                     bg=T.SURFACE, fg=T.MUTED, font=app.fonts.small, anchor="w").pack(fill="x")

        def section(title: str, note: str) -> None:
            tk.Label(inner, text=title, bg=T.SURFACE, fg=T.TEXT, font=app.fonts.section,
                     anchor="w").pack(fill="x", padx=14, pady=(18, 0))
            tk.Label(inner, text=note, bg=T.SURFACE, fg=T.MUTED, font=app.fonts.small, anchor="w",
                     justify="left", wraplength=640).pack(fill="x", padx=14, pady=(0, 4))

        if skipped:
            section("Only outdated copies found",
                    "These can't be managed: Tukui, WoWInterface and GitHub only have old copies, so "
                    "Satchel could never update them. Keep updating them with the app you installed "
                    "them with, such as CurseForge.")
            for name, folders, reason in skipped:
                row = tk.Frame(inner, bg=T.SURFACE)
                row.pack(fill="x", padx=14, pady=3)
                tk.Label(row, text=name, bg=T.SURFACE, fg=T.TEXT, font=app.fonts.strong,
                         anchor="w").pack(fill="x")
                tk.Label(row, text=f"{reason}.", bg=T.SURFACE, fg=T.MUTED, font=app.fonts.small,
                         anchor="w", justify="left", wraplength=640).pack(fill="x")
        if unfound:
            section("Not on Tukui, WoWInterface or GitHub",
                    "Satchel can't manage these either. If one is on GitHub under a different name, "
                    "use Install from URL with its GitHub address.")
            tk.Label(inner, text=", ".join(unfound), bg=T.SURFACE, fg=T.TEXT, font=app.fonts.body,
                     anchor="w", justify="left", wraplength=640).pack(fill="x", padx=14, pady=(2, 12))

        btns = ttk.Frame(self, padding=(24, 8, 24, 20))
        btns.pack(fill="x")
        if matches:
            ttk.Button(btns, text="Manage selected", style="Accent.TButton",
                       command=lambda: self._ok(on_ok)).pack(side="right")
            ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="right", padx=(0, 8))
        else:
            ttk.Button(btns, text="Close", style="Accent.TButton", command=self.destroy).pack(side="right")
        self.bind("<Escape>", lambda e: self.destroy())
        center_over(self, app)

    def _ok(self, on_ok) -> None:
        chosen = [(f, a) for v, f, a in self.vars if v.get()]
        self.destroy()
        on_ok(chosen)


def enable_wheel_scrolling(win: tk.Toplevel, canvas: tk.Canvas) -> None:
    """Scroll a canvas with the trackpad or mouse wheel while the pointer is over the dialog.
    macOS sends small deltas, Windows multiples of 120, Linux Button-4/5 events."""
    def on_wheel(event) -> None:
        if event.num == 4 or event.delta > 0:
            step = -1 if sys.platform != "win32" else -max(1, abs(event.delta) // 120)
        else:
            step = 1 if sys.platform != "win32" else max(1, abs(event.delta) // 120)
        if sys.platform == "darwin" and event.delta:
            step = -event.delta
        canvas.yview_scroll(step, "units")

    def bind(_e=None) -> None:
        win.bind_all("<MouseWheel>", on_wheel)
        win.bind_all("<Button-4>", on_wheel)
        win.bind_all("<Button-5>", on_wheel)

    def unbind(_e=None) -> None:
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            win.unbind_all(seq)

    win.bind("<Enter>", bind)
    win.bind("<Leave>", unbind)
    win.bind("<Destroy>", unbind, add="+")
    bind()


def center_over(win: tk.Toplevel, parent: tk.Misc) -> None:
    """Place a dialog in the middle of the main window."""
    win.update_idletasks()
    w, h = win.winfo_reqwidth(), win.winfo_reqheight()
    if win.winfo_width() > 1:
        w, h = max(w, win.winfo_width()), max(h, win.winfo_height())
    x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - h) // 3
    win.geometry(f"+{max(0, x)}+{max(0, y)}")


class ErrorDialog(tk.Toplevel):
    """Shows what went wrong, and lets the user copy a report or open the bug-report form."""

    def __init__(self, app: App, headline: str, details: str) -> None:
        super().__init__(app)
        self.app, self.details = app, details
        self.title(APP_NAME)
        self.configure(background=T.PAGE)
        self.transient(app)
        self.resizable(False, False)
        body = ttk.Frame(self, padding=(24, 20, 24, 8))
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=headline, style="Section.TLabel", wraplength=480, justify="left").pack(anchor="w")
        box = tk.Text(body, height=min(10, details.count("\n") + 3), width=64, wrap="word", relief="flat",
                      background=T.SURFACE, foreground=T.TEXT, font=app.fonts.body, padx=10, pady=8,
                      highlightthickness=1, highlightbackground=T.LINE)
        box.insert("1.0", details)
        box.configure(state="disabled")
        box.pack(fill="x", pady=(10, 8))
        ttk.Label(body, style="Muted.TLabel", wraplength=480, justify="left", text=(
            "If this keeps happening, report it. The report includes this message and Satchel's recent "
            "log, with your username and home folder removed. Nothing is sent automatically.")).pack(anchor="w")
        self.feedback = ttk.Label(body, style="Muted.TLabel")
        self.feedback.pack(anchor="w", pady=(6, 0))
        btns = ttk.Frame(self, padding=(24, 8, 24, 20))
        btns.pack(fill="x")
        ttk.Button(btns, text="Close", style="Accent.TButton", command=self.destroy).pack(side="right")
        ttk.Button(btns, text="Report on GitHub", command=self._report).pack(side="right", padx=(0, 8))
        ttk.Button(btns, text="Copy error report", command=self._copy).pack(side="right", padx=(0, 8))
        self.bind("<Escape>", lambda e: self.destroy())
        center_over(self, app)
        self.after_idle(self._grab)

    def _grab(self) -> None:
        try:
            self.grab_set()   # keep focus here until closed
        except tk.TclError:
            pass              # window not shown yet (e.g. the app is minimised)

    def _copy(self) -> None:
        self.app.copy_to_clipboard(self.app.make_report(self.details))
        self.feedback.configure(text="Report copied. Paste it wherever you're asking for help.")

    def _report(self) -> None:
        self.app.copy_to_clipboard(self.app.make_report(self.details))
        webbrowser.open(new_issue_url())
        self.feedback.configure(text="Report copied. In the form that opened, paste it into "
                                     "\u201cError report\u201d.")


class ReportDialog(tk.Toplevel):
    """Shows the full report before it's copied or saved, so nothing is shared unseen."""

    def __init__(self, app: App, report: str) -> None:
        super().__init__(app)
        self.app, self.report = app, report
        self.title(f"{APP_NAME}: report a problem")
        self.configure(background=T.PAGE)
        self.transient(app)
        self.geometry("760x560")
        body = ttk.Frame(self, padding=(24, 20, 24, 8))
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Report a problem", style="Title.TLabel").pack(anchor="w")
        ttk.Label(body, style="Muted.TLabel", wraplength=700, justify="left", text=(
            "This is everything the report contains: your system, Satchel's settings summary, recent "
            "network requests and its recent log. Your username and home folder are replaced with "
            "<user> and ~. Nothing is sent: copy it, open the bug-report form, and paste it there."
        )).pack(anchor="w", pady=(2, 12))
        border = tk.Frame(body, bg=T.LINE)
        border.pack(fill="both", expand=True)
        text = tk.Text(border, wrap="none", relief="flat", background=T.SURFACE, foreground=T.TEXT,
                       font=("Menlo" if sys.platform == "darwin" else "Consolas" if sys.platform == "win32"
                             else "TkFixedFont", 10), padx=10, pady=8)
        sb = ttk.Scrollbar(border, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", padx=(0, 1), pady=1)
        text.pack(side="left", fill="both", expand=True, padx=(1, 0), pady=1)
        text.insert("1.0", report)
        text.configure(state="disabled")
        self.feedback = ttk.Label(body, style="Muted.TLabel")
        self.feedback.pack(anchor="w", pady=(8, 0))
        btns = ttk.Frame(self, padding=(24, 8, 24, 20))
        btns.pack(fill="x")
        ttk.Button(btns, text="Open log folder", style="Link.TButton",
                   command=lambda: open_path(log_dir())).pack(side="left")
        ttk.Button(btns, text="Close", command=self.destroy).pack(side="right")
        ttk.Button(btns, text="Open bug-report form", style="Accent.TButton",
                   command=self._open_form).pack(side="right", padx=(0, 8))
        ttk.Button(btns, text="Save as file", command=self._save).pack(side="right", padx=(0, 8))
        ttk.Button(btns, text="Copy report", command=self._copy).pack(side="right", padx=(0, 8))
        self.bind("<Escape>", lambda e: self.destroy())
        center_over(self, app)

    def _copy(self) -> None:
        self.app.copy_to_clipboard(self.report)
        self.feedback.configure(text="Report copied.")

    def _save(self) -> None:
        dest = filedialog.askdirectory(title="Choose where to save the report", parent=self)
        if dest:
            path = save_report(self.report, Path(dest))
            self.feedback.configure(text=f"Saved as {path.name}.")

    def _open_form(self) -> None:
        self.app.copy_to_clipboard(self.report)
        webbrowser.open(new_issue_url())
        self.feedback.configure(text="Report copied. In the form that opened, paste it into "
                                     "\u201cError report\u201d.")


def main() -> None:
    setup_logging()
    if sys.platform == "win32":
        try:  # crisp text on high-DPI Windows displays
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    App().mainloop()
