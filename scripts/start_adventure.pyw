"""Open RIFT Taxi's Windows companion. Opening this file sends no game input.

Double-click from this checkout, or use python scripts/start_adventure.pyw
--check for an installation and layout check without showing a window.
The explicit Start button opens one CLI launch window. A separate manual
click in RIFT is required. No saved character, queue or automatic restart.
"""
from __future__ import annotations

import ctypes
import math
import os
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from rift_taxi.ia.launcher import Message, Session, addon_matches, source_files


def addon_directory() -> Path:
    """Follow the Windows Documents redirection, including OneDrive."""
    folder = ctypes.create_unicode_buffer(260)
    api = ctypes.WinDLL("shell32").SHGetFolderPathW
    api.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                    ctypes.c_uint32, ctypes.c_wchar_p]
    api.restype = ctypes.c_long
    if api(None, 5, None, 0, folder) != 0 or not folder.value:
        raise OSError("Could not locate the Windows Documents folder.")
    return Path(folder.value)/"RIFT"/"Interface"/"AddOns"/"RiftTaxi"


def version() -> str:
    toc = source_files()[0].read_text(encoding="utf-8")
    return re.search(r'^Version\s*=\s*"([^"]+)"', toc, re.MULTILINE)[1]


class Window:
    """A status window only. All native game operations stay in the CLI."""

    bg, pane, edge = "#0e1323", "#192039", "#384361"
    title, text, muted = "#f5f6fc", "#d0d7ec", "#a3afcb"
    gold, green, red = "#ffd36b", "#70e1b6", "#ff9a93"
    font = "Segoe UI"

    def __init__(self, root, session, folder):
        import tkinter as tk
        from tkinter import ttk
        self.root, self.session, self.folder = root, session, folder
        self.closing = self.cancelling = False
        self.started = 0.
        root.configure(bg=self.bg)
        root.title("RIFT Taxi  ·  Instant Adventure")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        body = tk.Frame(root, bg=self.bg, padx=26, pady=22)
        body.pack(fill="both", expand=True)

        def label(parent, text, size=14, color=None, bold=False, **options):
            return tk.Label(parent, text=text, font=(self.font, -size, "bold" if bold else "normal"),
                            bg=parent["bg"], fg=color or self.text, padx=0, pady=0,
                            justify="left", anchor="w", **options)

        def button(parent, text, callback, bg, fg, **options):
            return tk.Button(parent, text=text, command=callback, bg=bg, fg=fg,
                             activebackground=self.title, activeforeground=self.bg,
                             font=(self.font, -14, "bold"), relief="flat", bd=0, padx=16,
                             pady=10, cursor="hand2", disabledforeground=self.muted, **options)

        brand = tk.Frame(body, bg=self.bg)
        brand.pack(fill="x")
        # Compact route and ring emblem in the repository banner colors.
        logo = tk.Canvas(brand, bg=self.bg, width=36, height=36, highlightthickness=0)
        logo.pack(side="left", padx=(0, 9))
        logo.create_arc(3, 3, 33, 33, style="arc", width=3, start=50, extent=290, outline="#a78bfa")
        logo.create_line(6, 25, 13, 16, 21, 20, 29, 9, fill=self.gold, width=2)
        for x, y in ((6, 25), (29, 9)):
            logo.create_oval(x-3, y-3, x+3, y+3, fill=self.gold, outline="")
        label(brand, "RIFT TAXI", 17, self.gold, True).pack(side="left")
        self.badge = label(brand, "", 13, self.muted, True)
        self.badge.pack(side="right")
        label(body, "Instant Adventure", 29, self.title, True).pack(fill="x", pady=(17, 2))
        label(body, "Taxi uses your active character and learned abilities for one quest.",
              14, self.muted).pack(fill="x", pady=(0, 16))

        instructions = tk.Frame(body, bg=self.pane, padx=14, pady=10)
        instructions.pack(fill="x")
        for i, text in enumerate((
            "Join an adventure, accept travel and leave IA link off.",
            "Choose Start below. Switch back to RIFT within 5 seconds.",
            "Click IA link once, 5–30 seconds after choosing Start.",
        ), 1):
            row = tk.Frame(instructions, bg=self.pane)
            row.pack(fill="x", pady=4)
            label(row, str(i), 14, self.gold, True, width=3).pack(side="left")
            label(row, text).pack(side="left")
        label(instructions, "Hold F12 to stop. Stay in RIFT and keep chat and dialogs closed.",
              13, self.green, True).pack(fill="x", pady=(8, 4))

        # Independent controls for the hard wall time limit and game scale.
        # No character list or stored identity can override the active actor.
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("Taxi.TCombobox", foreground=self.title, fieldbackground=self.pane,
                        background=self.edge, bordercolor=self.edge, arrowcolor=self.text,
                        padding=6, arrowsize=14)
        style.map("Taxi.TCombobox", fieldbackground=[("readonly", self.pane)],
                  foreground=[("readonly", self.title)], selectbackground=[("readonly", self.pane)],
                  selectforeground=[("readonly", self.title)])
        settings = tk.Frame(body, bg=self.bg)
        settings.pack(fill="x", pady=(17, 12))
        self.length = tk.StringVar(value="5 minutes")
        self.scale = tk.StringVar(value="100%")
        for i, (caption, variable, options) in enumerate((
            ("Time limit", self.length, ("1 minute", "2 minutes", "3 minutes", "5 minutes", "10 minutes")),
            ("Game UI scale", self.scale, ("50%", "75%", "80%", "90%", "100%", "110%", "125%", "150%", "200%")),
        )):
            col = tk.Frame(settings, bg=self.bg)
            col.grid(row=0, column=i, sticky="ew", padx=(0, 8) if not i else (8, 0))
            settings.columnconfigure(i, weight=1, uniform="options")
            label(col, caption, 13, self.muted, True).pack(fill="x", pady=(0, 5))
            box = ttk.Combobox(col, style="Taxi.TCombobox", textvariable=variable, values=options,
                               font=(self.font, -14), state="readonly" if not i else "normal")
            box.pack(fill="x")
            if i:
                self.scale_box = box
            else:
                self.length_box = box

        self.status = label(body, "", 16, self.title, True)
        self.status.pack(fill="x", pady=(5, 2))
        self.detail = label(body, "", 13, self.text, wraplength=494, height=3)
        self.detail.pack(fill="x", anchor="w")
        buttons = tk.Frame(body, bg=self.bg)
        buttons.pack(fill="x", pady=(7, 9))
        self.primary = button(buttons, "Start one IA", self.run_or_stop, self.gold, self.bg)
        self.primary.pack(side="left", fill="x", expand=True)
        self.open_files = button(buttons, "Run folder", self.open_run, self.edge, self.title,
                                 state="disabled")
        self.open_files.pack(side="left", padx=(9, 0))
        self.browse = button(buttons, "Add-on folder", self.choose_folder, self.edge, self.title)
        self.browse.pack(side="left", padx=(9, 0))
        label(body, "Gameplay automation can lead to account penalties.", 12,
              self.muted).pack(fill="x", pady=(3, 0))
        self.check_files()
        # Keep the same button positions when shorter status or result
        # text replaces the initial instructions. Respect larger fonts.
        root.update_idletasks()
        root.geometry(f"{max(552, root.winfo_reqwidth())}x{root.winfo_reqheight()}")

    def show(self, title, detail, color=None):
        self.status.configure(text=title, fg=color or self.title)
        self.detail.configure(text=detail)

    def check_files(self):
        matched = addon_matches(self.folder)
        self.badge.configure(text=f"Add-on {version()} on disk" if matched else "Add-on mismatch",
                             fg=self.green if matched else self.red)
        self.primary.configure(state="normal" if matched else "disabled",
                               bg=self.gold if matched else self.edge)
        if matched:
            self.show("Ready to start", "Reload RIFT’s interface after updating Taxi. Movement and "
                      "combat start only after you click IA link in the game.")
        else:
            self.show("Choose the installed RiftTaxi folder",
                      "Select the matching folder in RIFT’s Interface → AddOns directory. "
                      "The launcher will check the files again before starting.", self.red)
        return matched

    def choose_folder(self):
        from tkinter import filedialog
        chosen = filedialog.askdirectory(parent=self.root, title="Choose the installed RiftTaxi folder",
                                         mustexist=True)
        if chosen and not self.session.busy:
            self.folder = Path(chosen)
            self.check_files()

    def open_run(self):
        if self.session.path and self.session.path.is_dir() and not self.session.busy:
            try:
                os.startfile(self.session.path)
            except OSError as exc:
                self.show("Could not open the run folder", str(exc), self.red)

    def run_or_stop(self):
        if self.session.busy:
            self.cancel()
            return
        if not self.check_files():
            return
        try:
            seconds = int(self.length.get().split()[0])*60
            scale = float(self.scale.get().strip().removesuffix("%"))/100
            self.session.start(self.folder, seconds, scale)
        except ValueError:
            self.show("Check setup", "Use a game UI scale between 50% and 200%. Check the installed "
                      "add-on folder and Python interpreter.", self.red)
            return
        except (OSError, RuntimeError) as exc:
            self.show("Could not start", str(exc), self.red)
            return
        self.started = time.monotonic()
        self.primary.configure(text="Stop", bg=self.red, state="normal")
        for item in (self.length_box, self.scale_box, self.open_files, self.browse):
            item.configure(state="disabled")
        self.refresh()

    def cancel(self):
        try:
            self.session.stop()
        except OSError:
            self.show("Hold F12 now", "Could not create the stop file. Keep F12 held in RIFT.", self.red)
            self.closing = False
            return
        self.cancelling = True
        self.primary.configure(text="Stopping…", state="disabled")
        self.show("Stop requested", "Waiting for the controller to close and report input release.")

    def refresh(self):
        result = self.session.poll()
        if result:
            self.finish(result)
            return
        if not self.cancelling:
            elapsed = time.monotonic()-self.started
            if elapsed < 5:
                self.show(f"Switch to RIFT now    ·    {math.ceil(5-elapsed)} s",
                          "Keep IA link off until the initial five seconds have passed.", self.gold)
            elif (self.session.path/"admission.json").is_file():
                self.show("Current adventure detected", "Stay in RIFT. Hold F12 to stop.", self.green)
            else:
                self.show("Waiting for IA link", "Click IA link once in the intended game window. "
                          "A different window or character will cancel the launch.", self.gold)
        self.root.after(150, self.refresh)

    def finish(self, result: Message):
        self.cancelling = False
        self.primary.configure(text="Start one IA", bg=self.gold, state="normal")
        self.length_box.configure(state="readonly")
        self.scale_box.configure(state="normal")
        self.browse.configure(state="normal")
        if self.session.path.is_dir():
            self.open_files.configure(state="normal")
        self.show(result.title, result.detail, self.green if result.success else self.red)
        if self.closing:
            if result.release_unknown:
                self.closing = False
                self.root.bell()
            else:
                self.root.destroy()

    def close(self):
        if self.session.busy:
            self.closing = True
            self.cancel()
        else:
            self.root.destroy()


def main():
    if sys.platform != "win32" or sys.argv[1:] not in ([], ["--check"]):
        raise SystemExit("Run on Windows without arguments or use --check.")
    import tkinter as tk
    checking = sys.argv[1:] == ["--check"]
    window = tk.Tk()
    window.withdraw()
    try:
        folder = addon_directory()
    except OSError:
        folder = Path.home()/"Documents"/"RIFT"/"Interface"/"AddOns"/"RiftTaxi"
    session = Session(ROOT, Path(sys.executable).with_name("python.exe"))
    app = Window(window, session, folder)
    window.update_idletasks()
    if checking:
        try:
            if not app.check_files() or not session.interpreter.is_file() or session.busy:
                raise RuntimeError("Check installed add-on and interpreter paths.")
            print("Ready", version(), window.winfo_reqwidth(), window.winfo_reqheight())
        finally:
            window.destroy()
        return
    window.deiconify()
    window.mainloop()


if __name__ == "__main__":
    main()
