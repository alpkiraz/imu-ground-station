"""Step 4: the ground station's main window.

    python -m gcs.main_window

Data arrives at 100 Hz, but the screen is redrawn only ~30 times a second.
Redrawing on every sample would waste CPU on frames nobody can see, so the
samples go into buffers as they arrive and a timer draws the buffers.
"""
import sys
import time
from collections import deque
from datetime import datetime
from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (QApplication, QComboBox, QFileDialog, QGridLayout, QGroupBox,
                             QHBoxLayout, QLabel, QMainWindow, QPushButton, QVBoxLayout,
                             QWidget)

from gcs.attitude import ComplementaryFilter
from gcs.horizon import AttitudeIndicator
from gcs.link import LinkMonitor, LinkState, errors_between
from gcs.protocol import MSG_IMU, ParserStats, unpack_imu
from gcs.reader import ReaderThread, SerialStream, SimStream
from gcs.recording import Recorder, ReplayStream, export_csv

SIM_SOURCE = "Simulasyon"
REPLAY_SOURCE = "Kayit dosyasi..."
RECORDINGS_DIR = Path("recordings")
HISTORY_S = 10                 # seconds shown on the plots
HISTORY = HISTORY_S * 100      # samples kept (100 Hz)
PLOT_MS = 33                   # plot refresh period (~30 FPS)
CALIB_SAMPLES = 200            # 2 s of still data to measure the gyro bias
AXIS_PENS = ("#e53935", "#43a047", "#1e88e5")      # x, y, z
STATE_COLORS = {LinkState.OK: "#2e7d4f", LinkState.WEAK: "#c98a1b", LinkState.LOST: "#b3261e"}


def available_sources() -> list[str]:
    try:
        from serial.tools import list_ports
        ports = [p.device for p in list_ports.comports()]
    except Exception:
        ports = []
    return [SIM_SOURCE, REPLAY_SOURCE] + ports


