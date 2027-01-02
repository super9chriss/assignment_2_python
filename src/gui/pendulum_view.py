import math
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QWidget


class PendulumWidget(QWidget):
    """Custom PyQt6 widget voor het real-time tekenen van de slingerhoek theta (in graden)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._angle_deg: float = 0.0
        self.setMinimumSize(240, 240)

    @property
    def angle_deg(self) -> float:
        return self._angle_deg

    def set_angle(self, angle_deg: float) -> None:
        self._angle_deg = float(angle_deg)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = float(self.width())
        h = float(self.height())

        painter.fillRect(self.rect(), QColor("#191b1f"))

        pivot_x = w * 0.5
        pivot_y = h * 0.16
        rod_len = min(w, h) * 0.62
        bob_radius = max(10.0, min(w, h) * 0.055)

        # Verticale referentielijn (0 graden)
        painter.setPen(QPen(QColor("#3a404a"), 1.5, Qt.PenStyle.DashLine))
        painter.drawLine(
            QPointF(pivot_x, pivot_y),
            QPointF(pivot_x, pivot_y + rod_len + bob_radius + 8.0),
        )

        # Hoekberekening (0 deg = recht omlaag, positieve hoek naar rechts)
        theta_rad = math.radians(self._angle_deg)
        bob_x = pivot_x + rod_len * math.sin(theta_rad)
        bob_y = pivot_y + rod_len * math.cos(theta_rad)

        # Slingerarm
        painter.setPen(QPen(QColor("#99b12f"), 3.0))
        painter.drawLine(QPointF(pivot_x, pivot_y), QPointF(bob_x, bob_y))

        # Draaipunt
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#88c0d0")))
        painter.drawEllipse(QPointF(pivot_x, pivot_y), 6.0, 6.0)

        # Gewicht (bob)
        painter.setBrush(QBrush(QColor("#ebcb8b")))
        painter.setPen(QPen(QColor("#eceff4"), 1.5))
        painter.drawEllipse(QPointF(bob_x, bob_y), bob_radius, bob_radius)

        # Uitlezing linksonder
        painter.setPen(QColor("#eceff4"))
        painter.setFont(QFont("Sans Serif", 11, QFont.Weight.Bold))
        painter.drawText(12, int(h) - 12, f"θ = {self._angle_deg:+.2f}°")
