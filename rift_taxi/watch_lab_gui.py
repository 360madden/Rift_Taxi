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

from .watch_cases import MAX_SERIES, PROFILES
from .watch_drive import Course, Response, Scenario, Timing
from .watch_driver import PREVIOUS, TUNED
from .watch_dynamics import bounded
from .watch_lab import challenge, experiment, read_policy, replay_case, reproduce
from .watch_observations import read_cadence
from .watch_reports import replay
from .watch_surface import Blocked
from .watch_traffic import SCENARIOS
from .watch_verify import identifier


def manual(values, *, cadence=None, loaded=None):
    """Convert strings to the exact same bounded settings used by the CLI."""
    if cadence is not None:
        # Disabled clock fields never drive sampling. Keep their original
        # metadata so a matrix replay agrees with its saved CLI episode.
        clock = loaded.timing if loaded else Timing()
        values = dict(values, sample_ms=clock.sample_ms, sample_jitter_ms=clock.sample_jitter_ms)

    def parse(defaults):
        return type(defaults)(**{k: type(v)(values[k]) for k, v in asdict(defaults).items()})
    case = Scenario(values["scene"], int(values["seed"]), parse(Response()), parse(Timing()),
                    float(values["offset"]))
    if case == loaded:
        # The form parses degrees as floats. Matrix rows may store integers.
        case = loaded
    return case.with_cadence(cadence) if cadence is not None else case


SIZES = {
    "Quick": dict(count=8, training=8, validation=8, repeats=8, faults=4, stress=8, coast=32, convoy=16),
    "Full": dict(count=32, training=48, validation=64, repeats=128, faults=64, stress=128, coast=500, convoy=128),
}


def audit_status(result):
    """An accurately reproduced failure is still a failed trip."""
    verdict = "passed" if result["passed"] else "failed"
    return f'Reproduced {result["checkedFiles"]} files. The original trip and stop checks {verdict}.'