class MainWindow(QMainWindow):
    def __init__(self, sim_factory=SimStream):
        super().__init__()
        self.setWindowTitle("IMU Yer Istasyonu")
        self._sim_factory = sim_factory
        self.reader: ReaderThread | None = None
        self.recorder: Recorder | None = None
        self.last_recording: Path | None = None

        # --- data -----------------------------------------------------------
        self.t: deque[float] = deque(maxlen=HISTORY)
        self.accel = [deque(maxlen=HISTORY) for _ in range(3)]
        self.gyro = [deque(maxlen=HISTORY) for _ in range(3)]
        self.roll: deque[float] = deque(maxlen=HISTORY)
        self.pitch: deque[float] = deque(maxlen=HISTORY)
        self.filter = ComplementaryFilter()
        self.link = LinkMonitor()
        self.stats = ParserStats()
        self.imu_count = 0
        self._calib: list[tuple[float, float, float]] | None = None
        self.plot_ms = 0.0     # how long the last redraw took

        # --- widgets --------------------------------------------------------
        self.source_box = QComboBox()
        self.source_box.addItems(available_sources())
        self.connect_btn = QPushButton("Baglan")
        self.connect_btn.clicked.connect(self.toggle_connection)
        self.calib_btn = QPushButton("Kalibre et (2 s sabit tut)")
        self.calib_btn.clicked.connect(self.start_calibration)
        self.record_btn = QPushButton("Kaydi baslat")
        self.record_btn.setEnabled(False)
        self.record_btn.clicked.connect(self.toggle_recording)
        self.csv_btn = QPushButton("Son kaydi CSV'ye aktar")
        self.csv_btn.setEnabled(False)
        self.csv_btn.clicked.connect(self.export_last_recording)

        top = QHBoxLayout()
        top.addWidget(QLabel("Kaynak:"))
        top.addWidget(self.source_box)
        top.addWidget(self.connect_btn)
        top.addWidget(self.calib_btn)
        top.addWidget(self.record_btn)
        top.addWidget(self.csv_btn)
        top.addStretch()

        pg.setConfigOptions(antialias=True)
        self.plots = pg.GraphicsLayoutWidget()
        self.accel_plot = self._make_plot(0, "Ivme", "g")
        self.gyro_plot = self._make_plot(1, "Jiroskop", "deg/s")
        self.angle_plot = self._make_plot(2, "Aci", "deg")
        self.accel_curves = [self.accel_plot.plot(pen=p, name=n) for p, n in zip(AXIS_PENS, "xyz")]
        self.gyro_curves = [self.gyro_plot.plot(pen=p, name=n) for p, n in zip(AXIS_PENS, "xyz")]
        self.roll_curve = self.angle_plot.plot(pen=AXIS_PENS[0], name="roll")
        self.pitch_curve = self.angle_plot.plot(pen=AXIS_PENS[1], name="pitch")

        self.state_label = QLabel()
        self.state_label.setMinimumWidth(180)
        self.info = {k: QLabel("-") for k in
                     ("rate", "imu", "crc", "lost", "discarded", "roll", "pitch", "bias", "draw")}
        names = {"rate": "Hiz", "imu": "IMU paketi", "crc": "CRC hatasi", "lost": "Kayip paket",
                 "discarded": "Atilan bayt", "roll": "Roll", "pitch": "Pitch",
                 "bias": "Jiroskop bias", "draw": "Cizim suresi"}
        grid = QGridLayout()
        grid.addWidget(self.state_label, 0, 0, 1, 2)
        for row, key in enumerate(self.info, start=1):
            grid.addWidget(QLabel(names[key]), row, 0)
            grid.addWidget(self.info[key], row, 1)
        panel = QGroupBox("Baglanti ve durum")
        panel.setLayout(grid)
        self.horizon = AttitudeIndicator()
        self.side = QVBoxLayout()
        self.side.addWidget(self.horizon, stretch=1)
        self.side.addWidget(panel)
        self.side.addStretch()

        body = QHBoxLayout()
        body.addWidget(self.plots, stretch=3)
        body.addLayout(self.side, stretch=1)
        root = QVBoxLayout()
        root.addLayout(top)
        root.addLayout(body)
        central = QWidget()
        central.setLayout(root)
        self.setCentralWidget(central)

        # --- timers ---------------------------------------------------------
        self.plot_timer = QTimer(self)
        self.plot_timer.timeout.connect(self.refresh)
        self.plot_timer.start(PLOT_MS)                                     # BOŞLUK 1
        self.refresh()

    def _make_plot(self, row: int, title: str, unit: str):
        p = self.plots.addPlot(row=row, col=0, title=title)
        p.setLabel("left", unit)
        p.setLabel("bottom", "zaman", "s")
        p.showGrid(x=True, y=True, alpha=0.3)
        p.setXRange(-HISTORY_S, 0)
        p.addLegend(offset=(5, 5))
        return p

    # --- connection ---------------------------------------------------------
    def toggle_connection(self) -> None:
        if self.reader is not None:
            self.disconnect_source()
            return
        source = self.source_box.currentText()
        if source == SIM_SOURCE:
            opener = self._sim_factory
        elif source == REPLAY_SOURCE:
            path, _ = QFileDialog.getOpenFileName(self, "Kayit sec", str(RECORDINGS_DIR),
                                                  "Kayit (*.bin)")
            if not path:
                return
            self.open_replay(path)
            return
        else:
            opener = lambda: SerialStream(source)
        self.start_reader(opener)

    def open_replay(self, path: str | Path, speed: float = 1.0) -> None:
        self.source_box.setCurrentText(REPLAY_SOURCE)
        self.start_reader(lambda: ReplayStream(path, speed))
        self.record_btn.setEnabled(False)     # re-recording a recording makes no sense

    def start_reader(self, opener) -> None:
        self.clear_data()
        self.reader = ReaderThread(opener)
        self.reader.received.connect(self.on_received)
        self.reader.failed.connect(self.on_failed)
        self.reader.start()
        self.connect_btn.setText("Kes")
        self.source_box.setEnabled(False)
        self.record_btn.setEnabled(True)

    def disconnect_source(self) -> None:
        self.stop_recording()
        if self.reader is not None:
            self.reader.stop()
            self.reader = None
        self.record_btn.setEnabled(False)
        self.connect_btn.setText("Baglan")
        self.source_box.setEnabled(True)

    def on_failed(self, message: str) -> None:
        self.disconnect_source()
        self.statusBar().showMessage(message, 10_000)

    def clear_data(self) -> None:
        for buf in (self.t, self.roll, self.pitch, *self.accel, *self.gyro):
            buf.clear()
        self.filter.reset()
        self.link = LinkMonitor()
        self.stats = ParserStats()
        self.imu_count = 0

    # --- data in (100 Hz, from the reader thread via a signal) --------------
    def on_received(self, frames, stats) -> None:
        if self.recorder is not None:
            self.recorder.write(frames)
        good = 0
        for f in frames:
            if f.type != MSG_IMU:
                continue
            s = unpack_imu(f.payload)
            t = s.t_us / 1e6
            if self.t and t < self.t[-1]:
                # Time went backwards: the board was reset. Start the plots again.
                for buf in (self.t, self.roll, self.pitch, *self.accel, *self.gyro):
                    buf.clear()
            roll, pitch = self.filter.update(s)
            self.t.append(t)
            for i in range(3):
                self.accel[i].append(s.accel_g[i])
                self.gyro[i].append(s.gyro_dps[i])                         # BOŞLUK 2
            self.roll.append(roll)
            self.pitch.append(pitch)
            if self._calib is not None:
                self._calib.append(s.gyro_dps)
                if len(self._calib) >= CALIB_SAMPLES:
                    self.finish_calibration()
            good += 1
        self.imu_count += good
        self.link.record(time.monotonic(), good, errors_between(self.stats, stats))
        self.stats = stats

    # --- recording ------------------------------------------------------------
    def toggle_recording(self) -> None:
        if self.recorder is None:
            name = datetime.now().strftime("%Y-%m-%d_%H%M%S") + ".bin"
            self.recorder = Recorder(RECORDINGS_DIR / name)
            self.record_btn.setText("Kaydi durdur")
            self.statusBar().showMessage(f"Kaydediliyor: {self.recorder.path}")
        else:
            self.stop_recording()

    def stop_recording(self) -> None:
        if self.recorder is None:
            return
        self.recorder.close()
        self.last_recording = self.recorder.path
        self.statusBar().showMessage(
            f"Kayit kapandi: {self.recorder.path} ({self.recorder.frames} paket)", 10_000)
        self.recorder = None
        self.record_btn.setText("Kaydi baslat")
        self.csv_btn.setEnabled(True)

    def export_last_recording(self) -> None:
        if self.last_recording is None:
            return
        path = export_csv(self.last_recording, gyro_bias=self.filter.gyro_bias)
        self.statusBar().showMessage(f"CSV yazildi: {path}", 10_000)

    # --- gyro bias calibration ----------------------------------------------
    def start_calibration(self) -> None:
        self._calib = []
        self.statusBar().showMessage("Kalibrasyon: sensoru 2 saniye sabit tut...")

    def finish_calibration(self) -> None:
        samples, self._calib = self._calib, None
        # The bias is the average gyro reading while the sensor is still.
        self.filter.gyro_bias = tuple(sum(axis) / len(axis) for axis in zip(*samples))   # BOŞLUK 3
        self.statusBar().showMessage("Kalibrasyon tamam.", 5000)

    # --- screen out (~30 Hz, from the timer) --------------------------------
    def refresh(self) -> None:
        start = time.perf_counter()
        now = time.monotonic()
        if self.t:
            # Show time relative to the newest sample: the right edge is "now" (0 s).
            x = np.array(self.t) - self.t[-1]                              # BOŞLUK 4
            for i in range(3):
                self.accel_curves[i].setData(x, np.array(self.accel[i]))
                self.gyro_curves[i].setData(x, np.array(self.gyro[i]))
            self.roll_curve.setData(x, np.array(self.roll))
            self.pitch_curve.setData(x, np.array(self.pitch))

        state = self.link.state(now) if self.reader is not None else LinkState.LOST
        text = state.value if self.reader is not None else "BAGLI DEGIL"
        self.state_label.setText(f"Durum: {text}")
        self.state_label.setStyleSheet(
            f"color: white; background: {STATE_COLORS[state]}; padding: 6px; font-weight: 600;")
        self.info["rate"].setText(f"{self.link.rate_hz(now):.0f} Hz")
        self.info["imu"].setText(str(self.imu_count))
        self.info["crc"].setText(str(self.stats.crc_errors))
        self.info["lost"].setText(str(self.stats.lost_frames))
        self.info["discarded"].setText(str(self.stats.discarded_bytes))
        if self.roll:
            self.info["roll"].setText(f"{self.roll[-1]:+.1f} deg")
            self.info["pitch"].setText(f"{self.pitch[-1]:+.1f} deg")
            self.horizon.set_attitude(self.roll[-1], self.pitch[-1])
        bx, by, bz = self.filter.gyro_bias
        self.info["bias"].setText(f"{bx:+.2f} {by:+.2f} {bz:+.2f}")
        self.plot_ms = (time.perf_counter() - start) * 1000
        self.info["draw"].setText(f"{self.plot_ms:.1f} ms")

    def closeEvent(self, event) -> None:
        self.disconnect_source()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    w = MainWindow()
    w.resize(1200, 750)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
