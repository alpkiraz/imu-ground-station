"""Reads the telemetry stream in a background thread.

Reading the serial port blocks (it waits for bytes). If the window did that
itself, it would freeze. So a QThread does the reading and parsing, and hands
the finished frames to the window with a Qt signal. Qt delivers a signal sent
from another thread through the window's event loop, so the window's code
always runs on the main thread and never touches half-finished data.
"""
import copy
import time

from PyQt6.QtCore import QThread, pyqtSignal

from gcs.protocol import StreamParser
from gcs.sim import SimulatedImu

READ_SIZE = 4096


class SerialStream:
    """The real board on a serial port."""

    def __init__(self, port: str, baud: int = 115200):
        import serial   # imported here so the simulator works without pyserial
        self._ser = serial.Serial()
        self._ser.port = port
        self._ser.baudrate = baud
        self._ser.timeout = 0.05      # read() returns after 50 ms even if nothing came
        self._ser.dtr = False         # opening the port must not reset the ESP32
        self._ser.rts = False
        self._ser.open()

    def read(self, n: int) -> bytes:
        return self._ser.read(n)

    def close(self) -> None:
        self._ser.close()


class SimStream:
    """The simulated IMU, paced in real time like the board."""

    def __init__(self, sim: SimulatedImu | None = None, speed: float = 1.0):
        self.sim = sim or SimulatedImu()
        self.speed = speed
        self._t0 = time.monotonic()

    def read(self, n: int) -> bytes:
        due = int((time.monotonic() - self._t0) * self.speed / self.sim.dt)
        if due <= self.sim.k:
            time.sleep(0.01)          # behave like a serial read that waited for data
            return b""
        return self.sim.read(due - self.sim.k)

    def close(self) -> None:
        pass


class ReaderThread(QThread):
    # Sent each time new frames arrive: (list of Frame, ParserStats snapshot).
    received = pyqtSignal(list, object)
    # Sent once if the stream fails (e.g. the cable is pulled).
    failed = pyqtSignal(str)

    def __init__(self, open_stream, parent=None):
        """open_stream: a function that opens and returns a stream (called in the thread)."""
        super().__init__(parent)
        self._open_stream = open_stream

    def run(self) -> None:
        try:
            stream = self._open_stream()
        except Exception as e:
            self.failed.emit(f"Baglanti acilamadi: {e}")
            return
        parser = StreamParser()
        try:
            while not self.isInterruptionRequested() :                     # BOŞLUK 1
                try:
                    data = stream.read(READ_SIZE)
                except Exception as e:
                    self.failed.emit(f"Baglanti koptu: {e}")
                    break
                if not data:
                    continue
                frames = parser.feed(data)                                # BOŞLUK 2
                # A copy, because the parser keeps changing its own stats object.
                self.received.emit(frames, copy.copy(parser.stats))       # BOŞLUK 3
        finally:
            stream.close()

    def stop(self) -> None:
        self.requestInterruption()                                        # BOŞLUK 4
        self.wait(2000)       # let run() finish and close the port
