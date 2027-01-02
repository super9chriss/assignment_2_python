import argparse
import multiprocessing as mp
import sys
from PyQt6.QtWidgets import QApplication

from src.gui.main_window import MainWindow
from src.sensor_worker import BAUDRATE, PORT


def main() -> None:
    """Main function to start the application."""
    mp.set_start_method("spawn", force=True)    # Use 'spawn' to avoid issues with PyQt6 and multiprocessing on Windows

    # getting port and baudrate from command line arguments
    parser = argparse.ArgumentParser(description="Real-time Pendulum Dashboard (100 Hz)")
    parser.add_argument(
        "--port",
        type=str,
        default=PORT,
        help="Seriële poort (bijv. COM10, /dev/ttyUSB0 of socket://localhost:5555)",
    )
    parser.add_argument(
        "--baudrate",
        type=int,
        default=BAUDRATE,
        help=f"Baudrate in bps (standaard: {BAUDRATE})",
    )
    args = parser.parse_args()  # Parse the command line arguments

    port = args.port if args.port else PORT

    # start the main application
    app = QApplication(sys.argv)
    window = MainWindow(port=port, baudrate=args.baudrate)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
