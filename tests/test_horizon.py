"""Render the horizon into an image and check the colours where they must be."""
import pytest
from PyQt6.QtGui import QColor

from gcs.horizon import GROUND, SKY, AttitudeIndicator

SIZE = 200


@pytest.fixture
def horizon(qtbot):
    h = AttitudeIndicator()
    qtbot.addWidget(h)
    h.resize(SIZE, SIZE)
    return h


def colour_at(h, x, y):
    return QColor(h.grab().toImage().pixel(x, y)).name()


def test_level_sky_on_top_ground_below(horizon):
    horizon.set_attitude(0, 0)
    assert colour_at(horizon, SIZE // 2, 30) == SKY.name()
    assert colour_at(horizon, SIZE // 2, SIZE - 30) == GROUND.name()


def test_nose_up_moves_the_horizon_down(horizon):
    horizon.set_attitude(0, 10)          # 10° of 40° visible = a quarter of the height
    assert colour_at(horizon, 20, SIZE // 2 + 30) == SKY.name()
    assert colour_at(horizon, 20, SIZE // 2 + 70) == GROUND.name()


def test_nose_down_moves_the_horizon_up(horizon):
    horizon.set_attitude(0, -10)
    assert colour_at(horizon, 20, SIZE // 2 - 30) == GROUND.name()


def test_roll_right_puts_the_sky_on_the_left(horizon):
    horizon.set_attitude(90, 0)
    assert colour_at(horizon, 30, SIZE // 2 + 40) == SKY.name()
    assert colour_at(horizon, SIZE - 30, SIZE // 2 + 40) == GROUND.name()


def test_roll_left_puts_the_sky_on_the_right(horizon):
    horizon.set_attitude(-90, 0)
    assert colour_at(horizon, SIZE - 30, SIZE // 2 + 40) == SKY.name()


def test_set_attitude_schedules_a_repaint(qtbot):
    class Counting(AttitudeIndicator):
        paints = 0

        def paintEvent(self, event):
            Counting.paints += 1
            super().paintEvent(event)

    h = Counting()
    qtbot.addWidget(h)
    h.resize(SIZE, SIZE)
    h.show()
    qtbot.waitExposed(h)
    qtbot.wait(200)              # let the first paints finish
    before = Counting.paints
    h.set_attitude(15, 5)
    qtbot.waitUntil(lambda: Counting.paints > before, timeout=1000)
