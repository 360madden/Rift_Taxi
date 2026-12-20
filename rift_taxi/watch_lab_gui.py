"""Desktop controls for the standalone Watch dynamics experiment.

Requires Tk only when launched. Run against an explicitly selected local
course, writing new private folders beside it. Batch work stays off the
UI thread. No physical inputs, network, game reader or desktop automation.
"""
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
import webbrowser

from .watch_cases import PROFILES
from .watch_drive import Course, Response, Scenario, Timing
from .watch_driver import TUNED
from .watch_lab import challenge, experiment, read_policy
from .watch_reports import replay
from .watch_surface import Blocked
from .watch_traffic import SCENARIOS
from .watch_verify import identifier


def manual(values):
    """Convert strings to the exact same bounded settings used by the CLI."""
    def parse(defaults):
        return type(defaults)(**{k: type(v)(values[k]) for k, v in asdict(defaults).items()})
    return Scenario(values["scene"], int(values["seed"]), parse(Response()), parse(Timing()),
                    float(values["offset"]))


def panel(root, course):
    """Display trip presets, manual parameters, replay and automated checks.

    A worker snapshots settings before starting and reports only plain
    strings and paths through a queue. Tk operations and opening the saved
    report are confined to the UI thread. The output is never overwritten.
    """
    import tkinter as tk
    from tkinter import ttk, filedialog

    root.title("RIFT Taxi | Watch dynamics")
    page = ttk.Frame(root, padding=18)
    page.pack(fill="both", expand=True)
    page.columnconfigure((0, 1), weight=1)
    ttk.Label(page, text="Sanctum Watch → Tavril Plaza", font=("Segoe UI", 16, "bold")).grid(
        row=0, column=0, columnspan=2, sticky="w")
    ttk.Label(page, text="Offline dynamics  ·  Historical build 1179  ·  No game input").grid(
        row=1, column=0, columnspan=2, sticky="w", pady=(2, 12))
    fields = {}
    status = tk.StringVar(value="Choose a scenario or keep combined for cargo and crossing traffic.")
    policy = TUNED
    policy_text = tk.StringVar(value="Built-in steering")
    controls = []

    def group(title, column):
        box = ttk.LabelFrame(page, text=title, padding=10)
        box.grid(row=2, column=column, sticky="nsew", padx=(0, 6) if column == 0 else (6, 0))
        box.columnconfigure(1, weight=1)
        return box

    def field(parent, row, label, key, value="", options=None):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 10))
        fields[key] = var = tk.StringVar(value=value)
        if options:
            widget = ttk.Combobox(parent, textvariable=var, state="readonly", values=options, width=12)
        else:
            widget = ttk.Entry(parent, textvariable=var, width=12)
        widget.grid(row=row, column=1, sticky="ew", pady=2)
        controls.append(widget)
        return widget

    left = group("Journey and movement", 0)
    right = group("Timing and sensor", 1)
    profile = field(left, 0, "Preset", "profile", "standard", tuple(PROFILES))
    field(left, 1, "Traffic", "scene", "combined", SCENARIOS)
    field(left, 2, "Random seed", "seed", "1179")
    field(left, 3, "Heading offset (°)", "offset", "0")
    for i, (label, key) in enumerate((
        ("Speed (units/s)", "speed"), ("Turn (°/s)", "turn"), ("Acceleration (ms)", "accel_ms"),
        ("Braking (ms)", "brake_ms"), ("Turn ramp (ms)", "spin_ms"),
    ), 4):
        field(left, i, label, key)
    for i, (label, key) in enumerate((
        ("Key delay (ms)", "key_ms"), ("Key jitter (±ms)", "key_jitter_ms"),
        ("Read delay (ms)", "read_ms"), ("Read jitter (±ms)", "read_jitter_ms"),
        ("Sample interval (ms)", "sample_ms"), ("Sample jitter (±ms)", "sample_jitter_ms"),
        ("Packet loss (%)", "loss_pct"), ("Delay spikes (%)", "spike_pct"),
        ("Pose noise (±units)", "noise"),
    )):
        field(right, i, label, key)

    def populate(response, timing):
        for k, value in {**asdict(response), **asdict(timing)}.items():
            fields[k].set(str(value))

    def preset(*_):
        populate(*PROFILES[fields["profile"].get()])

    profile.bind("<<ComboboxSelected>>", preset)
    preset()
    ttk.Label(page, text="Use 20 ms steps for timing. Bridge approximates earlier reads. Bursty adds drops.").grid(
        row=3, column=0, columnspan=2, sticky="w", pady=(5, 10))

    def row(number):
        bar = ttk.Frame(page)
        bar.grid(row=number, column=0, columnspan=2, sticky="ew", pady=4)
        return bar

    def button(bar, title, action):
        b = ttk.Button(bar, text=title, command=action)
        b.pack(side="left", padx=(0, 6))
        controls.append(b)

    def select_policy():
        nonlocal policy
        path = filedialog.askopenfilename(parent=root, title="Choose a saved Watch policy",
                                          filetypes=[("Steering policy", "*.json")])
        if path:
            try:
                policy = read_policy(Path(path))
                policy_text.set("Policy "+identifier(policy.parameters())[:10])
            except (ValueError, OSError) as exc:
                status.set(str(exc))

    def reset_policy():
        nonlocal policy
        policy = TUNED
        policy_text.set("Built-in steering")

    def load_case():
        # A matrix seed encodes a complete profile. Setting just the seed
        # field must not silently change the user's other manual settings.
        try:
            case = challenge(int(fields["seed"].get()))
            fields["profile"].set("")
            fields["scene"].set(case.scene)
            fields["offset"].set(str(case.offset))
            populate(case.response, case.timing)
            status.set("Matrix settings loaded. Use the matching policy for exact reproduction.")
        except ValueError as exc:
            status.set(str(exc))

    params = row(4)
    button(params, "Load matrix seed", load_case)
    button(params, "Load policy…", select_policy)
    button(params, "Reset steering", reset_policy)
    ttk.Label(params, textvariable=policy_text).pack(side="left")
    messages = Queue()
    busy = False

    def work(mode, selected, case, output):
        """No Tk objects or callbacks cross into process workers."""
        try:
            if mode == "trip":
                trip, _ = replay(Course.open(course), case, selected, output)
                path = output/"replay.html"
                result = trip["reason"] or trip["status"]
            else:
                report = experiment(course, output, base=selected, workers=4,
                                    count=8 if mode == "optimize" else None,
                                    training=8, validation=8, repeats=8, faults=4, stress=8,
                                    progress=lambda s: messages.put(("progress", s)))
                result = "Checks passed" if report["passed"] else "Review failed checks"
                path = output/"index.html"
            messages.put(("complete", (result, path)))
        except (Blocked, ValueError, OSError, RuntimeError) as exc:
            messages.put(("error", str(exc)))
        except Exception as exc:
            # Always unlock the panel after an unexpected worker failure.
            messages.put(("error", f"{type(exc).__name__} · {exc}"))

    def poll():
        nonlocal busy
        try:
            while True:
                kind, value = messages.get_nowait()
                if kind == "progress":
                    status.set(value)
                    continue
                busy = False
                for widget in controls:
                    widget.state(["!disabled"])
                if kind == "error":
                    status.set(value)
                else:
                    result, path = value
                    status.set(f"{result} · {path}")
                    try:
                        webbrowser.open(path.resolve().as_uri())
                    except (OSError, webbrowser.Error):
                        status.set(f"Open the saved report at {path}")
                return
        except Empty:
            root.after(100, poll)

    def start(mode):
        nonlocal busy
        if busy:
            return
        try:
            case = manual({k: v.get() for k, v in fields.items()}) if mode == "trip" else None
        except ValueError as exc:
            status.set(str(exc))
            return
        output = course.parent/datetime.now().strftime("dynamics-%Y%m%d-%H%M%S-%f")
        for widget in controls:
            widget.state(["disabled"])
        busy = True
        status.set("Running the offline experiment…")
        Thread(target=work, args=(mode, policy, case, output)).start()
        root.after(100, poll)

    actions = row(5)
    button(actions, "Run and open replay", lambda: start("trip"))
    button(actions, "Benchmark", lambda: start("benchmark"))
    button(actions, "Optimize and test", lambda: start("optimize"))
    ttk.Label(page, text="Batch buttons use fixed test matrices. Saved policies are loaded explicitly.").grid(
        row=6, column=0, columnspan=2, sticky="w", pady=(5, 3))
    ttk.Label(page, textvariable=status, wraplength=555).grid(row=7, column=0, columnspan=2, sticky="w")
