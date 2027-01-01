import multiprocessing as mp
import queue
from typing import Optional

from src.sensor_tools import BAUDRATE, Reading, open_port


def compute_checksum(payload: str) -> int:
    """XOR van de ASCII-codes van alle tekens in `payload` (tussen '$' en '*')."""
    value = 0
    for ch in payload:
        value ^= ord(ch)
    return value


def parse_line(raw: bytes, adc_max: int = 4095) -> Optional[Reading]:
    """Zet een ruwe byte-regel om naar Reading(t_ms, raw, status), of None bij ongeldige data."""
    text = raw.decode("ascii", errors="ignore").strip()
    if not text.startswith("$"):
        return None

    payload, star, checksum_text = text[1:].rpartition("*")
    if star != "*":
        return None

    try:
        if int(checksum_text, 16) != compute_checksum(payload):
            return None
    except ValueError:
        return None

    fields = payload.split(",")
    if len(fields) != 4 or fields[0] != "PEND":
        return None

    try:
        t_ms = int(fields[1])
        raw_adc = int(fields[2])
        status = int(fields[3])
    except ValueError:
        return None

    if not (0 <= raw_adc <= adc_max):
        return None

    return Reading(t_ms, raw_adc, status)


class SensorWorker(mp.Process):
    """Leest in een apart proces de ESP32 uit en plaatst Reading-objecten op `out_queue`."""

    def __init__(
        self,
        out_queue: mp.Queue,
        port: Optional[str] = None,
        baudrate: int = BAUDRATE,
        stop_event=None,
    ):
        super().__init__(daemon=True)
        self.out_queue = out_queue
        self.port = port
        self.baudrate = baudrate
        self.stop_event = stop_event if stop_event is not None else mp.Event()
        self.bad_lines = mp.Value("i", 0)
        self.dropped = mp.Value("i", 0)

    def run(self) -> None:
        ser = open_port(self.port, baudrate=self.baudrate)
        try:
            while not self.stop_event.is_set():
                raw = ser.readline()
                if not raw:
                    continue

                reading = parse_line(raw)
                if reading is None:
                    with self.bad_lines.get_lock():
                        self.bad_lines.value += 1
                    continue

                try:
                    self.out_queue.put_nowait(reading)
                except queue.Full:
                    with self.dropped.get_lock():
                        self.dropped.value += 1
        finally:
            ser.close()
            self.out_queue.cancel_join_thread()

    def stop(self, timeout: float = 2.0) -> bool:
        self.stop_event.set()
        self.join(timeout)
        if self.is_alive():
            self.terminate()
            self.join()
            return False
        return True
