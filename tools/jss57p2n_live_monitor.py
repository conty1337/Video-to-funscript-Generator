#!/usr/bin/env python3
"""JSS57P2N Live-Monitor (nur lesend): Input-Register 0x00..0x07 laufend anzeigen.

Sendet ausschließlich Modbus-Funktion 04 (über jss57p2n_modbus_scan.Bus); keine Schreib- oder
Fahrbefehle. Voreinstellung 38400 Baud, 8N1, Slave 1.

Die Position wird ab Verbindungsstart durch Mitzählen der Winkel-Überläufe berechnet
(40 Encoder-Schritte/mm aus der Vollhub-Messung). Sie ist relativ, nicht referenziert.
Die Sollposition ist nur eine Annäherung aus Ist-Winkel + kürzester Winkelabweichung.

    pip install PySide6 pyqtgraph pyserial
    python3 tools/jss57p2n_live_monitor.py [--port /dev/ttyUSB0]
"""
import argparse, csv, sys, time
from collections import deque
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, Slot
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QGridLayout, QGroupBox, QLabel, QPushButton, QComboBox,
    QSpinBox, QFileDialog, QMessageBox)
import pyqtgraph as pg
from serial.tools import list_ports

# Import the existing scanner module; it contains the already-tested RTU framing/parser.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import jss57p2n_modbus_scan as protocol

COUNTS_PER_REV = 4000
COUNTS_PER_MM = 40.0

class Reader(QThread):
    sample = Signal(dict)
    status = Signal(str)
    error = Signal(str)

    def __init__(self, port, baud, slave, interval):
        super().__init__()
        self.port_name, self.baud, self.slave, self.interval = port, baud, slave, interval
        self.running = True

    def stop(self):
        self.running = False
        self.wait(2000)

    def run(self):
        ser = None
        try:
            ser = protocol.open_port(self.port_name, self.baud, "N", 8, 1, 0.15)
            bus = protocol.Bus(ser, self.slave)
            self.status.emit(f"Verbunden: {self.port_name} · {self.baud} Baud · 8N1 · Slave {self.slave}")
            previous = None
            total = None
            while self.running:
                start = time.monotonic()
                # Ausschließlich Funktion 04, Input-Register 0x0000..0x0007.
                reply = bus.read(4, 0x0000, 8)
                if reply.values is None:
                    raise RuntimeError(reply.error or f"Modbus-Ausnahme {reply.exception}")
                v = reply.values
                angle = v[3] % COUNTS_PER_REV
                total = protocol.unwrap(total, previous, angle, COUNTS_PER_REV)
                previous = angle
                deviation = protocol.angle_diff(v[4] % COUNTS_PER_REV, angle, COUNTS_PER_REV)
                self.sample.emit({
                    "timestamp": datetime.now().isoformat(timespec="milliseconds"),
                    "status": v[0], "rpm_actual": v[1], "rpm_target": v[2],
                    "position_actual_raw": angle, "position_target_raw": v[4] % 4000,
                    "position_unwrapped": total, "position_mm": total / COUNTS_PER_MM,
                    "position_target_mm": (total + deviation) / COUNTS_PER_MM,
                    "unknown_05": v[5], "voltage_register": v[6],
                    "pulses_per_rev": v[7], "deviation_counts": deviation
                })
                self.msleep(max(0, int(self.interval - (time.monotonic()-start)*1000)))
        except Exception as e:
            self.error.emit(str(e))
        finally:
            if ser is not None and ser.is_open:
                ser.close()
            self.status.emit("Getrennt")

