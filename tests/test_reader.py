"""The reader thread delivers frames to the main thread and stops cleanly."""
import threading

from gcs.monitor import MonitorWindow
from gcs.protocol import MSG_IMU
from gcs.reader import ReaderThread, SimStream
from gcs.sim import SimulatedImu


def test_frames_arrive_on_the_main_thread(qtbot):
    got, threads = [], set()

    def on_received(frames, stats):
        got.extend(f for f in frames if f.type == MSG_IMU)
        threads.add(threading.get_ident())

    reader = ReaderThread(lambda: SimStream(speed=5.0))
    reader.received.connect(on_received)
    reader.start()
    try:
        qtbot.waitUntil(lambda: len(got) >= 200, timeout=5000)
    finally:
        reader.stop()
    assert not reader.isRunning()
    assert threads == {threading.get_ident()}     # the slot ran on the GUI thread


def test_a_stream_that_fails_is_reported(qtbot):
    class Broken:
        def read(self, n):
            raise OSError("cable pulled")

        def close(self):
            pass

    reader = ReaderThread(Broken)
    with qtbot.waitSignal(reader.failed, timeout=2000) as sig:
        reader.start()
    reader.stop()
    assert "cable pulled" in sig.args[0]


def test_a_port_that_cannot_open_is_reported(qtbot):
    def cannot_open():
        raise OSError("COM9 not found")

    reader = ReaderThread(cannot_open)
    with qtbot.waitSignal(reader.failed, timeout=2000) as sig:
        reader.start()
    reader.stop()
    assert "COM9" in sig.args[0]


def test_monitor_window_shows_ok_with_the_simulator(qtbot):
    w = MonitorWindow(lambda: SimStream(SimulatedImu(seed=1)))
    qtbot.addWidget(w)
    try:
        qtbot.waitUntil(lambda: w.imu_count > 150, timeout=5000)   # 1.5 s of data
        qtbot.waitUntil(lambda: "OK" in w.state_label.text(), timeout=1000)
        assert "Hz" in w.counts_label.text()
    finally:
        w.close()
    assert not w.reader.isRunning()
