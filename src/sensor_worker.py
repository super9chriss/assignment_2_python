import multiprocessing as mp
import queue
from typing import Optional, NamedTuple
import os

ADC_BITS = 12
ADC_MAX = 2 ** ADC_BITS - 1          # 4095
ADC_MID = 2048                       # middle of the 12-bit range
DEG_PER_COUNT = 360 / 4096           # ASSUMPTION: one full turn over the whole ADC range. Ask the lecturer for the real value.
BAUDRATE = 115200                    # must equal Serial.begin(...) in the ESP32 code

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

#sensor_tools
class Reading(NamedTuple):
    """One valid measurement from the sensor."""
    t_ms: int      # timestamp of the ESP32 in milliseconds
    raw: int       # raw ADC value, 0 .. 4095
    status: int    # status flag as sent by the ESP32


def list_ports():
    """Print the serial ports of this computer (plug the ESP32 in and out to see which one it is)."""
    from serial.tools import list_ports as lp
    found = sorted(lp.comports(), key=lambda p: p.device)
    if not found:
        print("no serial ports found: is the ESP32 plugged in (with a DATA cable)? driver installed?")
    for p in found:
        print(f"{p.device:18} {p.description}")


def configured_port():
    """The port name that was set in the notebook (read from port.txt)."""
    if os.environ.get("PEND_PORT"):
        return os.environ["PEND_PORT"]
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), PORT_FILE)
    try:
        with open(path) as f:
            return f.read().strip()
    except FileNotFoundError:
        raise FileNotFoundError("port.txt not found: run the cell that starts with PORT = ... (Part 3, step 2) first") from None


def open_port(port=None, baudrate: int = BAUDRATE):
    """Open the serial port and return a serial.Serial (readline() and close() are what we use).

    port=None means: the port that was set in the notebook. A read timeout is ALWAYS set: without it
    readline() waits forever when the ESP32 is silent. Old bytes that were waiting in the buffer
    (stale data from before we opened the port) are thrown away.
    """
    import serial                       # imported here so the module can also be imported without pyserial
    if port is None:
        port = configured_port()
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


def explore_checksum(lines) -> None:
    """Given raw lines (bytes) from your ESP32, show which checksum rule explains the received checksums.
    Use it when your parser rejects (almost) everything."""
    rules = {
        "XOR of the payload (between $ and *)": lambda p: _xor(p),
        "XOR including the $": lambda p: _xor("$" + p),
        "sum of the payload, modulo 256": lambda p: sum(p.encode()) % 256,
        "sum including the $, modulo 256": lambda p: sum(("$" + p).encode()) % 256,
        "two's complement of the sum (-sum mod 256)": lambda p: (-sum(p.encode())) % 256,
    }
    scores = {name: 0 for name in rules}
    n = 0
    for raw in lines:
        text = raw.decode("ascii", errors="ignore").strip()
        if not text.startswith("$") or "*" not in text:
            continue
        payload, _, cs = text[1:].rpartition("*")
        try:
            received = int(cs, 16)
        except ValueError:
            continue
        n += 1
        for name, rule in rules.items():
            if rule(payload) == received:
                scores[name] += 1
    print(f"{n} lines with a '$...*XX' shape")
    for name, hits in scores.items():
        print(f"  {hits:4d} / {n}   {name}")
    if n and max(scores.values()) == 0:
        print("none of these rules fits: ask the lecturer (or read the ESP32 code) which checksum is used")


def _xor(text: str) -> int:
    value = 0
    for ch in text:
        value ^= ord(ch)
    return value