def settings(mode, selected, compare, size, series, *, cadence=None):
    """Freeze GUI choices on the Tk thread. Search has its own incumbent."""
    prior = PREVIOUS if selected == TUNED else TUNED
    options = dict(against=prior if compare and mode != "optimize" else None)
    if mode != "trip":
        options.update(SIZES[size], series=int(series), cadence=cadence)
        bounded(options["series"], "series", 0, MAX_SERIES, integer=True)
        if mode != "optimize":
            options["count"] = None
    return options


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
    compare = tk.BooleanVar(value=True)
    comparison = tk.StringVar(value="Compare with earlier steering")
    size, series = tk.StringVar(value="Quick"), tk.StringVar(value="0")
    controls = []
    sample_fields = []
    cadence = None
    loaded = None
    replay_clock = tk.BooleanVar(value=False)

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
        entry = field(right, i, label, key)
        if key in ("sample_ms", "sample_jitter_ms"):
            sample_fields.append(entry)

    def populate(response, timing):
        for k, value in {**asdict(response), **asdict(timing)}.items():
            fields[k].set(str(value))

    def preset(*_):
        nonlocal loaded
        loaded = None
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
                comparison.set("Compare with earlier steering" if policy == TUNED
                               else "Compare with built-in steering")
            except (ValueError, OSError) as exc:
                status.set(str(exc))

    def reset_policy():
        nonlocal policy
        policy = TUNED
        policy_text.set("Built-in steering")
        comparison.set("Compare with earlier steering")

    def refresh_clock():
        for entry in sample_fields:
            entry.state(["disabled" if cadence is not None else "!disabled"])

    def switch_clock():
        nonlocal cadence
        cadence = None
        if replay_clock.get():
            path = course.parent/"bridge-cadence.json"
            if not path.is_file():
                chosen = filedialog.askopenfilename(parent=root, title="Select a saved capture clock",
                                                    filetypes=[("Watch cadence", "*.json")])
                if not chosen:
                    replay_clock.set(False)
                    return
                path = Path(chosen)
            try:
                cadence = read_cadence(path)
                status.set(f"Using {len(cadence)} capture gaps from {path.name}. Read delay still applies.")
            except (ValueError, OSError) as exc:
                replay_clock.set(False)
                status.set(str(exc))
        else:
            status.set("Using the sample interval and jitter settings.")
        refresh_clock()

    def load_case():
        nonlocal loaded
        # A matrix seed encodes a complete profile. Setting just the seed
        # field must not silently change the user's other manual settings.
        try:
            case = challenge(int(fields["seed"].get()))
            fields["profile"].set("")
            fields["scene"].set(case.scene)
            fields["offset"].set(str(case.offset))
            populate(case.response, case.timing)
            loaded = case
            status.set("Matrix settings loaded. Use the matching policy for exact reproduction.")
        except ValueError as exc:
            status.set(str(exc))

    params = row(4)
    button(params, "Load matrix seed", load_case)
    button(params, "Load policy…", select_policy)
    button(params, "Reset steering", reset_policy)
    ttk.Label(params, textvariable=policy_text).pack(side="left")
    options = row(5)
    toggle = ttk.Checkbutton(options, variable=compare, textvariable=comparison)
    toggle.pack(side="left", padx=(0, 14))
    ttk.Label(options, text="Batch").pack(side="left")
    batch = ttk.Combobox(options, state="readonly", values=tuple(SIZES), textvariable=size, width=7)
    batch.pack(side="left", padx=(5, 12))
    ttk.Label(options, text="Series").pack(side="left")
    number = ttk.Entry(options, textvariable=series, width=6)
    number.pack(side="left", padx=5)
    controls.extend((toggle, batch, number))
    messages = Queue()
    busy = False

    def work(mode, selected, case, output, config):
        """No Tk objects or callbacks cross into process workers."""
        def progress(text):
            messages.put(("progress", text))

        try:
            if mode == "verify":
                # The chosen folder is input only. Do not open an HTML
                # file from it, even if the machine reports matched.
                result = audit_status(reproduce(course, output, workers=4, progress=progress))
                path = None
            elif mode == "saved":
                audit = replay_case(course, output=output, **config)
                verdict = "passed" if audit["passed"] else "failed"
                result = f'Reproduced {audit["seed"]} · check {verdict} · {audit["outcome"]}'
                path = output/"replay.html"
            elif mode == "trip":
                trip = replay(Course.open(course), case, selected, output, **config)[0]
                path = output/"replay.html"
                result = trip["reason"] or trip["status"]
            else:
                report = experiment(course, output, base=selected, workers=4, **config,
                                    progress=progress)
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
                refresh_clock()
                if kind == "error":
                    status.set(value)
                else:
                    result, path = value
                    if path is None:
                        status.set(result)
                        return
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
        output = course.parent/datetime.now().strftime("dynamics-%Y%m%d-%H%M%S-%f")
        if mode in ("verify", "saved"):
            config, case = {}, None
            if mode == "saved":
                try:
                    config["seed"] = int(fields["seed"].get())
                except ValueError:
                    status.set("Enter the batch seed in Random seed.")
                    return
            selected = filedialog.askdirectory(parent=root, initialdir=course.parent,
                                                title="Select a saved batch", mustexist=True)
            if not selected:
                return
            if mode == "saved":
                config["folder"] = Path(selected)
            else:
                output = Path(selected)
        else:
            try:
                case = (manual({k: v.get() for k, v in fields.items()}, cadence=cadence, loaded=loaded)
                        if mode == "trip" else None)
                config = settings(mode, policy, compare.get(), size.get(), series.get(), cadence=cadence)
            except ValueError as exc:
                status.set(str(exc))
                return
        for widget in controls:
            widget.state(["disabled"])
        busy = True
        status.set("Running the offline experiment…")
        Thread(target=work, args=(mode, policy, case, output, config)).start()
        root.after(100, poll)

    actions = row(6)
    button(actions, "Run and open replay", lambda: start("trip"))
    button(actions, "Benchmark", lambda: start("benchmark"))
    button(actions, "Optimize and test", lambda: start("optimize"))
    clock = ttk.Checkbutton(actions, variable=replay_clock, text="Use saved gaps", command=switch_clock)
    clock.pack(side="left")
    controls.append(clock)
    saved = row(7)
    button(saved, "Verify batch…", lambda: start("verify"))
    button(saved, "Replay batch seed…", lambda: start("saved"))
    ttk.Label(saved, text="Uses Random seed and the saved settings.").pack(side="left")
    ttk.Label(page, text="Quick tests 64 normal trips. Full tests 1,024. Optimize compares with the current policy.",
              wraplength=555).grid(row=8, column=0, columnspan=2, sticky="w", pady=(5, 3))
    ttk.Label(page, textvariable=status, wraplength=555).grid(row=9, column=0, columnspan=2, sticky="w")
