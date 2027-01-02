import multiprocessing as mp
import queue
from typing import Optional, NamedTuple

ADC_BITS = 12
ADC_MAX = 2 ** ADC_BITS - 1          # 4095
ADC_MID = 2048                       # middle of the 12-bit range
DEG_PER_COUNT = 360 / 4096           # ASSUMPTION: one full turn over the whole ADC range. Ask the lecturer for the real value.
BAUDRATE = 115200                    # must equal Serial.begin(...) in the ESP32 code
PORT = "COM10"                        # default serial port for Windows (change to your actual port, e.g., /dev/ttyUSB0 on Linux or socket://localhost:5555 for a TCP socket)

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
    """reads lines from the serial port in a separate process and puts valid readings into a multiprocessing.Queue."""
    # standard baudrate and port for the ESP32, can be overridden while starting the process
    def __init__(
        self,
        out_queue: mp.Queue,
        port: Optional[str] = None,
        baudrate: int = BAUDRATE,
        stop_event=None,
    ):
        # Initialize the SensorWorker process with a queue for output, serial port, baudrate, and an optional stop event.
        super().__init__(daemon=True)
        self.out_queue = out_queue
        self.port = port
        self.baudrate = baudrate
        self.stop_event = stop_event if stop_event is not None else mp.Event()
        self.bad_lines = mp.Value("i", 0)
        self.dropped = mp.Value("i", 0)

    # Run the SensorWorker process.
    def run(self) -> None:
        ser = open_port(self.port, baudrate=self.baudrate) # open the serial port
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

    # stop the SensorWorker process gracefully, with an optional timeout.
    def stop(self, timeout: float = 2.0) -> bool:
        self.stop_event.set()
        self.join(timeout)
        if self.is_alive():
            self.terminate()
            self.join()
            return False
        return True

#sensor_tools
class Reading(NamedTuple):
    """One valid measurement from the sensor."""
    t_ms: int      # timestamp of the ESP32 in milliseconds
    raw: int       # raw ADC value, 0 .. 4095
    status: int    # status flag as sent by the ESP32

def open_port(port=None, baudrate: int = BAUDRATE):
    """Open the serial port and return a serial.Serial (readline() and close() are what we use).
    """
    import serial                       # imported here so the module can also be imported without pyserial
    if port is None:
        port = PORT
    ser = serial.serial_for_url(port, baudrate, timeout=0.1)       # a normal port name, or a URL like socket://localhost:5555
    ser.reset_input_buffer()
    return ser


def drain(q, limit: int = 10_000) -> list:
    """Take out everything that is waiting on the queue right now, without ever waiting
    (the same idea as `drain_queue` in Prep Notebook 2)."""
    items = []
    while len(items) < limit:
        try:
            items.append(q.get_nowait())
        except queue.Empty:
            break
    return items

def _xor(text: str) -> int:
    value = 0
    for ch in text:
        value ^= ord(ch)
    return value