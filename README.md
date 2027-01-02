# Pendulum Monitor
This is a python script made to monitor a swinging pendulum, it has a live view of the pendulum along with a plot and histogram of the angle. You can also calibrate the zero point to get better readings and you can save the readings to a `.csv` file or a `.npz` file.
<img width="1192" height="762" alt="image" src="https://github.com/user-attachments/assets/63966b07-5a77-4ad2-a1d2-d2b3614fbe46" />

## Starting the program
Use 
```bash
python -m src.main --<your_port> --<your_baudrate>
```
if you leave `--port` and/or `--baudrate` empty it will use `COM10` and `115200`.
