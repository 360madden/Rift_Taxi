# Offline movement review

For a quick check, run `python taxi.py ia practice --scenario movement` from the repository root. It uses the local driver and an in-memory body, display, clock and release worker. There is no game input, model API or desktop controller.

## Build the optional 3D viewer

Use Python 3.11 or later, Node.js and npm. From the repository root, run the following in PowerShell.

```powershell
npm.cmd ci --prefix scripts/motion_preview --ignore-scripts --no-audit --no-fund
python -B -m scripts.motion_preview.build
```

The first command installs the pinned development packages. The second runs both controllers on each synthetic course and writes `artifacts/taxi-motion.html`. Open that file in a WebGL 2 browser. The page is self-contained and runs offline. Neither npm nor the viewer is part of Taxi's Python installation. Use `--output NAME.html` to select a different file. Rebuilding replaces the chosen output.

## Compare the runs

- **Three bends** follows a guide at 6.4 units per second. **Fast turns** uses 7.8 units per second and a 4.5 radian per second turn. **Reversed keys** swaps the turn response and reduces travel speed to 4.9 units per second.
- Both panels receive the same guide, speed, controls and quantized 10 Hz position feed for their own run. Short steps declines continuous movement. The other panel runs the current controller. Neither can read the simulated body's heading or speed directly.
- Watch **W presses**, **W held** and the two timeline strips. The percentages and strips refer to each approach from the first DOWN to the last UP. Displayed speed estimates horizontal movement over a 212 ms window. The body can finish moving after key release.
- Choose **Chase**, **Side** or **Overhead**. Drag to orbit, scroll to zoom and double-click to reset. The overhead ribbon brightens along each traveled path.
- Drag the timeline to pause and seek. With focus outside a control, use Space for play or pause, the arrow keys to step by 0.1 seconds, C for the camera and R for replay. The loop button repeats one approach. Playback pauses initially for reduced-motion settings.

The character and landscape are original. The gait uses distance traveled, planted feet and a two-segment leg solver. The viewer builds a rolling meadow around relative sample heights. It illustrates timing and steering. It cannot reproduce the RIFT engine's gait, collision handling, body yaw or terrain.

## Verification

Run `python -B -m unittest discover -s tests -p test_ia_motion_preview.py` for data and timing checks without Node. The builder refuses an unsuccessful simulation or an unpaired key. Private gameplay recordings, terrain data and game assets stay outside the source bundle. For the movement and release rules see [Live Adventures](../../docs/LIVE_ADVENTURES.md#checking-continuous-movement).
