import csv
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple
import numpy as np


class DataLogger:
    """Slaat meetreeksen op naar .csv of .npz met timestamp, ruwe ADC, hoek en status."""

    def __init__(self, output_dir: str = "logs"):
        self.output_dir = Path(output_dir)
        self.is_logging: bool = False
        self.file_path: Optional[Path] = None
        self.file_format: str = "csv"
        self._csv_file = None
        self._csv_writer = None
        self._rows: List[Tuple[int, int, float, int]] = []

    def start(self, file_format: str = "csv", filename: Optional[str] = None) -> Path:
        """Start logging data to a file in the specified format ('csv' or 'npz') with an optional filename.
        If no filename is provided, a timestamped filename will be generated."""
        
        if self.is_logging:
            self.stop()

        fmt = file_format.lower().lstrip(".")
        if fmt not in ("csv", "npz"):
            raise ValueError(f"Formaat '{file_format}' wordt niet ondersteund; kies 'csv' of 'npz'.")

        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.file_format = fmt

        if filename is None:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"pendulum_{stamp}.{fmt}"
        elif not filename.lower().endswith(f".{fmt}"):
            filename = f"{filename}.{fmt}"

        self.file_path = self.output_dir / filename
        self._rows.clear()

        if fmt == "csv":
            self._csv_file = open(self.file_path, "w", newline="", encoding="utf-8")
            self._csv_writer = csv.writer(self._csv_file)
            self._csv_writer.writerow(["timestamp_ms", "raw_adc", "calibrated_angle_deg", "status"])

        self.is_logging = True
        return self.file_path

    def log(self, timestamp_ms: int, raw_adc: int, calibrated_angle_deg: float, status: int) -> None:
        """Log a single reading to the file if logging is active."""
        if not self.is_logging:
            return

        if self.file_format == "csv" and self._csv_writer is not None:
            self._csv_writer.writerow([int(timestamp_ms), int(raw_adc), f"{calibrated_angle_deg:.4f}", int(status)])
        elif self.file_format == "npz":
            self._rows.append((int(timestamp_ms), int(raw_adc), float(calibrated_angle_deg), int(status)))

    def stop(self) -> Optional[Path]:
        """Stop logging and save the data to the file. Returns the path of the saved file or None if logging was not active."""
        if not self.is_logging:
            return None

        saved_path = self.file_path

        if self.file_format == "csv" and self._csv_file is not None:
            self._csv_file.flush()
            self._csv_file.close()
            self._csv_file = None
            self._csv_writer = None
        elif self.file_format == "npz" and saved_path is not None:
            if self._rows:
                arr = np.array(self._rows, dtype=float)
                np.savez(
                    saved_path,
                    timestamp_ms=arr[:, 0].astype(np.int64),
                    raw_adc=arr[:, 1].astype(np.int32),
                    calibrated_angle_deg=arr[:, 2],
                    status=arr[:, 3].astype(np.int32),
                )
            else:
                np.savez(
                    saved_path,
                    timestamp_ms=np.array([], dtype=np.int64),
                    raw_adc=np.array([], dtype=np.int32),
                    calibrated_angle_deg=np.array([], dtype=float),
                    status=np.array([], dtype=np.int32),
                )

        self.is_logging = False
        self._rows.clear()
        return saved_path
