# Pendulum Monitor
This is a python script made to monitor a swinging pendulum, it has a live view of the pendulum along with a plot and histogram of the angle. You can also calibrate the zero point to get better readings and you can save the readings to a `.csv` file or a `.npz` file.
<img width="1192" height="762" alt="image" src="https://github.com/user-attachments/assets/63966b07-5a77-4ad2-a1d2-d2b3614fbe46" />

## Starting the program
Use 
```bash
python -m src.main --<your_port> --<your_baudrate>
```
if you leave `--port` and/or `--baudrate` empty it will use `COM10` and `115200`.
## Usage

- **Measurement:** Start and stop reading incoming data from the serial connection.
- **Calibration:** Set or calibrate the zero offset so angle readings are measured relative to the zero reference.
- **Data Logging:** Select `.csv` or `.npz` and start/stop saving readings.

## Architecture

- **`src/main.py`:** Parses command-line arguments (`--port` and `--baudrate`) and starts the `QApplication` and `MainWindow`.
- **`src/sensor_worker.py`:** Runs in a separate `multiprocessing.Process` to read serial lines, parse/validate readings, and place valid readings onto a queue without blocking the UI.
- **`src/gui/main_window.py`:** Builds the main PyQt6 window, polls the queue periodically via a timer (`_tick`), updates statistics, plots, and logging, and manages controls.
- **`src/gui/pendulum_view.py`:** Custom `QWidget` (`PendulumWidget`) that renders the live pendulum angle with `QPainter`.
- **Data processing & logging:** Buffers readings for the time plot and histogram, computes statistics, and writes logged data to `.csv` or `.npz`.
