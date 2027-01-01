import argparse
import multiprocessing as mp
import sys
from PyQt6.QtWidgets import QApplication

from src.gui.main_window import MainWindow
from src.sensor_worker import BAUDRATE, configured_port


def main() -> None:
    mp.set_start_method("spawn", force=True)

    parser = argparse.ArgumentParser(description="Real-time Pendulum Dashboard (100 Hz)")
    parser.add_argument(
        "--port",
        type=str,
        default=None,
        help="Seriële poort (bijv. COM10, /dev/ttyUSB0 of socket://localhost:5555)",
    )
    parser.add_argument(
        "--baudrate",
        type=int,
        default=BAUDRATE,
        help=f"Baudrate in bps (standaard: {BAUDRATE})",
    )
    args = parser.parse_args()

    port = args.port if args.port else configured_port()

    app = QApplication(sys.argv)
    window = MainWindow(port=port, baudrate=args.baudrate)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