class Window(QMainWindow):
    def __init__(self, port_arg=None):
        super().__init__()
        self.setWindowTitle("JSS57P2N – Live Monitor (nur lesend)")
        self.resize(1100, 760)
        self.reader = None
        self.csv_file = None
        self.csv_writer = None
        self.t0 = None
        self.ts, self.actual, self.target = deque(maxlen=1500), deque(maxlen=1500), deque(maxlen=1500)

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        conn = QGroupBox("Verbindung")
        row = QHBoxLayout(conn)
        self.port = QComboBox()
        self.refresh_ports(port_arg)
        refresh = QPushButton("Ports aktualisieren")
        refresh.clicked.connect(lambda: self.refresh_ports(None))
        self.slave = QSpinBox(); self.slave.setRange(1,247); self.slave.setValue(1)
        self.interval = QSpinBox(); self.interval.setRange(16,1000); self.interval.setValue(16)
        self.connect_btn = QPushButton("Verbinden")
        self.connect_btn.clicked.connect(self.toggle_connection)
        self.csv_btn = QPushButton("CSV-Aufzeichnung starten")
        self.csv_btn.clicked.connect(self.toggle_csv)
        self.status = QLabel("Nicht verbunden")
        for w in (QLabel("Port"), self.port, refresh, QLabel("Slave"), self.slave,
                  QLabel("Intervall ms"), self.interval, self.connect_btn, self.csv_btn, self.status):
            row.addWidget(w)
        layout.addWidget(conn)

        grid = QGridLayout()
        self.labels = {}
        for i, (key, title, initial) in enumerate([
            ("position","Absolute Position","— mm"), ("target","Sollposition (relativ)","— mm"),
            ("rpm","Ist-Drehzahl","— U/min"), ("rpm_target","Soll-Drehzahl","— U/min"),
            ("deviation","Soll-/Ist-Abweichung","— Schritte"), ("state","Status","—"),
            ("voltage","Register 0x06","—"), ("raw","Encoderwinkel","— / 3999")]):
            box = QGroupBox(title); b = QVBoxLayout(box)
            lab = QLabel(initial); lab.setStyleSheet("font-size:22px;font-weight:600")
            b.addWidget(lab); self.labels[key] = lab
            grid.addWidget(box, i//4, i%4)
        layout.addLayout(grid)

        self.plot = pg.PlotWidget()
        self.plot.showGrid(x=True,y=True,alpha=0.25)
        self.plot.setLabel("left","Position",units="mm")
        self.plot.setLabel("bottom","Zeit",units="s")
        self.plot.addLegend()
        self.curve_a = self.plot.plot(pen=pg.mkPen("#16a36a",width=2),name="Ist")
        self.curve_t = self.plot.plot(pen=pg.mkPen("#3478d4",width=2,style=Qt.DashLine),name="Soll (relativ)")
        layout.addWidget(self.plot,1)
        note = QLabel("Nur lesend: Modbus-Funktion 04, Register 0x0000–0x0007. "
          "40 Encoder-Schritte/mm. Absolute Position gilt nur relativ zum Start der Verbindung; "
          "nach Neustart ist keine Referenzfahrt erfolgt.")
        note.setWordWrap(True); layout.addWidget(note)

    def refresh_ports(self, preferred):
        wanted = preferred or (self.port.currentData() if hasattr(self,"port") else None)
        if not hasattr(self,"port"): self.port = QComboBox()
        self.port.clear()
        ports = sorted(list_ports.comports(), key=lambda p:p.device)
        for p in ports: self.port.addItem(f"{p.device} — {p.description}",p.device)
        if not ports: self.port.addItem("/dev/ttyUSB0","/dev/ttyUSB0")
        if wanted:
            idx = self.port.findData(wanted)
            if idx >= 0: self.port.setCurrentIndex(idx)

    @Slot()
    def toggle_connection(self):
        if self.reader and self.reader.isRunning():
            self.reader.stop(); self.reader=None
            self.connect_btn.setText("Verbinden")
            return
        port = self.port.currentData() or "/dev/ttyUSB0"
        self.ts.clear(); self.actual.clear(); self.target.clear(); self.t0=time.monotonic()
        self.reader=Reader(port,38400,self.slave.value(),self.interval.value())
        self.reader.sample.connect(self.update_sample)
        self.reader.status.connect(self.status.setText)
        self.reader.error.connect(self.show_error)
        self.reader.start()
        self.connect_btn.setText("Trennen")

    @Slot(str)
    def show_error(self, msg):
        self.status.setText("Fehler: "+msg)
        self.connect_btn.setText("Verbinden")
        QMessageBox.warning(self,"Modbus-Verbindung",msg)

    @Slot(dict)
    def update_sample(self,d):
        t=time.monotonic()-self.t0
        self.ts.append(t); self.actual.append(d["position_mm"]); self.target.append(d["position_target_mm"])
        self.curve_a.setData(list(self.ts),list(self.actual))
        self.curve_t.setData(list(self.ts),list(self.target))
        states={1:"Stillstand",2:"Ankunft"}
        self.labels["position"].setText(f'{d["position_mm"]:.3f} mm')
        self.labels["target"].setText(f'{d["position_target_mm"]:.3f} mm')
        self.labels["rpm"].setText(f'{d["rpm_actual"]} U/min')
        self.labels["rpm_target"].setText(f'{d["rpm_target"]} U/min')
        self.labels["deviation"].setText(f'{d["deviation_counts"]} Schritte')
        self.labels["state"].setText(states.get(d["status"],f'Status {d["status"]}'))
        self.labels["voltage"].setText(str(d["voltage_register"]))
        self.labels["raw"].setText(f'{d["position_actual_raw"]} / 3999')
        if self.csv_writer:
            self.csv_writer.writerow(d); self.csv_file.flush()

    @Slot()
    def toggle_csv(self):
        if self.csv_writer:
            self.csv_file.close(); self.csv_file=self.csv_writer=None
            self.csv_btn.setText("CSV-Aufzeichnung starten"); return
        path,_=QFileDialog.getSaveFileName(self,"CSV speichern",str(Path.home()/"jss57p2n_live.csv"),"CSV (*.csv)")
        if not path:return
        self.csv_file=open(path,"w",newline="",encoding="utf-8")
        fields=["timestamp","status","rpm_actual","rpm_target","position_actual_raw","position_target_raw",
                "position_unwrapped","position_mm","position_target_mm","unknown_05","voltage_register",
                "pulses_per_rev","deviation_counts"]
        self.csv_writer=csv.DictWriter(self.csv_file,fieldnames=fields); self.csv_writer.writeheader()
        self.csv_btn.setText("CSV-Aufzeichnung stoppen")

    def closeEvent(self,event):
        if self.reader and self.reader.isRunning(): self.reader.stop()
        if self.csv_file:self.csv_file.close()
        event.accept()

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--port",default=None)
    args=ap.parse_args()
    app=QApplication(sys.argv)
    w=Window(args.port); w.show()
    sys.exit(app.exec())

if __name__=="__main__": main()
