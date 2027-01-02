"""Optional local Windows window for the same commands as rift-taxi ia.

Open via 'rift-taxi ui' or the checkout shortcut. Tk is imported lazily.
Startup, command copying and history never issue a game input. Preview
uses a read-only worker thread. A deliberate run uses the independent
local controller process and manual link gesture shared with the CLI.
No desktop assistant, external model or network service participates.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import math
import os
from pathlib import Path
import re
import sys
import time

from ..console import powershell_arg
from . import commands, installation, launcher, runs


@dataclass(frozen=True)
class Request:
    args: argparse.Namespace
    command: str


def _command(tokens: list[str]) -> str:
    checkout = installation.checkout()
    prefix = ["python", str(checkout/"taxi.py")] if checkout else ["rift-taxi"]
    return " ".join(powershell_arg(t) for t in [*prefix, *tokens])


def request(verb, character, scale, length, delay, folder) -> Request:
    """Build both the executed settings and the example from one token list."""
    if verb not in ("preview", "start"):
        raise ValueError("Select Preview or Run one IA.")
    value = scale.strip()
    # Validate the input before removing one optional percent symbol.
    commands.scale(value)
    tokens = ["ia", verb]
    if verb == "start":
        if not re.fullmatch(r"[0-9]+ min", length):
            raise ValueError("Choose a time limit from 1 to 10 minutes.")
        tokens.extend(["--minutes", length.removesuffix(" min")])
        if folder is not None:
            tokens.extend(["--addon", str(folder)])
    else:
        if not re.fullmatch(r"[0-9]+ s", delay):
            raise ValueError("Choose a switch time.")
        tokens.extend(["--delay", delay.removesuffix(" s")])
    tokens.extend(["--scale", value.removesuffix("%")])
    if character:
        launcher.character_name(character)
        tokens.extend(["--character", character])
    return Request(commands.options(tokens), _command(tokens))


def history_command(path: Path | None) -> str:
    if path is None:
        return _command(["ia", "history"])
    if not runs.RUN_ID.fullmatch(path.name):
        raise ValueError("Invalid run ID.")
    return _command(["ia", "last", path.name])


def history_label(path: Path, title: str) -> str:
    """Format a UTC folder stamp. The actual ID remains the lookup key."""
    date, clock, token = path.name.split("-")
    day = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    when = f"{clock[:2]}:{clock[2:4]}:{clock[4:]}"
    return f"{day}   {when}    /    {title.split('  /  ')[0]}    /    {token[:6]}"


def preview_message(data: dict) -> tuple[str, str]:
    """Show a snapshot, without implying the group quest is complete."""
    combat = "In combat" if data["combat"] else "Out of combat"
    player = "Player verified" if data["characterMatched"] else "Current player"
    state = f"{player}   /   {data['health']}% health   /   {combat}"
    if data["blocked"] or not data["health"]:
        reason = data.get("blockedReason") or "Check the player and close any open dialogs."
        return "Player unavailable", state+"\n"+reason
    if not data["active"]:
        return "No active Instant Adventure", state+"\nJoin an adventure in RIFT to see its objective."
    count = (f"   /   {data['done']}/{data['total']} shared"
             if data["done"] is not None and data["total"] else "")
    control = "Controls bound" if data["bound"] else "Controls unavailable"
    summary = commands.preview_context(data)
    note = commands.fresh_note(data) or data.get("objectiveNote") or control+". Turn IA link off before starting."
    title = "Hunt already started" if data.get("huntInProgress") else data["objective"].title()+" objective"
    return title+count, state+"\n"+summary+"\n"+note


class Window:
    """Four keyboard-accessible views. Only one task may be pending at once."""

    bg, pane, field, edge = "#10161F", "#192330", "#0A1018", "#344154"
    text, muted, white = "#D4DEEA", "#A7B8CC", "#F5F8FD"
    amber, green, red, blue = "#FFD06B", "#6DE4BB", "#FF9B91", "#89CFFF"
    face = "Segoe UI"
    mono = "Consolas"

    def __init__(self, root, session, folder):
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk = tk, ttk
        self.root, self.session, self.folder = root, session, folder
        self.default_folder = installation.addon_directory()
        self.closing = self.cancelling = False
        self.preview = self.future = self.executor = None
        self.mode = "preview"
        self.command = ""
        self.entries = []
        self.current_path = None
        self.tabs = {}
        root.title("RIFT Taxi   /   Instant Adventures")
        root.configure(bg=self.bg)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.resizable(True, False)
        root.bind("<Escape>", lambda _: self.interrupt())
        root.bind("<F12>", lambda _: self.interrupt())
        root.bind("<F5>", lambda _: self.select(self.mode))
        root.bind("<Control-Shift-C>", lambda _: self.copy())
        body = tk.Frame(root, bg=self.bg, padx=26, pady=20)
        body.pack(fill="both", expand=True)
        self.body = body
        self.compact = root.winfo_screenheight() < 750
        if self.compact:
            body.configure(pady=9)
        self._header()
        self._settings()
        self._output()
        for variable in (self.player, self.scale, self.length, self.delay, self.reach, self.scenario):
            variable.trace_add("write", self.changed)
        self.select("preview")
        # Reserve space for both lines of the command and the result. No
        # screen coordinates are used for input to RIFT by this window.
        root.update_idletasks()
        width = max(652, root.winfo_reqwidth())
        height = root.winfo_reqheight()
        root.minsize(width, height)
        root.geometry(f"{width}x{height}")

    def label(self, parent, text="", size=14, color=None, bold=False, **options):
        return self.tk.Label(parent, text=text, font=(self.face, -size, "bold" if bold else "normal"),
                             bg=parent["bg"], fg=color or self.text, anchor="w", justify="left",
                             padx=0, pady=0, **options)

    def button(self, parent, text, callback, *, bg=None, fg=None, **options):
        bg = bg or self.edge
        button = self.tk.Button(parent, text=text, command=callback, bg=bg, fg=fg or self.white,
                                activebackground=self.blue, activeforeground=self.bg,
                                font=(self.face, -14, "bold"), relief="flat", bd=0, padx=14, pady=9,
                                cursor="hand2", disabledforeground=self.muted, takefocus=True, **options)
        button.bind("<Return>", lambda _: button.invoke())
        return button

    def _header(self):
        tk = self.tk
        # A small shared app icon also replaces Tk's feather in the
        # title bar and the Windows task switcher. No image libraries.
        self.icon = tk.PhotoImage(width=32, height=32)
        self.icon.put(self.bg, to=(0, 0, 32, 32))
        for y in range(32):
            line = []
            for x in range(32):
                ring = 11 < math.hypot(x-15.5, y-15.5) < 14
                path = 5 <= x <= 26 and abs(y - (24-x*.65)) < 1.4
                dot = math.hypot(x-5, y-21) < 3.2 or math.hypot(x-26, y-7) < 3.2
                line.append(self.amber if path or dot else self.blue if ring else self.bg)
            self.icon.put("{"+" ".join(line)+"}", to=(0, y))
        self.root.iconphoto(True, self.icon)
        head = tk.Frame(self.body, bg=self.bg)
        head.pack(fill="x")
        logo = tk.Canvas(head, bg=self.bg, width=36, height=36, highlightthickness=0)
        logo.pack(side="left", padx=(0, 10))
        # A route between two waypoints, kept legible at desktop icon size.
        logo.create_arc(3, 3, 33, 33, style="arc", width=3, start=45, extent=290, outline=self.blue)
        logo.create_line(6, 25, 13, 16, 21, 20, 30, 9, fill=self.amber, width=2)
        for x, y in ((6, 25), (30, 9)):
            logo.create_oval(x-3, y-3, x+3, y+3, fill=self.amber, outline="")
        self.label(head, "RIFT ", 20, self.white, True).pack(side="left")
        self.label(head, "TAXI", 20, self.amber, True).pack(side="left")
        self.browse = self.button(head, "Add-on folder", self.choose_folder, bg=self.pane, fg=self.text)
        self.browse.pack(side="right")
        self.badge = self.label(head, "", 13, self.green, True)
        self.badge.pack(side="right", padx=(0, 12))
        self.label(self.body, "Instant Adventures", 25 if self.compact else 29,
                   self.white, True).pack(fill="x", pady=(7 if self.compact else 17, 3))
        self.caption = self.label(self.body, "", 14, self.muted)
        self.caption.pack(fill="x", pady=(0, 6 if self.compact else 17))
        bar = tk.Frame(self.body, bg=self.pane, padx=4, pady=4)
        bar.pack(fill="x")
        tabs = (("preview", "Preview"), ("start", "Run one IA"), ("history", "History"),
                ("practice", "Practice"))
        for i, (key, caption) in enumerate(tabs):
            bar.columnconfigure(i, weight=1, uniform="tab")
            button = self.button(bar, caption, lambda value=key: self.select(value))
            button.grid(row=0, column=i, sticky="ew")
            self.tabs[key] = button
            self.root.bind(f"<Control-Key-{i+1}>", lambda _, value=key: self.select(value))

    def _settings(self):
        tk, ttk = self.tk, self.ttk
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("Taxi.TCombobox", foreground=self.white, fieldbackground=self.pane,
                        lightcolor=self.edge, darkcolor=self.edge,
                        background=self.edge, bordercolor=self.edge, arrowcolor=self.text,
                        padding=7, arrowsize=14)
        style.map("Taxi.TCombobox", fieldbackground=[("readonly", self.pane)],
                  foreground=[("readonly", self.white)], selectbackground=[("readonly", self.pane)],
                  selectforeground=[("readonly", self.white)])
        self.player = tk.StringVar()
        self.length = tk.StringVar(value="5 min")
        self.delay = tk.StringVar(value="5 s")
        self.scale = tk.StringVar(value="100%")
        self.form = tk.Frame(self.body, bg=self.bg)
        self.form.pack(fill="x", pady=(8, 8) if self.compact else (17, 15))
        self.form.columnconfigure(0, weight=1)
        self.fields = tk.Frame(self.form, bg=self.bg)
        self.fields.grid(row=0, column=0, sticky="ew")
        self.fields.columnconfigure(0, weight=1)
        self.label(self.fields, "Character   /   optional", 13, self.muted, True).grid(
            row=0, column=0, sticky="w", pady=(0, 6))
        outer = tk.Frame(self.fields, bg=self.pane, highlightthickness=1, highlightbackground=self.edge,
                         highlightcolor=self.blue)
        outer.grid(row=1, column=0, sticky="nsew", padx=(0, 12))
        self.entry = tk.Entry(outer, textvariable=self.player, bg=self.pane, fg=self.white,
                              insertbackground=self.white, relief="flat", font=(self.face, -15), width=20)
        self.entry.pack(fill="both", expand=True, padx=9)
        self.placeholder = self.label(outer, "Active player or Name@Shard", 14, self.muted)
        self.editing_player = False
        self.placeholder.bind("<Button-1>", lambda _: self.entry.focus_set())
        self.entry.bind("<FocusIn>", lambda _: self._hint(True))
        self.entry.bind("<FocusOut>", lambda _: self._hint(False))
        self.label(self.fields, "Game UI scale", 13, self.muted, True).grid(
            row=0, column=1, sticky="w", pady=(0, 6))
        self.limit_label = self.label(self.fields, "", 13, self.muted, True)
        self.limit_label.grid(row=0, column=2, sticky="w", pady=(0, 6))
        self.scale_box = self.combo(self.fields, self.scale,
                                    ("50%", "75%", "80%", "90%", "100%", "110%", "125%", "150%", "200%"))
        self.scale_box.configure(state="normal")
        self.scale_box.grid(row=1, column=1, padx=(0, 12), sticky="ew")
        self.length_box = self.combo(self.fields, self.length, ())
        self.length_box.grid(row=1, column=2, sticky="ew")
        self.history = tk.Frame(self.form, bg=self.bg)
        self.history.columnconfigure(0, weight=1)
        self.label(self.history, "Recent runs   /   UTC", 13, self.muted, True).grid(
            row=0, column=0, sticky="w", pady=(0, 6))
        self.history_choice = tk.StringVar()
        self.runs_box = self.combo(self.history, self.history_choice, (), width=40)
        self.runs_box.grid(row=1, column=0, sticky="ew", padx=(0, 10))
        self.runs_box.bind("<<ComboboxSelected>>", lambda _: self.history_result())
        self.button(self.history, "Refresh", self.reload).grid(row=1, column=1, sticky="ew")
        self.practice = tk.Frame(self.form, bg=self.bg)
        self.reach = tk.StringVar(value="Ranged")
        self.scenario = tk.StringVar(value="Standard")
        # The rehearsal cannot inherit a player name, add-on path, duration
        # or any input option from the other two command forms.
        for i, (label, variable, options) in enumerate((
            ("Combat style", self.reach, ("Ranged", "Melee")),
            ("Scenario", self.scenario, tuple(title for title, _ in commands.PRACTICE_SCENARIOS.values())),
        )):
            self.practice.columnconfigure(i, weight=1, uniform="practice")
            self.label(self.practice, label, 13, self.muted, True).grid(
                row=0, column=i, sticky="w", pady=(0, 6))
            box = self.combo(self.practice, variable, options)
            box.grid(row=1, column=i, sticky="ew", padx=(0, 12 if i == 0 else 0))
            if variable is self.reach:
                self.reach_box = box

    def combo(self, parent, value, choices, width=12):
        return self.ttk.Combobox(parent, textvariable=value, values=choices, width=width,
                                 style="Taxi.TCombobox", font=(self.face, -15), state="readonly")

    def _output(self):
        tk = self.tk
        shell = tk.Frame(self.body, bg=self.field, highlightthickness=1,
                         highlightbackground=self.edge, padx=12, pady=9)
        shell.pack(fill="x")
        self.label(shell, "POWERSHELL", 12, self.muted, True).grid(row=0, column=0, sticky="w")
        self.copy_button = self.button(shell, "Copy command", self.copy, bg=self.field, fg=self.blue)
        self.copy_button.configure(pady=2, padx=3)
        self.copy_button.grid(row=0, column=1, sticky="e")
        shell.columnconfigure(0, weight=1)
        self.command_line = tk.Text(shell, fg=self.green, bg=self.field, height=2, width=1, wrap="word",
                                    relief="flat", borderwidth=0, highlightthickness=0, cursor="arrow",
                                    font=(self.mono, -14), state="disabled", takefocus=False)
        self.command_line.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(5, 0))
        self.scrollbar = self.ttk.Scrollbar(shell, orient="vertical", command=self.command_line.yview)
        self.scrollbar.grid(row=1, column=2, sticky="ns", padx=(5, 0))
        self.command_line.configure(yscrollcommand=self._scroll_command)
        self.command_line.tag_configure("verb", foreground=self.white, font=(self.mono, -14, "bold"))

        state = tk.Frame(self.body, bg=self.pane)
        state.pack(fill="x", pady=(7, 7) if self.compact else (14, 18))
        self.stripe = tk.Frame(state, width=3, bg=self.blue)
        self.stripe.pack(side="left", fill="y")
        inner = tk.Frame(state, bg=self.pane, padx=15, pady=11)
        inner.pack(side="left", fill="both", expand=True)
        self.status = self.label(inner, "", 17, self.white, True, width=1)
        self.status.pack(fill="x")
        self.detail = self.label(inner, "", 14, self.text, height=3, width=1, wraplength=553)
        self.detail.pack(fill="x", pady=(3, 0))
        inner.bind("<Configure>", lambda e: self.detail.configure(wraplength=max(100, e.width-35)))

        dock = tk.Frame(self.body, bg=self.bg)
        dock.pack(fill="x")
        self.primary = self.button(dock, "Preview link", self.perform, bg=self.amber, fg=self.bg, width=17)
        self.primary.pack(side="right")
        self.open_files = self.button(dock, "Run folder", self.open_run, bg=self.pane, fg=self.text)
        self.open_files.pack(side="right", padx=(9, 10))
        self.shortcut = self.label(dock, "", 13, self.muted)
        self.shortcut.pack(side="left")
        self.foot = self.label(self.body, "", 12, self.muted)
        self.foot.pack(fill="x", pady=(13, 0))

    def show(self, title, detail, color=None):
        color = color or self.blue
        self.stripe.configure(bg=color)
        self.status.configure(text=title, fg=color)
        self.detail.configure(text=detail)

    def _hint(self, focused=None):
        # A ttk popup may hold focus without a Python widget for it.
        # Track the entry's own events instead of resolving that widget.
        if focused is not None:
            self.editing_player = focused
        if self.player.get() or self.editing_player:
            self.placeholder.place_forget()
        else:
            self.placeholder.place(x=10, rely=.5, anchor="w")

    def _scroll_command(self, first, last):
        if float(first) <= 0 and float(last) >= 1:
            self.scrollbar.grid_remove()
        else:
            self.scrollbar.grid()
            self.scrollbar.set(first, last)

    def _set_command(self, value):
        self.command = value
        self.copy_button.configure(state="normal" if value else "disabled", text="Copy command")
        # A long custom add-on path must remain inspectable before Copy.
        text = self.command_line
        text.configure(state="normal")
        text.delete("1.0", "end")
        text.insert("1.0", value or "Check the settings above to build a command.")
        verb = re.search(r"\b(?:ia (?:preview|start|last|history|practice)|install-addon)\b", value)
        if verb:
            text.tag_add("verb", f"1.{verb.start()}", f"1.{verb.end()}")
        text.yview_moveto(0)
        text.configure(state="disabled")

    def _setup(self):
        if self.mode == "practice":
            self.badge.configure(text="Offline   /   No add-on needed", fg=self.blue)
            return
        self.setup = installation.inspect_addon(self.folder)
        self.badge.configure(text=(f"Add-on {installation.version()}   /   Matched"
                                   if self.setup.matched else "Check add-on"),
                             fg=self.green if self.setup.matched else self.red)

    def select(self, mode):
        """Switch panels only when no controller or read-only check is active."""
        if self.session.busy or self.preview is not None:
            return
        self.mode = mode
        self._setup()
        for key, button in self.tabs.items():
            button.configure(bg=self.edge if mode == key else self.pane,
                             fg=self.amber if mode == key else self.muted)
        self.caption.configure(text={
            "preview": "Check the current character and objective without sending game input.",
            "start": "Use the character’s learned abilities for one adventure on this PC.",
            "history": "Review local results. Group credit and your own hits are recorded separately.",
            "practice": "Try the local controller with simulated objectives. RIFT can stay closed.",
        }[mode])
        self.foot.configure(text=("Gameplay automation can lead to account penalties. Keep RIFT in front."
                                  if mode == "start" else
                                  "Runs locally on this PC.   Ctrl+1 to 4   Switch views     Ctrl+Shift+C   Copy command"))
        self.shortcut.configure(text="Hold F12 in RIFT to stop" if mode == "start" else
                                "Simulation   /   No game input" if mode == "practice" else
                                "F5   Refresh history" if mode == "history" else "Read only   /   No game input")
        self.primary.configure(text={"preview": "Preview link", "start": "Start one IA",
                                     "history": "Open run folder", "practice": "Run simulation"}[mode],
                               bg=self.amber, fg=self.bg)
        self.history.grid_remove()
        self.practice.grid_remove()
        if mode in ("history", "practice"):
            self.fields.grid_remove()
            self.open_files.pack_forget()
            if mode == "history":
                self.history.grid(row=0, column=0, sticky="ew")
                self.reload()
            else:
                self.practice.grid(row=0, column=0, sticky="ew")
                self.changed()
            return
        self.fields.grid()
        self.current_path = self.session.path
        if self.current_path is not None and self.current_path.is_dir():
            self.open_files.pack(side="right", before=self.shortcut, padx=(9, 10))
        else:
            self.open_files.pack_forget()
        start = mode == "start"
        self.limit_label.configure(text="Time limit" if start else "Switch time")
        self.length_box.configure(textvariable=self.length if start else self.delay,
                                  values=[f"{i} min" for i in range(1,11)] if start else ["3 s","5 s","10 s"])
        self.changed()

    def settings(self):
        folder = self.folder if self.folder != self.default_folder else None
        return request(self.mode, self.player.get(), self.scale.get(), self.length.get(), self.delay.get(), folder)

    def practice_settings(self) -> Request:
        """Use the console's option validation even for a local rehearsal."""
        choice = self.scenario.get()
        scenario = next((key for key, (name, _) in commands.PRACTICE_SCENARIOS.items() if name == choice), None)
        if not scenario:
            raise ValueError("Choose a practice scenario.")
        tokens = ["ia", "practice"]
        if scenario not in ("movement", "drill"):
            tokens.extend(["--style", self.reach.get().lower()])
        if scenario != "standard":
            tokens.extend(["--scenario", scenario])
        return Request(commands.options(tokens), _command(tokens))

    def _available(self, enabled):
        """Keep disabled actions legible, including when history is empty."""
        self.primary.configure(state="normal" if enabled else "disabled",
                               bg=self.amber if enabled else self.edge,
                               cursor="hand2" if enabled else "arrow")

    def _setup_help(self):
        """Offer a copyable remedy without executing any installation command."""
        state = self.setup.state
        path = self.folder
        destination = path and path.name == "RiftTaxi" and path.parent.name.lower() == "addons"
        if state in ("missing", "changed") and destination:
            update = state == "changed"
            tokens = ["install-addon"]+(["--update"] if update else [])
            if path != self.default_folder:
                tokens.extend(["--addon", str(path)])
            title = "Update the add-on" if update else "Install the add-on"
            instruction = ("The update backs up the old files before replacing them." if update else
                           "If already installed, choose Add-on folder to locate RiftTaxi.")
            detail = (instruction+"\nCopy the command above and run it in PowerShell.\n"
                      "Reload the RIFT interface and press F5 here to check again.")
        else:
            tokens = ["install-addon", "--help"]
            title = "Check the add-on folder"
            detail = ("Select the RiftTaxi folder under Interface/AddOns.\n"
                      "Press F5 to check again, or open Practice to run offline.")
        try:
            self._set_command(_command(tokens))
        except ValueError as error:
            self._set_command("")
            detail = str(error)
        self.show(title, detail, self.amber)

    def changed(self, *_):
        """Rebuild the literal command as the edit boxes change, without launching it."""
        if self.session.busy or self.preview is not None or self.mode == "history":
            return
        self._hint()
        self._available(False)
        if self.mode != "practice" and not self.setup.matched:
            self._setup_help()
            return
        try:
            job = self.practice_settings() if self.mode == "practice" else self.settings()
        except ValueError as error:
            self._set_command("")
            self.show("Check your settings", str(error), self.red)
            return
        self._set_command(job.command)
        if self.mode == "practice":
            self._available(True)
            name, hint = commands.PRACTICE_SCENARIOS[job.args.scenario]
            self.reach_box.configure(state="disabled" if job.args.scenario in ("movement", "drill") else "readonly")
            self.show(name, hint+"\nUse PowerShell for the full report.")
            return
        self._available(True)
        if self.mode == "preview":
            self.show("Before you preview", "Turn IA link on in RIFT and keep the panel visible.\n"
                      f"Select Preview link, then switch back within {job.args.delay} seconds.\n"
                      "Leave Character empty to use the active player.")
        else:
            self.show("Before you start", "Check IA progress before travel. Stand still with IA link off.\n"
                      "Close chat. Select Start one IA and switch back within 5 seconds.\n"
                      "Click IA link once in the next 25 seconds.", self.amber)

    def copy(self):
        """The clipboard changes only after an explicit copy action."""
        if not self.command or self.session.busy or self.preview is not None:
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.command)
            self.copy_button.configure(text="Copied")
            self.root.after(1400, lambda: self.copy_button.configure(text="Copy command"))
        except self.tk.TclError:
            self.show("Clipboard unavailable", "Close any clipboard dialog and try Copy command again.", self.red)

    def choose_folder(self):
        from tkinter import filedialog
        if self.session.busy or self.preview is not None:
            return
        path = filedialog.askdirectory(parent=self.root, title="Select the installed RiftTaxi folder", mustexist=True)
        if path:
            self.folder = Path(path)
            self.select(self.mode)

    def reload(self):
        """Inspect a bounded list of launch receipts, never raw game events."""
        from itertools import islice
        try:
            self.entries = list(islice(runs.recent(), 30))
        except (OSError, ValueError) as error:
            self.entries = []
            self.history_result()
            self.show("Could not read history", runs.clean(str(error)), self.red)
            return
        self.runs_box.configure(values=[history_label(p, runs.read_run(p).title) for p in self.entries])
        if self.entries:
            self.runs_box.current(0)
        else:
            self.runs_box.set("No recent launches")
        self.history_result()

    def history_result(self):
        index = self.runs_box.current()
        self.current_path = self.entries[index] if 0 <= index < len(self.entries) else None
        self._set_command(history_command(self.current_path))
        self._available(self.current_path is not None)
        if not self.current_path:
            self.show("No runs in launcher history", "When you run one IA, its result will appear here.\n"
                      "Preview never starts a run or saves player data.")
            return
        self.show_result(runs.read_run(self.current_path))

    def show_result(self, result):
        counts = result.stats
        items = [f"{counts[k]} {label}" for k,label in (
            ("objectiveHits","objective hits"), ("casts","casts"), ("heals","heals"),
            ("interactions","interactions"), ("placements","placements")) if counts.get(k)]
        detail = result.detail
        if items and len(detail) < 109:
            detail += "\n"+"    /    ".join(items[:4])
        self.show(result.title, detail, self.green if result.success else self.red if result.release_unknown else self.amber)

    def open_run(self):
        if self.current_path and self.current_path.is_dir() and not self.session.busy and self.preview is None:
            try:
                os.startfile(runs.directory(self.current_path.name))
            except (OSError, ValueError) as error:
                self.show("Could not open the run folder", runs.clean(str(error)), self.red)

    def set_busy(self, busy):
        default = "disabled" if busy else "normal"
        for control in (*self.tabs.values(), self.entry, self.copy_button,
                        self.browse, self.open_files, self.scale_box):
            control.configure(state=default)
        self.length_box.configure(state="disabled" if busy else "readonly")
        if busy:
            self.primary.configure(text="Stop" if self.session.busy else "Cancel preview",
                                   state="normal", cursor="hand2", bg=self.red, fg=self.bg)
        else:
            self.select(self.mode)

    def perform(self):
        """Only a deliberate button event can enter the real-input branch."""
        if self.session.busy or self.preview is not None:
            self.interrupt()
            return
        if self.mode == "history":
            self.open_run()
            return
        if self.mode == "practice":
            args = self.practice_settings().args
            data = commands.practice_data(args)
            ok = data["modelCompleted"]
            head = "Simulation complete" if ok else "Simulation stopped"
            if args.scenario == "movement":
                summary = (f"{data['travel']:.1f} units   /   {data['runningTurns']} running turns\n"
                           f"Forward   {data['forwardDuty']:.1%}   /   Inputs released   "
                           +("Yes" if data["released"] else "No"))
            else:
                activity = (f"{data['placements']} placements" if args.scenario == "drill" else
                            f"{data['playerHits']} hits   /   {data['objectiveHits']} on named targets")
                extra = (commands.items_held(data) if data["itemsHeld"] else f"Self-heals   {data['heals']}")
                interactions = "1 interaction" if data["interactions"] == 1 else f"{data['interactions']} interactions"
                if credit := data.get("credit"):
                    activity = (f"{credit['questsCompleted']} quest events   /   "
                                f"{credit['questsCredited']} credited")
                    extra = f"{credit['xpGained']} synthetic XP"
                unit = data.get("distanceUnit", "units")
                summary = f"{data['travel']:.1f} {unit}   /   {activity}\n{interactions}   /   {extra}"
            self.show(head+f"   /   {data['seconds']:.1f} s", summary+"\n"+data["reason"].capitalize()+".",
                      self.green if ok else self.amber)
            return
        self._setup()
        self.changed()
        if not self.command or not self.setup.matched:
            return
        args = self.settings().args
        if args.command == "preview":
            self.preview = args
            self.deadline = time.monotonic()+args.delay
        elif args.command == "start":
            try:
                self.session.start(self.folder, args.seconds, args.scale, character=args.character)
            except (OSError, ValueError, RuntimeError) as error:
                self.show("Could not start", runs.clean(str(error)), self.red)
                return
        self.set_busy(True)
        self.refresh()

    def refresh(self):
        """Only this UI thread updates Tk. No control-loop timing depends on it."""
        if self.preview is not None:
            if self.future is not None and self.future.done():
                try:
                    data = self.future.result()
                    label, detail = preview_message(data)
                    color = (self.amber if data["blocked"] or not data["health"] or data.get("objectiveNote")
                             else self.green if data["active"] else self.blue)
                except (OSError, RuntimeError, ValueError) as error:
                    label, detail, color = "Could not read IA link", runs.clean(str(error)), self.red
                self.preview = self.future = None
                self.set_busy(False)
                if self.cancelling:
                    self.cancelling = False
                    self.show("Preview cancelled", "No game input was sent.")
                else:
                    self.show(label, detail, color)
                return
            left = math.ceil(self.deadline-time.monotonic())
            if left > 0:
                self.show(f"Switch to RIFT now   /   {left} s", "Leave IA link on. Keep the panel visible.")
            elif self.future is None:
                self.show("Reading IA link", "Wait for two fresh samples in the same game window.")
                if self.executor is None:
                    self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="TaxiPreview")
                self.future = self.executor.submit(commands.preview_data, self.preview)
        elif self.session.busy:
            result = self.session.poll()
            if result is not None:
                self.finish(result)
                return
            if not self.cancelling:
                current = launcher.stage(self.session.path)
                clock = f"   /   {current.remaining} s" if current.remaining else ""
                self.show(current.title+clock, current.detail, self.green if current.name == "running" else self.amber)
        else:
            return
        self.timer = self.root.after(120, self.refresh)

    def interrupt(self):
        """Cancel a snapshot or ask the live supervisor to release its inputs."""
        if self.session.busy:
            self.cancel()
        elif self.preview is not None:
            if self.future is None:
                self.root.after_cancel(self.timer)
                self.preview = None
                self.set_busy(False)
                self.show("Preview cancelled", "No game input was sent.")
            else:
                self.cancelling = True
                self.show("Finishing read-only check", "Discarding the preview.")

    def cancel(self):
        # Retain the warning through subsequent progress ticks if the
        # marker cannot be written. Keep Stop enabled for a manual retry.
        self.cancelling = True
        try:
            self.session.stop()
        except OSError:
            self.show("Hold F12 now", "Could not write the stop file. Keep F12 held in RIFT.", self.red)
            self.closing = False
            return
        self.primary.configure(text="Stopping...")
        self._available(False)
        self.show("Stop requested", "Waiting for the controller to report input release.", self.amber)

    def finish(self, result):
        self.cancelling = False
        if self.closing and not result.release_unknown:
            self.root.destroy()
            return
        if self.closing:
            self.closing = False
            self.root.bell()
        self.set_busy(False)
        self.show_result(result)

    def close(self):
        if self.session.busy:
            self.closing = True
            self.cancel()
        else:
            if self.executor is not None:
                self.executor.shutdown(wait=False, cancel_futures=True)
            self.root.destroy()


def open_window(*, check=False, folder=None) -> int:
    """A hidden setup check never starts the controller or desktop reader."""
    if sys.platform != "win32":
        raise ValueError("The optional window requires Windows.")
    import tkinter as tk
    try:
        root = tk.Tk()
    except tk.TclError as error:
        raise RuntimeError("Cannot open Tk. Check the Windows desktop and Python installation.") from error
    root.withdraw()
    try:
        app = Window(root, launcher.new_session(), folder or installation.addon_directory())
        if check:
            if not app.setup.matched:
                raise RuntimeError(app.setup.detail)
            if not app.session.interpreter.is_file() or app.session.busy:
                raise RuntimeError("Check the local Python interpreter.")
            print("Ready", installation.version(), root.winfo_reqwidth(), root.winfo_reqheight())
        else:
            root.deiconify()
            root.mainloop()
        return 0
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass
