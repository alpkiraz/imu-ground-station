from gcs.hello import HISTORY, HelloWindow


def test_timer_adds_points_and_keeps_history(qtbot):
    w = HelloWindow()
    qtbot.addWidget(w)
    for _ in range(HISTORY + 50):
        w.tick()
    assert len(w.xs) == HISTORY
    assert w.label.text().startswith("t = ")


def test_timer_runs_by_itself(qtbot):
    w = HelloWindow()
    qtbot.addWidget(w)
    qtbot.waitUntil(lambda: len(w.xs) >= 5, timeout=2000)
