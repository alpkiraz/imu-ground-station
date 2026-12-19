"""Step 1: a first Qt window with a live plot.

A QTimer fires every 33 ms (~30 times a second). Each time, we add one new
point to a sine wave and redraw the plot. This is the core pattern of every
ground station: data arrives, a timer refreshes the screen.
"""
import math
import sys

import pyqtgraph as pg
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QLabel, QMainWindow, QVBoxLayout, QWidget

REFRESH_MS = 33          # screen refresh period (~30 FPS)
HISTORY = 300            # how many points the plot keeps


class HelloWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Yer istasyonu - merhaba")

        self.label = QLabel("t = 0.0 s")
        self.plot = pg.PlotWidget(title="Deneme sinyali")
        self.curve = self.plot.plot(pen="y")

        layout = QVBoxLayout()
        layout.addWidget(self.label)
        layout.addWidget(self.plot)
        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

        self.t = 0.0
        self.xs: list[float] = []
        self.ys: list[float] = []

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)      # BOŞLUK 1: zamanlayıcı her tetiklendiğinde hangi metot çalışsın?
        self.timer.start(REFRESH_MS)               # BOŞLUK 2: kaç ms'de bir?

    def tick(self):
        self.t += REFRESH_MS / 1000
        self.xs.append(self.t)
        self.ys.append(2 * math.pi * 0.5 * self.t)   # BOŞLUK 3: 0.5 Hz sinüs
        self.xs = self.xs[-HISTORY:]               # BOŞLUK 4: sadece son HISTORY noktayı tut
        self.ys = self.ys[-HISTORY:]
        self.curve.setData(self.xs, self.ys)
        self.label.setText(f"t = {self.t:.1f} s")


def main():
    app = QApplication(sys.argv)
    w = HelloWindow()
    w.resize(800, 500)
    w.show()
    sys.exit(app.exec)       # BOŞLUK 5: olay döngüsünü başlat


if __name__ == "__main__":
    main()
