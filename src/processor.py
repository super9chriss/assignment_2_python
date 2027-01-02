from collections import deque
from enum import Enum
import json
import os
from typing import Dict, List, Optional, Tuple
import numpy as np


class PendulumState(Enum):
    """Enum for the state of the pendulum: IDLE, CALIBRATING, or MEASURING."""

    IDLE = "IDLE"
    CALIBRATING = "CALIBRATING"
    MEASURING = "MEASURING"


class DataProcessor:
    """Beheert modi (IDLE, CALIBRATING, MEASURING), offset-calibratie, ringbuffers en statistieken."""

    def __init__(
        self,
        buffer_size: int = 1000,
        calibration_file: str = "calibration.json",
        angle_min_deg: float = -90.0,
        angle_max_deg: float = 90.0,
        adc_max: int = 4095,
    ):
        self.state: PendulumState = PendulumState.IDLE
        self.buffer_size = buffer_size
        self.calibration_file = calibration_file
        self.angle_min_deg = angle_min_deg
        self.angle_max_deg = angle_max_deg
        self.adc_max = adc_max

        # Offset in ruwe ADC-counts (gemiddelde in rust tijdens CALIBRATING)
        self.zero_offset_adc: float = adc_max / 2.0
        self._calib_raws: List[int] = []

        # Ringbuffers voor real-time plots (bijv. 1000 samples = 10 s op 100 Hz)
        self.time_buffer: deque = deque(maxlen=buffer_size)
        self.angle_buffer: deque = deque(maxlen=buffer_size)
        self.raw_buffer: deque = deque(maxlen=buffer_size)
        self._t0_ms: Optional[int] = None

        # Laatste waarden
        self.last_t_ms: int = 0
        self.last_raw: int = int(adc_max / 2)
        self.last_angle_deg: float = 0.0
        self.last_status: int = 0
        self.status_message: str = "Gereed in IDLE"

        self.load_calibration()

    def raw_to_angle(self, raw_adc: float) -> float:
        """Zet een ruwe ADC-waarde om naar een hoek in graden met de actieve offset als nulpunt."""
        span_deg = self.angle_max_deg - self.angle_min_deg
        deg_per_count = span_deg / float(self.adc_max)
        return (raw_adc - self.zero_offset_adc) * deg_per_count

    # ---------------- State Management ----------------
    def request_state(self, new_state: PendulumState) -> bool:
        """Strikte (mutually exclusive) overgang tussen IDLE, CALIBRATING en MEASURING."""
        if new_state == self.state:
            return True
        # allowed transitions: IDLE <-> CALIBRATING, IDLE <-> MEASURING
        allowed = {
            (PendulumState.IDLE, PendulumState.CALIBRATING): True,
            (PendulumState.IDLE, PendulumState.MEASURING): True,
            (PendulumState.CALIBRATING, PendulumState.IDLE): True,
            (PendulumState.MEASURING, PendulumState.IDLE): True,
        }
        # handeling of disallowed transitions
        if not allowed.get((self.state, new_state), False):
            self.status_message = f"Overgang {self.state.value} -> {new_state.value} geweigerd"
            return False

        self.state = new_state
        if new_state == PendulumState.CALIBRATING:
            self._calib_raws.clear()
            self.status_message = "Calibrating"
        elif new_state == PendulumState.MEASURING:
            self.time_buffer.clear()
            self.angle_buffer.clear()
            self.raw_buffer.clear()
            self._t0_ms = None
            self.status_message = "Measuring"
        elif new_state == PendulumState.IDLE:
            self.status_message = "IDLE"
        return True

    # ---------------- Calibration ----------------
    def set_zero_offset(self) -> float:
        """Setting the zero offset based on collected samples."""
        if self._calib_raws:
            self.zero_offset_adc = float(np.mean(self._calib_raws))
        else:
            self.zero_offset_adc = float(self.last_raw)
        self.status_message = f"Zero offset set on {self.zero_offset_adc:.1f} counts"
        return self.zero_offset_adc

    # Save and load calibration to/from JSON file
    def save_calibration(self) -> str:
        with open(self.calibration_file, "w", encoding="utf-8") as f:
            json.dump({"zero_offset_adc": self.zero_offset_adc}, f, indent=2)
        self.status_message = f"Saved calibration to {self.calibration_file}"
        return self.calibration_file

    def load_calibration(self) -> bool:
        if not os.path.exists(self.calibration_file):
            return False
        try:
            with open(self.calibration_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.zero_offset_adc = float(data.get("zero_offset_adc", self.zero_offset_adc))
            return True
        except (ValueError, OSError, json.JSONDecodeError):
            return False

    # ---------------- Processing Readings ----------------
    def process_reading(self, reading) -> Tuple[float, float]:
        """Process a new Reading object, update buffers and last values, and return time in seconds and angle in degrees."""
        self.last_t_ms = reading.t_ms
        self.last_raw = reading.raw
        self.last_status = reading.status

        if self._t0_ms is None:
            self._t0_ms = reading.t_ms
        t_s = (reading.t_ms - self._t0_ms) / 1000.0
        angle_deg = self.raw_to_angle(reading.raw)
        self.last_angle_deg = angle_deg

        if self.state == PendulumState.CALIBRATING:
            self._calib_raws.append(reading.raw)
            if len(self._calib_raws) > 1000:
                self._calib_raws.pop(0)
        elif self.state == PendulumState.MEASURING:
            self.time_buffer.append(t_s)
            self.angle_buffer.append(angle_deg)
            self.raw_buffer.append(reading.raw)

        return t_s, angle_deg

    # ---------------- Data Retrieval for Plotting ----------------
    def get_plot_data(self) -> Tuple[np.ndarray, np.ndarray]:
        """Return time and angle buffers as numpy arrays for plotting."""
        if not self.time_buffer:
            return np.array([]), np.array([])
        return np.array(self.time_buffer, dtype=float), np.array(self.angle_buffer, dtype=float)

    def get_statistics(self) -> Dict[str, float]:
        """Return current, max, min, and RMS of the angle buffer."""
        if not self.angle_buffer:
            return {
                "current": self.last_angle_deg,
                "max": 0.0,
                "min": 0.0,
                "rms": 0.0,
            }
        arr = np.array(self.angle_buffer, dtype=float)
        return {
            "current": float(arr[-1]),
            "max": float(np.max(arr)),
            "min": float(np.min(arr)),
            "rms": float(np.sqrt(np.mean(arr ** 2))),
        }

    def get_histogram(self, bins: int = 20) -> Tuple[np.ndarray, np.ndarray]:
        """Return histogram of the angle buffer."""
        if len(self.angle_buffer) < 2:
            return np.array([]), np.array([])
        arr = np.array(self.angle_buffer, dtype=float)
        return np.histogram(arr, bins=bins)
