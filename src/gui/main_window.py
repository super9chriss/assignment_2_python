import multiprocessing as mp
import numpy as np
import pyqtgraph as pg
from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.gui.pendulum_view import PendulumWidget
from src.logger import DataLogger
from src.processor import DataProcessor, PendulumState
from src.sensor_worker import SensorWorker, drain


class MainWindow(QMainWindow):
    """Hoofdscherm dat SensorWorker, DataProcessor, DataLogger en visualisaties koppelt."""
    #initializes the main window with the given serial port and baudrate, sets up the UI, and starts the SensorWorker process.
    def __init__(self, port: str, baudrate: int = 115200):
        super().__init__()
        self.setWindowTitle("Pendulum Dashboard ")
        self.resize(1180, 740)

        self.processor = DataProcessor(buffer_size=1000)
        self.logger = DataLogger(output_dir="logs")

        self.data_queue: mp.Queue = mp.Queue(maxsize=1000)
        self.stop_event = mp.Event()
        self.worker = SensorWorker(
            out_queue=self.data_queue,
            port=port,
            baudrate=baudrate,
            stop_event=self.stop_event,
        )

        self._build_ui()
        self._refresh_controls()

        self.worker.start()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(30)
    # Build the UI for the main window, including the pendulum widget, control buttons, plots, and statistics display.
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)

        # Linker kolom: slinger + knoppen
        left = QVBoxLayout()
        root.addLayout(left, stretch=1)

        self.lbl_mode = QLabel("MODUS: IDLE")
        self.lbl_mode.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left.addWidget(self.lbl_mode)

        self.pendulum_widget = PendulumWidget()
        left.addWidget(self.pendulum_widget, stretch=1)

        # Measuring box
        measure_box = QGroupBox("Meten")
        m_lay = QVBoxLayout(measure_box)
        self.btn_start_measure = QPushButton("Start Meting")
        self.btn_stop_measure = QPushButton("Stop Meting")
        self.btn_start_measure.clicked.connect(self._start_measuring)
        self.btn_stop_measure.clicked.connect(self._stop_measuring)
        m_lay.addWidget(self.btn_start_measure)
        m_lay.addWidget(self.btn_stop_measure)
        left.addWidget(measure_box)

        # Calibration box
        cal_box = QGroupBox("Calibratie")
        c_lay = QVBoxLayout(cal_box)
        self.btn_start_cal = QPushButton("Start Calibratie")
        self.btn_stop_cal = QPushButton("Stop Calibratie")
        self.btn_set_zero = QPushButton("Set Zero Offset")
        self.btn_save_cal = QPushButton("Save Calibratie")
        self.lbl_cal_info = QLabel(f"Offset: {self.processor.zero_offset_adc:.1f} counts")

        self.btn_start_cal.clicked.connect(self._start_calibrating)
        self.btn_stop_cal.clicked.connect(self._stop_calibrating)
        self.btn_set_zero.clicked.connect(self._set_zero)
        self.btn_save_cal.clicked.connect(self._save_cal)

        for w in (
            self.btn_start_cal,
            self.btn_stop_cal,
            self.btn_set_zero,
            self.btn_save_cal,
            self.lbl_cal_info,
        ):
            c_lay.addWidget(w)
        left.addWidget(cal_box)

        # Data Logging box
        log_box = QGroupBox("Data Logging")
        l_lay = QVBoxLayout(log_box)
        self.combo_fmt = QComboBox()
        self.combo_fmt.addItems(["csv", "npz"])
        self.btn_start_log = QPushButton("Start Logging")
        self.btn_stop_log = QPushButton("Stop Logging")
        self.lbl_log_status = QLabel("Logging: uit")
        self.btn_start_log.clicked.connect(self._start_log)
        self.btn_stop_log.clicked.connect(self._stop_log)
        for w in (self.combo_fmt, self.btn_start_log, self.btn_stop_log, self.lbl_log_status):
            l_lay.addWidget(w)
        left.addWidget(log_box)

        # Rechter kolom: grafieken en statistieken
        right = QVBoxLayout()
        root.addLayout(right, stretch=2)

        # plot van hoek vs tijd
        self.angle_plot = pg.PlotWidget(title="Hoek vs. Tijd (θ vs. t)")
        self.angle_plot.setBackground("#191b1f")
        self.angle_plot.setLabel("left", "Hoek θ", units="deg")
        self.angle_plot.setLabel("bottom", "Tijd", units="s")
        self.angle_plot.showGrid(x=True, y=True)
        self.angle_curve = self.angle_plot.plot(pen=pg.mkPen("#1976d2", width=2))
        right.addWidget(self.angle_plot, stretch=2)

        bottom_row = QHBoxLayout()
        right.addLayout(bottom_row, stretch=1)

        # statistics box
        stats_box = QGroupBox("Statistieken")
        s_lay = QVBoxLayout(stats_box)
        self.lbl_curr = QLabel("Huidig: +0.00°")
        self.lbl_max = QLabel("θ_max: +0.00°")
        self.lbl_min = QLabel("θ_min: +0.00°")
        self.lbl_rms = QLabel("RMS: 0.00°")
        self.lbl_health = QLabel("Bad: 0 | Dropped: 0")
        for lbl in (self.lbl_curr, self.lbl_max, self.lbl_min, self.lbl_rms, self.lbl_health):
            s_lay.addWidget(lbl)
        s_lay.addStretch()
        bottom_row.addWidget(stats_box, stretch=0)

        # histogram
        self.hist_plot = pg.PlotWidget(title="Histogram")
        self.hist_plot.setBackground("#191b1f")
        self.hist_plot.setLabel("left", "Aantal")
        self.hist_plot.setLabel("bottom", "Hoek θ", units="deg")
        self.hist_plot.showGrid(x=True, y=True)
        self.hist_bars = pg.BarGraphItem(x=[], height=[], width=0.5, brush="#388e3c")
        self.hist_plot.addItem(self.hist_bars)
        bottom_row.addWidget(self.hist_plot, stretch=2)

        # Apply a dark theme to the main window and its widgets and add colors for the buttons.
        self.setStyleSheet("""
            QMainWindow, QWidget {
            background-color: #191b1f;
            color: #e6e8ec;
            }
            QGroupBox {
                background-color: #191b1f;
                border: 1px solid #3a3f47;
                margin-top: 8px;
                padding-top: 8px;
            }
    
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 8px;
                padding: 0 4px;
            }

            QPushButton {
                background-color: #252930;
                color: #e6e8ec;
                border: 1px solid #454b56;
                border-radius: 4px;
                padding: 5px 10px;
            }
            QPushButton:hover {
                background-color: #2f343d;
            }
            QPushButton:disabled {
                background-color: #15171a;
                color: #6c727d;
                border: 1px solid #26292f;
            }
        """)

    def _refresh_controls(self) -> None:
        """Update the enabled/disabled state of buttons based on the current state of the processor and logger."""
        st = self.processor.state
        self.lbl_mode.setText(f"MODUS: {st.value} — {self.processor.status_message}")

        is_idle = st == PendulumState.IDLE
        is_cal = st == PendulumState.CALIBRATING
        is_meas = st == PendulumState.MEASURING

        self.btn_start_measure.setEnabled(is_idle)
        self.btn_stop_measure.setEnabled(is_meas)

        self.btn_start_cal.setEnabled(is_idle)
        self.btn_stop_cal.setEnabled(is_cal)
        self.btn_set_zero.setEnabled(is_cal)
        self.btn_save_cal.setEnabled(is_cal)

        self.btn_start_log.setEnabled(is_meas and not self.logger.is_logging)
        self.btn_stop_log.setEnabled(self.logger.is_logging)

    def _start_measuring(self) -> None:
        """Start the measuring process by requesting the MEASURING state from the processor and refreshing the controls."""
        self.processor.request_state(PendulumState.MEASURING)
        self._refresh_controls()

    def _stop_measuring(self) -> None:
        """Stop the measuring process by requesting the IDLE state from the processor and refreshing the controls."""
        if self.logger.is_logging:
            self._stop_log()
        self.processor.request_state(PendulumState.IDLE)
        self._refresh_controls()

    def _start_calibrating(self) -> None:
        """Start the calibration process by requesting the CALIBRATING state from the processor and refreshing the controls."""
        if self.logger.is_logging:
            self._stop_log()
        self.processor.request_state(PendulumState.CALIBRATING)
        self._refresh_controls()

    def _stop_calibrating(self) -> None:
        """Stop the calibration process by requesting the IDLE state from the processor and refreshing the controls."""
        self.processor.request_state(PendulumState.IDLE)
        self._refresh_controls()

    def _set_zero(self) -> None:
        """Set the zero offset based on the collected calibration samples and update the calibration info label."""
        offset = self.processor.set_zero_offset()
        self.lbl_cal_info.setText(f"Offset: {offset:.1f} counts")
        self._refresh_controls()

    def _save_cal(self) -> None:
        """Save the current calibration to a JSON file and refresh the controls."""
        self.processor.save_calibration()
        self._refresh_controls()

    def _start_log(self) -> None:
        """Start logging data to a file in the selected format and update the log status label."""
        path = self.logger.start(file_format=self.combo_fmt.currentText())
        self.lbl_log_status.setText(f"Logging: {path}")
        self._refresh_controls()

    def _stop_log(self) -> None:
        """Stop logging data and update the log status label with the saved file path."""
        saved = self.logger.stop()
        self.lbl_log_status.setText(f"Opgeslagen: {saved}" if saved else "Logging: uit")
        self._refresh_controls()

    def _tick(self) -> None:
        """Called periodically by the QTimer to process new readings, update the pendulum widget, plots, and statistics."""
        readings = drain(self.data_queue)
        for r in readings:
            _, angle_deg = self.processor.process_reading(r)
            if self.processor.state == PendulumState.MEASURING and self.logger.is_logging:
                self.logger.log(r.t_ms, r.raw, angle_deg, r.status)

        self.lbl_health.setText(
            f"Bad: {self.worker.bad_lines.value} | Dropped: {self.worker.dropped.value}"
        )

        # Update the pendulum widget, angle vs time plot, statistics labels, and histogram if in MEASURING state and there are new readings.
        if self.processor.state == PendulumState.MEASURING and readings:
            self.pendulum_widget.set_angle(self.processor.last_angle_deg)
            t, angles = self.processor.get_plot_data()
            if t.size > 0:
                self.angle_curve.setData(t, angles)

            stats = self.processor.get_statistics()
            self.lbl_curr.setText(f"Huidig: {stats['current']:+.2f}°")
            self.lbl_max.setText(f"θ_max: {stats['max']:+.2f}°")
            self.lbl_min.setText(f"θ_min: {stats['min']:+.2f}°")
            self.lbl_rms.setText(f"RMS: {stats['rms']:.2f}°")

            counts, edges = self.processor.get_histogram(bins=20)
            if counts.size > 0:
                centers = 0.5 * (edges[:-1] + edges[1:])
                width = float(edges[1] - edges[0]) * 0.9 if edges.size > 1 else 0.5
                self.hist_bars.setOpts(x=centers, height=counts, width=width)

    def closeEvent(self, event) -> None:
        """Handle the window close event by stopping the timer, logger, and SensorWorker process."""
        self.timer.stop()
        if self.logger.is_logging:
            self.logger.stop()
        self.worker.stop(timeout=2.0)
        event.accept()
