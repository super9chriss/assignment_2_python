
"""Capstone 2: the monitor with a state machine and a window: the structure of the assignment, in small."""
import enum
import multiprocessing as mp
import sys
from collections import deque

import numpy as np
import pyqtgraph as pg
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QLabel, QMainWindow, QPushButton, QVBoxLayout, QWidget

from sensor_tools import drain
from ex4_calib import estimate_offset, is_at_rest, to_angle
from ex7_worker import ReaderWorker
from capstone_monitor import estimate_period


class Mode(enum.Enum):
    IDLE = "IDLE"
    CALIBRATING = "CALIBRATING"
    MEASURING = "MEASURING"

# ====================================================================================================
# The logic. No Qt in here: a plain class that you can test without a window.
# ====================================================================================================
class MonitorState:
    CALIBRATION_S = 1.5                          # seconds of sensor time used for the calibration
    KEEP = 1000                                  # samples kept for the plot

    def __init__(self):
        self.mode = Mode.IDLE
        self.offset = None                       # None until a calibration succeeded
        self.message = "press Calibrate"
        self.times = deque(maxlen=self.KEEP)     # seconds since the measurement started
        self.angles = deque(maxlen=self.KEEP)    # degrees
        self._calib_raws = []
        self._calib_t0 = None
        self._t0 = None

    def request(self, new_mode: Mode) -> bool:
        """Ask for a mode change. True = accepted, False = refused (nothing changes). Rules:

              IDLE        -> CALIBRATING   always
              IDLE        -> MEASURING     only when offset is not None (you calibrated before)
              CALIBRATING -> IDLE          always (cancel)
              MEASURING   -> IDLE          always (stop)
           everything else is refused, e.g. MEASURING -> CALIBRATING (stop first)."""
        # TODO 1: a dictionary (or if/elif) with the four allowed (current mode, new mode) pairs; the second one
        #         (IDLE -> MEASURING) is only allowed when self.offset is not None.
        #         Not allowed? return False without changing anything.
        allowed = {
            (Mode.IDLE, Mode.CALIBRATING): True,
            (Mode.IDLE, Mode.MEASURING): self.offset is not None,
            (Mode.CALIBRATING, Mode.IDLE): True,
            (Mode.MEASURING, Mode.IDLE): True,
        }
        if not allowed.get((self.mode, new_mode), False):
            return False
        # TODO 2: allowed: set self.mode = new_mode and return True. On the way:
        #         new mode CALIBRATING -> self._calib_raws = [] and self._calib_t0 = None, message "hold the pendulum still ..."
        #         new mode MEASURING   -> clear self.times and self.angles, self._t0 = None, message "measuring"
        #         new mode IDLE        -> message "idle"
        self.mode = new_mode
        if new_mode is Mode.CALIBRATING:
            self._calib_raws = []
            self._calib_t0 = None
            self.message = "hold the pendulum still ..."
        elif new_mode is Mode.MEASURING:
            self.times.clear()
            self.angles.clear()
            self._t0 = None
            self.message = "measuring"
        elif new_mode is Mode.IDLE:
            self.message = "idle"
        return True

    def feed(self, readings) -> None:
        """Process new Reading objects. What happens depends on the mode."""
        for r in readings:
            if self.mode is Mode.CALIBRATING:
                # TODO: remember the time of the first reading (self._calib_t0) and collect r.raw in self._calib_raws.
                #       When CALIBRATION_S seconds of sensor time have passed (r.t_ms - self._calib_t0 >= ... * 1000):
                #         at rest (is_at_rest)  -> self.offset = estimate_offset(...), message "calibrated: ..."
                #         not at rest           -> keep the old offset, message "not at rest: calibration failed, try again"
                #       and in both cases go back to Mode.IDLE.
                if self._calib_t0 is None:
                    self._calib_t0 = r.t_ms
                self._calib_raws.append(r.raw)
                if (r.t_ms - self._calib_t0) >= self.CALIBRATION_S * 1000:
                    self.request(Mode.IDLE)
                    if is_at_rest(self._calib_raws):
                        self.offset = estimate_offset(self._calib_raws)
                        self.message = f"calibrated: offset = {self.offset:.1f} counts"
                    else:
                        self.message = "not at rest: calibration failed, try again"
                    
                pass
            elif self.mode is Mode.MEASURING:
                # TODO: the first reading defines time zero (self._t0). Append the time in SECONDS since then to
                #       self.times and the angle (to_angle(r.raw, self.offset)) to self.angles.
                if self._t0 is None:
                    self._t0 = r.t_ms
                self.times.append((r.t_ms - self._t0) / 1000)
                self.angles.append(to_angle(r.raw, self.offset))
                pass
            # Mode.IDLE: readings are simply ignored


