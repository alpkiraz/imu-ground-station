"""The main window, driven by the simulated IMU."""
import pytest

from gcs.main_window import HISTORY, SIM_SOURCE, MainWindow
from gcs.reader import SimStream
from gcs.sim import MEASURED_GYRO_BIAS_DPS, SimulatedImu


@pytest.fixture
def window(qtbot):
    made = []

    def make(sim_factory):
        w = MainWindow(sim_factory=sim_factory)
        qtbot.addWidget(w)
        made.append(w)
        return w

    yield make
    for w in made:
        w.close()
        assert w.reader is None


def connect_sim(w):
    w.source_box.setCurrentText(SIM_SOURCE)
    w.connect_btn.click()


def test_plots_fill_and_link_is_ok(qtbot, window):
    w = window(lambda: SimStream(SimulatedImu(seed=1), speed=4.0))
    connect_sim(w)
    qtbot.waitUntil(lambda: len(w.t) >= 400, timeout=5000)
    qtbot.waitUntil(lambda: "OK" in w.state_label.text(), timeout=2000)
    x, y = w.roll_curve.getData()
    assert len(x) > 300 and x[-1] == 0.0 and x[0] < -3.0     # newest sample at 0 s
    assert max(abs(v) for v in y) > 20                         # the simulated roll swings ±30°
    assert w.connect_btn.text() == "Kes"


def test_buffers_keep_only_the_last_ten_seconds(qtbot, window):
    w = window(lambda: SimStream(SimulatedImu(seed=1), speed=20.0))
    connect_sim(w)
    qtbot.waitUntil(lambda: w.imu_count > HISTORY + 200, timeout=8000)
    assert len(w.t) == HISTORY
    assert len(w.gyro[2]) == HISTORY


def test_disconnect_stops_the_thread(qtbot, window):
    w = window(lambda: SimStream(SimulatedImu(seed=1)))
    connect_sim(w)
    qtbot.waitUntil(lambda: w.imu_count > 10, timeout=3000)
    reader = w.reader
    w.connect_btn.click()
    assert w.reader is None and not reader.isRunning()
    assert w.connect_btn.text() == "Baglan"


def test_calibration_measures_the_gyro_bias(qtbot, window):
    w = window(lambda: SimStream(SimulatedImu(seed=1, moving=False), speed=4.0))
    connect_sim(w)
    qtbot.waitUntil(lambda: w.imu_count > 10, timeout=3000)
    w.calib_btn.click()
    qtbot.waitUntil(lambda: w.filter.gyro_bias != (0.0, 0.0, 0.0), timeout=5000)
    for got, true in zip(w.filter.gyro_bias, MEASURED_GYRO_BIAS_DPS):
        assert got == pytest.approx(true, abs=0.05)


def test_redraw_is_fast(qtbot, window):
    w = window(lambda: SimStream(SimulatedImu(seed=1), speed=20.0))
    connect_sim(w)
    qtbot.waitUntil(lambda: len(w.t) == HISTORY, timeout=8000)
    w.refresh()
    assert w.plot_ms < 33       # one redraw must fit in one refresh period
