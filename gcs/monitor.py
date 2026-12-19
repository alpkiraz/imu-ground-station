"""Step 3: a small window that shows the link live.

    python -m gcs.monitor            simulated IMU
    python -m gcs.monitor COM3       the real board
"""
import sys
import time

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QLabel, QMainWindow, QVBoxLayout, QWidget

from gcs.attitude import ComplementaryFilter
from gcs.link import LinkMonitor, LinkState, errors_between
from gcs.protocol import MSG_IMU, ParserStats, unpack_imu
from gcs.reader import ReaderThread, SerialStream, SimStream

STATE_COLORS = {LinkState.OK: "#2e7d4f", LinkState.WEAK: "#c98a1b", LinkState.LOST: "#b3261e"}


class MonitorWindow(QMainWindow):
    def __init__(self, open_stream):
        super().__init__()
        self.setWindowTitle("Yer istasyonu - baglanti")
        self.state_label = QLabel()
        self.counts_label = QLabel()
        self.angle_label = QLabel()
        layout = QVBoxLayout()
        for w in (self.state_label, self.counts_label, self.angle_label):
            layout.addWidget(w)
        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

        self.link = LinkMonitor()
        self.filter = ComplementaryFilter()
        self.stats = ParserStats()
        self.imu_count = 0
        self.roll = self.pitch = 0.0

        self.reader = ReaderThread(open_stream)
        self.reader.received.connect(self.on_received)                    # BOŞLUK 5
        self.reader.failed.connect(self.on_failed)
        self.reader.start()

        # The link state must also change when NOTHING arrives, so a timer
        # refreshes the screen whether or not frames came in.
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(100)
        self.refresh()

    def on_received(self, frames, stats) -> None:
        good = 0
        for f in frames:
            if f.type == MSG_IMU:
                good += 1
                self.roll, self.pitch = self.filter.update(unpack_imu(f.payload))
        self.imu_count += good
        self.link.record(time.monotonic(), good, errors_between(self.stats, stats))
        self.stats = stats

    def on_failed(self, message: str) -> None:
        self.counts_label.setText(message)

    def refresh(self) -> None:
        now = time.monotonic()
        state = self.link.state(now)
        self.state_label.setText(f"Durum: {state.value}")
        self.state_label.setStyleSheet(
            f"color: white; background: {STATE_COLORS[state]}; padding: 6px; font-weight: 600;")
        self.counts_label.setText(
            f"IMU paketi {self.imu_count} | {self.link.rate_hz(now):.0f} Hz | "
            f"CRC hatasi {self.stats.crc_errors} | kayip {self.stats.lost_frames}")
        self.angle_label.setText(f"Roll {self.roll:+6.1f} deg   Pitch {self.pitch:+6.1f} deg")

    def closeEvent(self, event) -> None:
        self.reader.stop()    # never leave a thread running after the window closes
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    if len(sys.argv) > 1:
        port = sys.argv[1]
        w = MonitorWindow(lambda: SerialStream(port))
    else:
        w = MonitorWindow(SimStream)
    w.resize(480, 160)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