# ====================================================================================================
# The window: buttons, a status label, a plot and a timer. The mode logic lives in MonitorState.
# ====================================================================================================
class MonitorWindow(QMainWindow):
    def __init__(self, data_queue, worker=None):
        super().__init__()
        self.setWindowTitle("Pendulum monitor")
        self.data_queue = data_queue             # readings from the worker process arrive here
        self.worker = worker                     # the ReaderWorker (or None)
        self.state = MonitorState()

        self.status_label = QLabel()
        self.info_label = QLabel("")
        self.calibrate_button = QPushButton("Calibrate")
        self.calibrate_button.setCheckable(True)
        self.measure_button = QPushButton("Measure")
        self.measure_button.setCheckable(True)

        self.plot = pg.PlotWidget()
        self.plot.setBackground("w")
        self.plot.showGrid(x=True, y=True)
        self.plot.setLabel("left", "Angle", units="deg")
        self.plot.setLabel("bottom", "Time", units="s")
        self.curve = self.plot.plot(pen=pg.mkPen("#c62828", width=2))

        buttons = QHBoxLayout()
        buttons.addWidget(self.calibrate_button)
        buttons.addWidget(self.measure_button)
        layout = QVBoxLayout()
        layout.addLayout(buttons)
        layout.addWidget(self.status_label)
        layout.addWidget(self.plot)
        layout.addWidget(self.info_label)
        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

        # TODO: connect the toggled signal of calibrate_button to self.on_calibrate and
        #       of measure_button to self.on_measure   (no parentheses!)
        self.calibrate_button.toggled.connect(self.on_calibrate)
        self.measure_button.toggled.connect(self.on_measure)

        self.timer = QTimer(self)                # ~30 updates per second, like in Notebook 2
        self.timer.timeout.connect(self.tick)
        self.timer.start(33)
        self.refresh()

    # ---- buttons only REQUEST a mode, they never touch each other ------------------------------------
    def on_calibrate(self, checked):
        # TODO: ask the state for CALIBRATING (checked) or IDLE (not checked): self.state.request(...)
        #       then self.refresh()
        if checked:
            self.state.request(Mode.CALIBRATING)
        else:
            self.state.request(Mode.IDLE)
        self.refresh()
        pass

    def on_measure(self, checked):
        # TODO: the same for MEASURING
        if checked:
            self.state.request(Mode.MEASURING)
        else:
            self.state.request(Mode.IDLE)
        self.refresh()
        pass

    def refresh(self):
        """The ONE place that makes the buttons and the label match self.state.mode."""
        mode = self.state.mode
        # TODO 1: set the checked state: calibrate_button checked only in CALIBRATING, measure_button only in MEASURING
        #         (wrap it in blockSignals(True) ... blockSignals(False), as in the thermostat of Notebook 2)
        self.calibrate_button.blockSignals(True)
        self.measure_button.blockSignals(True)
        self.calibrate_button.setChecked(mode == Mode.CALIBRATING)
        self.measure_button.setChecked(mode == Mode.MEASURING)
        self.calibrate_button.blockSignals(False)
        self.measure_button.blockSignals(False)
        # TODO 2: calibrate_button enabled unless we are MEASURING.
        #         measure_button enabled when MEASURING, or when IDLE and a calibration exists (self.state.offset is not None)
        self.calibrate_button.setEnabled(mode != Mode.MEASURING)
        self.measure_button.setEnabled(mode == Mode.MEASURING or (mode == Mode.IDLE and self.state.offset is not None))
        # TODO 3: texts: "Stop calibration" / "Calibrate" and "Stop" / "Measure" depending on the mode
        if mode == Mode.CALIBRATING:
            self.calibrate_button.setText("Stop calibration")
        else:
            self.calibrate_button.setText("Calibrate")
        if mode == Mode.MEASURING:
            self.measure_button.setText("Stop")
        else:
            self.measure_button.setText("Measure")
        # TODO 4: self.status_label.setText(f"{mode.name}: {self.state.message}")
        self.status_label.setText(f"{mode.name}: {self.state.message}")
        pass

    def tick(self):
        """Called by the timer: take what the worker delivered, process it, redraw. Must be quick."""
        # TODO 1: remember the mode, give everything that is waiting to the state: self.state.feed(drain(self.data_queue))
        #         and call self.refresh() when the mode changed (the calibration ends by itself!)
        old_mode = self.state.mode
        self.state.feed(drain(self.data_queue))
        if self.state.mode != old_mode:
            self.refresh()
        # TODO 2: when self.state.times is not empty: make numpy arrays t and a, and
        #         self.curve.setData(t - t[-1], a)
        #         (optional, nice: estimate_period(t, a) in self.info_label)
        if self.state.times:
            t = np.array(self.state.times)
            a = np.array(self.state.angles)
            self.curve.setData(t - t[-1], a)
            period = estimate_period(t, a)
            if period is not None:
                self.info_label.setText(f"period ~ {period:.3f} s")
            else:
                self.info_label.setText("")
        else:
            self.curve.clear()
            self.info_label.setText("")
        pass

    def closeEvent(self, event):
        # TODO: stop the timer; when there is a worker, stop it (its stop() is the polite one); event.accept()
        self.timer.stop()
        if self.worker is not None:
            self.worker.stop()
        event.accept()


def main():
    mp.set_start_method("spawn")
    app = QApplication(sys.argv)
    q = mp.Queue(maxsize=500)
    worker = ReaderWorker(q)                     # the port from the notebook
    worker.start()
    window = MonitorWindow(q, worker)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()