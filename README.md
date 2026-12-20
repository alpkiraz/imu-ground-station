# imu-ground-station

A desktop ground station for the 100 Hz IMU telemetry link from
[esp32-imu-telemetry](https://github.com/alpkiraz/esp32-imu-telemetry).
It shows the live sensor data, the attitude on an artificial horizon and the
health of the link. It can record a session, replay it and export it to CSV.

Built with PyQt6 and pyqtgraph. A simulated IMU with a known motion lets the
whole application run and be tested without the board.

![Ground station replaying a recording from the real sensor](docs/screenshot.png)

*Replaying a recording from the real sensor: the board's nose is lowered from +35° to −29°.*

## Results

| What | Result |
|---|---|
| Live link with the ESP32 | ~100 Hz, link state OK |
| Recorded session (real sensor, 51.3 s) | 5,131 samples, 0 CRC errors, 0 lost frames; replays at 99 Hz |
| Gyro bias from the "Calibrate" button | (−1.6, +1.1, +0.1) °/s, matching the (−1.65, +1.09, +0.09) °/s measured separately in the telemetry project |
| Filter vs. true attitude (simulated sensor with the measured noise and bias) | roll RMSE 0.81° without bias correction, 0.08° with it |
| Redraw of 3 plots (10 s × 100 Hz) + horizon + panel, on my laptop | median 1.8 ms, 95th percentile 2.1 ms, max 2.7 ms per redraw over 677 redraws (budget 33 ms) |
| Board reset (EN) while connected | link goes WEAK/LOST, plots restart, stream resumes by itself |
| USB cable pulled while connected | disconnect reported in the status bar, no crash |

The recorded session followed a fixed sequence, and the exported CSV shows it:

| Time | Motion | Roll | Pitch |
|---|---|---|---|
| 6–12 s | rolled right | +33° … +37° | ≈ 0° |
| 15–21 s | rolled left | −40° … −42° | ≈ 0° |
| 27–33 s | nose up | ≈ 0° | +28° … +35° |
| 36–42 s | nose down | ≈ 0° | −29° … −30° |
| 42–48 s | shaken by hand | ±20° | ±23° (gyro peaks at 120 °/s) |

## Architecture

```
 SerialStream (ESP32)  ┐
 SimStream (simulator) ├─ read() ─> ReaderThread ──signal: frames, stats──> MainWindow
 ReplayStream (.bin)   ┘            StreamParser                             │
                                    (background thread)                      ├─ ComplementaryFilter -> roll, pitch
                                                                             ├─ LinkMonitor -> OK / WEAK / LOST
                                                                             ├─ Recorder -> recordings/*.bin
                                                                             └─ buffers ──QTimer 30 Hz──> plots, horizon, panel
```

- **One interface, three sources.** The board, the simulator and a recording
  all provide `read()` and `close()`, so the rest of the application does not
  know which one it is reading.
- **Reading never blocks the window.** A `QThread` reads and parses the stream
  and sends finished frames to the window with a Qt signal. Qt queues signals
  sent from another thread onto the window's event loop, so the window's code
  always runs on the main thread and needs no locks. The thread stops on
  request and closes the port itself.
- **Data rate and draw rate are separate.** Samples arrive at 100 Hz and only
  go into fixed-size buffers (`deque(maxlen=1000)`). A 33 ms timer redraws the
  buffers, so the screen is updated about 30 times a second.
- **Time comes from the sensor.** The filter's time step and the plots' time
  axis use the ESP32's own timestamps, not the PC clock, because USB delivers
  samples in batches. The 32-bit microsecond counter's wrap is handled.
- **Recordings use the wire format.** Frames are written after the parser has
  checked them, in the same format the ESP32 sends. Reading a recording uses
  the same parser, and replay goes through the same reader thread. Playback
  time comes from the sample timestamps; a jump back (a board reset during the
  recording) is played as one sample period.

## Features

- Source list: simulator, recording file, or any serial port found.
- Live plots of acceleration, angular rate and roll/pitch (last 10 s).
- Artificial horizon drawn with `QPainter`: the coordinate system is moved to
  the centre, rotated by −roll and shifted by pitch, then the same sky/ground
  picture is drawn every time.
- Link panel: state, rate, CRC errors, lost frames, discarded bytes, draw time.
- Gyro bias calibration: hold the sensor still for 2 s (200 samples) and the
  average reading is subtracted from then on.
- Record, replay at the recorded speed, and export to CSV
  (`t_s, ax_g, ay_g, az_g, gx_dps, gy_dps, gz_dps, roll_deg, pitch_deg`).

## Tests

66 pytest tests, run by GitHub Actions on every push (Linux, Qt offscreen):

- protocol and stream parser (copied from the telemetry project, with its tests);
- simulator: clean, corrupted and lossy streams;
- filter against the simulator's true attitude, timestamp wrap, restart after a gap;
- link monitor states;
- reader thread: slots run on the GUI thread, failures are reported, it stops cleanly;
- artificial horizon: rendered to an image, the pixel colours checked for pitch and roll in both directions;
- main window with the simulator: plots fill, buffers stay at 10 s, calibration finds the bias, redraw fits in 33 ms;
- record → replay → CSV, including a reset inside the recording.

## Run

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt     # Linux/macOS: .venv/bin/pip
.venv/Scripts/python -m pytest
.venv/Scripts/python -m gcs.main_window           # choose a source, then "Baglan"

# CSV from a recording without opening the window
.venv/Scripts/python -m gcs.recording export recordings/<file>.bin
```

The ESP32 side, wiring and frame format are described in
[esp32-imu-telemetry](https://github.com/alpkiraz/esp32-imu-telemetry).

## Limitations

- **Roll and pitch only.** The sensor has no magnetometer, so heading (yaw)
  cannot be observed; the horizon shows no heading.
- **Complementary filter.** It uses the small-angle shortcut (gyro x for roll,
  gyro y for pitch). The Kalman filter from my
  [IMU attitude estimation](https://github.com/alpkiraz/imu-attitude-estimation)
  project is not ported here.
- **Fixed link thresholds.** WEAK below 90 % of 100 Hz or after any error in the
  last second, LOST after 1 s of silence; not configurable from the window.
- **Replay has no pause or seek.** It plays from the start to the end.
- **Tested with hardware on Windows only.** CI runs the tests on Linux with Qt's
  offscreen platform.
- The interface text is Turkish without special characters (e.g. "Baglan",
  "Kayit"), kept ASCII on purpose to avoid encoding problems.
- Recordings are not committed (`recordings/` is in `.gitignore`).
