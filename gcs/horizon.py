"""Step 5: an artificial horizon (attitude indicator), drawn with QPainter.

The sky/ground picture moves, the small aircraft symbol in the middle stays
fixed, exactly like the instrument in a cockpit:

  * roll right  -> the horizon tilts the other way (rotates counter-clockwise)
  * pitch up    -> the horizon moves down

Qt's y axis points DOWN and its rotate() turns CLOCKWISE for positive angles,
so both signs below are chosen with that in mind.
"""
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import QSizePolicy, QWidget

SKY = QColor("#3a7bd5")
GROUND = QColor("#8b5a2b")
LINE = QColor("white")
SYMBOL = QColor("#ffcc00")


class AttitudeIndicator(QWidget):
    def __init__(self, parent=None, deg_visible: float = 40.0):
        super().__init__(parent)
        self.roll = 0.0
        self.pitch = 0.0
        self.deg_visible = deg_visible      # pitch range shown from top to bottom edge
        self.setMinimumSize(220, 220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_attitude(self, roll_deg: float, pitch_deg: float) -> None:
        self.roll = roll_deg
        self.pitch = pitch_deg
        # Never call paintEvent yourself: update() asks Qt to repaint at the
        # next chance, and several calls in a row are merged into one repaint.
        self.update()                                                # BOŞLUK 5

    def px_per_deg(self) -> float:
        return self.height() / self.deg_visible

    def paintEvent(self, event) -> None:
        w, h = self.width(), self.height()
        ppd = self.px_per_deg()
        big = 4 * max(w, h)            # sky and ground must cover the widget at any angle

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # --- the moving part: sky, ground, horizon line, pitch ladder --------
        p.save()
        p.translate(w/2 , h/2)                                        # BOŞLUK 1
        p.rotate(-1 * self.roll)                                             # BOŞLUK 2
        p.translate(0, self.pitch * ppd)                                 # BOŞLUK 3
        p.fillRect(QRectF(-big, -big, 2 * big, big), SKY)       # above y = 0
        p.fillRect(QRectF(-big, 0, 2 * big, big), GROUND)        # below y = 0
        p.setPen(QPen(LINE, 2))
        p.drawLine(QPointF(-big, 0), QPointF(big, 0))

        p.setFont(QFont("Segoe UI", 8))
        for deg in range(-90, 91, 10):
            if deg == 0:
                continue
            y = -deg * ppd           # +10° (nose up) is ABOVE the horizon: negative y  # BOŞLUK 4
            half = w * (0.12 if deg % 20 else 0.2)
            p.drawLine(QPointF(-half, y), QPointF(half, y))
            p.drawText(QPointF(half + 4, y + 4), f"{deg}")
        p.restore()

        # --- the fixed part: aircraft symbol and centre dot -------------------
        p.setPen(QPen(SYMBOL, 4, cap=Qt.PenCapStyle.RoundCap))
        cx, cy = w / 2, h / 2
        wing = w * 0.18
        p.drawLine(QPointF(cx - 2.2 * wing, cy), QPointF(cx - wing, cy))
        p.drawLine(QPointF(cx + wing, cy), QPointF(cx + 2.2 * wing, cy))
        p.drawPolyline(QPolygonF([QPointF(cx - wing, cy), QPointF(cx - wing / 2, cy + wing / 3),
                                  QPointF(cx, cy), QPointF(cx + wing / 2, cy + wing / 3),
                                  QPointF(cx + wing, cy)]))
        p.setBrush(SYMBOL)
        p.drawEllipse(QPointF(cx, cy), 3, 3)

        # --- numbers ------------------------------------------------------------
        p.setPen(LINE)
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        p.drawText(QRectF(6, 4, w - 12, 20), Qt.AlignmentFlag.AlignLeft,
                   f"Roll {self.roll:+.1f}")
        p.drawText(QRectF(6, 4, w - 12, 20), Qt.AlignmentFlag.AlignRight,
                   f"Pitch {self.pitch:+.1f}")
        p.end()
