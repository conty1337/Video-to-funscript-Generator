# F21S / JMC JSS57P2N – Entwurf ESP32-Steuerung (PUL/DIR) mit Encoder-Rückmeldung

Stand: 28.11.2026 · Status: **Entwurf, nichts davon ist gebaut oder getestet.**

Kennzeichnung: **(H)** Herstellerangabe (aus unseren Unterlagen, Datenblatt liegt Claude nicht vor) ·
**(G)** gemessen/getestet · **(V)** Vermutung · **prüfen** = im JSS57P2N-Datenblatt bzw. am Gerät klären.

Vorgaben: keine Motorbewegung über PUL/DIR, kein Umbau, bestehende Funktionen bleiben. Die
Bluetooth-Steuerung (XHZY-40-Platine) bleibt Vergleichs- und Rückfallebene. An PUL/DIR hängt
**entweder** die Originalplatine **oder** der ESP32, nie beide.

Grundlagen aus den Messungen: [Abschnitt „Messergebnisse“](#messergebnisse-grundlage).

---

## 1. Endschalter: wo lässt er sich auslesen?

| Weg | Stand | Bewertung |
|---|---|---|
| Originalplatine per Bluetooth, Register 0x54 | (G) 0 -> 1 bei Ankunft unten; ca. 135 ms pro Abfrage | geht heute ohne Umbau, aber langsam: Vergleich, nicht für Referenzfahrt. 0x54 gehört zur **XHZY-40-Platine**, nicht zum Motor. |
| JMC-Treiber per RS232 | (G) in Input 0x00..0x07 nichts Sensor-artiges; (G) am Motor nur PUL/DIR/ENA und RS232 bekannt | **kein Endschalter-Eingang bekannt.** prüfen: Home-/Referenzeingang laut Datenblatt? |
| separater Eingang am ESP32 | (V) Gabellichtschranke an 3-poliger Klemme (−, Signal, +) der Platine | **empfohlen:** Sensorsignal über Optokoppler einlesen |

Zuerst messen, ohne umzuklemmen (Platine an, Multimeter an der Sensorklemme):
1. Spannung + gegen −  -> Sensorversorgung (5/12/24 V?)
2. Signal gegen −, Lichtschranke frei und unterbrochen -> NPN, PNP oder Push-Pull, Pegel

---

## 2. Absolute Positionsverwaltung

Grundsatz: **eine absolute Ganzzahl in Impulsen** (`pos_pulses`). Ziele immer absolut; Strecke =
`ziel - pos_pulses`, nur Ganzzahlen. Die Summierung der Originalfirmware (ca. 0,03 mm pro
gleichgerichteter Fahrt, siehe Messergebnisse) kann so nicht entstehen.

| Größe | Wert | Quelle |
|---|---|---|
| 1 mm | 16 Impulse (DIP 1600/U) = 40 Encoder-Zählschritte | (G) |
| Encoder je Impuls | 2,5 Zählschritte | (G) 4000/1600 |
| Hub | 0..140 mm = 0..2240 Impulse | (G) |
| Software-Endlagen | 2..138 mm (32..2208 Impulse) | Vorschlag |
| Nullpunkt | Flanke der Lichtschranke bei langsamer Abwärtsfahrt | nach Homing = 0 mm |

Plausibilität mit dem Encoder (Modbus Input 0x03, Umläufe mitzählen wie im Live-Monitor):
- erwartet: `enc_ist ≈ enc_null + pos_pulses × 2,5`
- Abweichung > 0,5 mm (20 Zählschritte): Warnung
- Abweichung > 2 mm (80 Zählschritte) oder > 1 mm länger als 100 ms: **Fehler** -> Stopp, neue Referenzfahrt
- (G) bisherige Regelabweichung im Treiber beim Fahren < 10 Zählschritte (< 0,25 mm)

Tempo/Beschleunigung (Startwerte, bewusst niedrig):
- (G) Originalsteuerung: voller Hub frühestens ca. 200 ms ≈ 700 mm/s Mittel ≈ 11 kHz
- Start: **300 mm/s** (4,8 kHz), **3000 mm/s²**; erst nach Tests erhöhen

---

## 3. ESP32 und PUL/DIR

### Architektur in zwei Stufen

```
Stufe 1 (zuerst)                                Stufe 2 (später)
 Linux-PC                                        Linux-PC
  ├─ USB ─ ESP32 (CP2102): TCode, Status          └─ USB ─ ESP32: TCode, Status
  │          └─ PUL/DIR/ENA ─▶ JSS57P2N                     ├─ PUL/DIR/ENA ─▶ JSS57P2N
  │          └─ Lichtschranke, Not-Aus-Rückmeldung          ├─ Lichtschranke, Not-Aus
  └─ USB ─ Waveshare RS232 ─▶ JSS57P2N (Modbus)              └─ UART2 ─ isol. RS232 ─▶ JSS57P2N
     (Live-Monitor/Encoder-Check am PC, vorhanden)              (Encoder-Check im ESP32)
```

- Stufe 1 nutzt Vorhandenes (Waveshare, `tools/jss57p2n_modbus_scan.py`, `tools/jss57p2n_live_monitor.py`); ESP32 macht Bewegung, Endlagen, Not-Aus.
- Stufe 2: Encoder-Check im ESP32, greift auch wenn der PC hängt.
- App-Anbindung: TCode über USB (z. B. `L0500I200`), in der App schon vorhanden (Gerät-Fenster, Art „TCode“). ESP32 rechnet `L0` 0..9999 auf 2..138 mm um.

### Pinbelegung ESP32-WROOM-32 (38 Pins)

Vermeidet Strapping-Pins (0, 2, 5, 12, 15) und Pins mit Boot-Signalen (1, 3, 14).

| Signal | GPIO | Richtung | Hinweis |
|---|---|---|---|
| PUL | 26 | Ausgang | über 74AHCT125 |
| DIR | 27 | Ausgang | über 74AHCT125 |
| ENA | 33 | Ausgang | über 74AHCT125; **prüfen:** Polarität (bei vielen JMC-Treibern sperrt aktives ENA) |
| ALM | 34 | Eingang | nur Eingang, Pull-up 10 kΩ an 3,3 V |
| PEND | 35 | Eingang | wie ALM |
| Lichtschranke | 36 (VP) | Eingang | über Optokoppler, Pull-up |
| Not-Aus-Rückmeldung | 39 (VN) | Eingang | über Optokoppler |
| UART2 RX/TX | 16/17 | – | nur Stufe 2, zum isolierten RS232-Wandler |
| USB | UART0 (CP2102) | – | TCode/Status zum PC |

ALM/PEND: an unserem Motor bisher **nicht gefunden** (nur PUL/DIR/ENA, RS232). prüfen, ob vorhanden; sonst ersetzen Modbus-Status und Encoder-Check sie.

### Schaltplan (Signalteil)

```
 ESP32 (3,3 V)            74AHCT125 (an 5 V)           JSS57P2N Steuereingänge (Optokoppler im Treiber, prüfen)
 GPIO26 ──────────────▶ 1A   1Y ───────── R1* ─────▶ PUL+
 GPIO27 ──────────────▶ 2A   2Y ───────── R2* ─────▶ DIR+
 GPIO33 ──────────────▶ 3A   3Y ───────── R3* ─────▶ ENA+
 GND (ESP32) ─────────▶ GND, /OE ───────────────────▶ PUL−, DIR−, ENA−
 5 V (ESP32-VIN) ─────▶ VCC (+100 nF)                   * R nur, wenn das Datenblatt bei 5 V einen Vorwiderstand verlangt

 Lichtschranke-Signal ──[R]──▶ Optokoppler-LED ──▶ Transistor ──▶ GPIO36 (Pull-up 10 kΩ an 3,3 V)   (Pegel erst messen)
 Not-Aus 2. Öffner ─────[R]──▶ Optokoppler-LED ──▶ Transistor ──▶ GPIO39 (Pull-up 10 kΩ an 3,3 V)
 ALM / PEND (falls vorhanden, meist offener Kollektor) ──▶ GPIO34 / 35 (Pull-up 10 kΩ an 3,3 V); Bezug prüfen
```

- Trennung: (V) Steuereingänge (H: 5–24 V) haben üblicherweise eingebaute Optokoppler (prüfen) -> ESP32-Seite vom 36-V-Teil getrennt; PUL−/DIR−/ENA− nur an ESP32-Masse, nie an Motormasse. **RS232 ist nicht isoliert** (H) -> isolierter Wandler Pflicht (Stufe 1 Waveshare, Stufe 2 z. B. mit ADM3251E).
- 74AHCT125: 3,3-V-taugliche Eingänge, 5-V-Ausgang, genug Strom für die Optokoppler-LEDs (prüfen: Eingangsstrom, typisch 7–16 mA), weit schneller als 200 kHz. **Kein PC817 im Impulspfad**; für Lichtschranke/Not-Aus-Rückmeldung (langsam) ist PC817 in Ordnung.
- Frequenz: Bedarf 4,8 kHz (300 mm/s) bis 11 kHz (700 mm/s); (H) Treiber bis 200 kHz. Impulse per Hardware (RMT/MCPWM, z. B. Bibliothek FastAccelStepper) mit Rampen.

### Komponentenliste

| Teil | Zweck | Stand |
|---|---|---|
| ESP32-WROOM-32 DevKit | Controller | vorhanden |
| Waveshare isol. USB-RS232/485 (B) | Modbus Stufe 1 | vorhanden |
| 74AHCT125 (DIP-14) + 100 nF | PUL/DIR/ENA-Treiber | kaufen |
| 2–3 Optokoppler (PC817 oder 6N137) + Widerstände | Lichtschranke, Not-Aus-Rückmeldung | kaufen, Widerstände nach Sensorpegel |
| Widerstände 10 kΩ | Pull-ups | kaufen |
| Not-Aus-Pilztaster, 2 Öffner | Not-Aus | kaufen |
| DC-Relais/Schütz ≥ 48 V / 10 A (zwangsgeführt ideal) | trennt 36-V-Versorgung | kaufen, nach Stromaufnahme wählen |
| Sicherung 36-V-Leitung | Schutz | kaufen |
| Steckklemmen 2,5 mm passend zum Motor | Anschluss | bestellt |
| Stufe 2: isolierter RS232-Wandler (z. B. ADM3251E) | Modbus am ESP32 | später |

---

## 4. Sicherheitskonzept

| Fall | Reaktion |
|---|---|
| Not-Aus (Hardware) | 1. Öffner trennt die **36-V-Motorversorgung** über das Relais; 2. Öffner meldet „gedrückt“ an GPIO39, ESP32 sperrt alle Befehle. **ENA allein ist kein Not-Aus.** Wiederanlauf: entriegeln **und** neue Referenzfahrt. |
| Software-Endlagen | jedes Ziel auf 2..138 mm begrenzen, bevor geplant wird; ohne Referenzfahrt keine Fahrbefehle |
| Verbindungsabbruch PC | während einer Fahrt keine Befehle mehr: abbremsen (Rampe), stehen bleiben; Port zu/USB weg: Stopp, nach 2 s ENA aus. Videopause (keine Befehle, Stillstand) ist **kein** Fehler. |
| Encoder-/Modbus-Fehler | keine Antwort > 100 ms, CRC-Fehler in Folge, Sprung > halbe Umdrehung: Position **unsicher** -> Stopp, ENA aus, Referenzfahrt nötig |
| Unerwartete Bewegung | Encoder > 1 mm ohne Impulse, gegen Fahrtrichtung, oder Soll/Ist > 2 mm -> Fehler, Stopp, ENA aus |
| ALM (falls vorhanden) | sofort Impulse stopp, ENA aus, Fehler |
| ESP32 hängt | Hardware-Watchdog; nach Neustart alle Ausgänge aus (ENA gesperrt), Referenzfahrt nötig |

### Ablauf Referenzfahrt

```
 START ──▶ Not-Aus frei? ──nein──▶ FEHLER
             │ja
             ▼
   Lichtschranke schon aktiv? ──ja──▶ 10 mm langsam nach oben (5 mm/s)
             │nein                         │
             ▼◀────────────────────────────┘
   langsam nach unten (5 mm/s), max. 150 mm Weg, max. 35 s
             │
   Sensor aktiv? ──nein (Weg/Zeit überschritten)──▶ FEHLER „Endschalter nicht gefunden“
             │ja
             ▼
   stoppen ▶ 3 mm nach oben ▶ sehr langsam (1 mm/s) nach unten bis Flanke
             │
             ▼
   pos_pulses = 0, Encoder-Nullpunkt merken
             ▼
   auf 2 mm fahren ▶ Sensor wieder frei? ──nein──▶ FEHLER
             │ja
             ▼
          BEREIT
```

### Zustände

```
 AUS ─▶ REFERENZFAHRT ─▶ BEREIT ⇄ FÄHRT
           │               │       │
           └──────┬────────┴───────┘
                  ▼
                FEHLER ── Ursache behoben + Bestätigung ──▶ REFERENZFAHRT
 Not-Aus aus jedem Zustand ─▶ NOT-AUS ── entriegelt ──▶ AUS
```

---

## 5. Offene Punkte

Im Datenblatt prüfen:
- Eingangsstrom/Vorwiderstand PUL/DIR/ENA bei 5 V
- ENA-Polarität
- ALM/PEND vorhanden?
- Home-/Referenzeingang vorhanden?
- Mindestpulsbreite, DIR-Vorlaufzeit vor PUL
- Stromaufnahme bei 36 V (Relais, Sicherung)

Am Gerät messen:
- Sensorversorgung und Signalpegel der Lichtschranke
- Lage der Lichtschranke zur mechanischen Endlage

---

## Messergebnisse (Grundlage)

RS232/Modbus zum JSS57P2N (G): 38400 Baud, 8N1, Slave 1; Motor RX -> Adapter TXD, Motor TX -> Adapter RXD,
GND–GND, 5 V frei; Pegel −6,68 V / −6,53 V (echtes RS232); Abfrage ca. alle 16 ms.

Input-Register (Funktion 04), nur 0x00..0x07 echt:

| Register | Bedeutung |
|---|---|
| 0x00 | Statuswert, **keine** zuverlässige Stillstandsanzeige (in Haltephasen 0, 1 oder 2) |
| 0x01 / 0x02 | Ist-/Soll-Drehzahl U/min (V, Gegenprobe 129 vs. 131) |
| 0x03 / 0x04 | Ist-/Soll-Winkel 0..3999 innerhalb einer Umdrehung (V, gut gestützt) |
| 0x05 / 0x06 / 0x07 | 2999 (unklar) / 36 (V: Versorgung) / 1600 (V: Impulse/U) |

Holding-Register 0x00..0x22 sind Einstellungen (ändern sich nicht); 0x1E/0x1F sind **nicht**
„Parameter 30/31 absolute Position“ der Anleitung.

Mechanik (G): voller Hub 140 mm (Lineal) = 5600 Encoder-Zählschritte = 1,4 Umdrehungen = 2240 Impulse;
40 Zählschritte/mm, 16 Impulse/mm, 1 Umdrehung = 100 mm. Hin und zurück ohne Schrittverlust.

Bluetooth-Positionsmodell der Originalplatine (G, live3..live6, beide Richtungen):

| BT | 0 | 10 | 20 | 30 | 40 | 50 | 60 | 70 | 80 | 90 | 100 | 110 | 120 | 130 | 140 | 150 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| mm | 0 | 10 | 27 | 36 | 44 | 53 | 62 | 70 | 79 | 88 | 96 | 105 | 114 | 122 | 131 | 140 |

- Ab BT 20: `mm = 10 + floor(BT × 13/15)`; BT 0 und 10 sind Sonderfälle; Sprung 10 -> 20 = 17 mm reproduzierbar
- Richtungsunterschied ca. 0,05 mm; Ruhe-Streuung < 0,01 mm
- (V, stark gestützt) Firmware rechnet relativ: jede Fahrt endet ca. 0,03 mm weiter in Fahrtrichtung;
  15 gleichgerichtete Schritte = ±0,5 mm, hin und zurück hebt sich auf
