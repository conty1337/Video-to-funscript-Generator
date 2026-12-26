# F21S / JMC JSS57P2N – Entwurf ESP32-Steuerung (PUL/DIR) mit Encoder-Rückmeldung

Stand: 28.11.2026, überarbeitet nach technischer Prüfung (siehe [Änderungsprotokoll](#änderungsprotokoll)) ·
Status: **Entwurf, nichts davon ist gebaut oder getestet. Die Signal-Ausgangsstufe ist NICHT freigegeben.**

Kennzeichnung: **(H)** Herstellerangabe (JSS57P2N Instruction manual, 10 Seiten, liegt jetzt vor) ·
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
| JMC-Treiber per RS232 | (G) in Input 0x00..0x07 nichts Sensor-artiges; (H) Steuerklemme hat nur PUL, DIR, ENA, PEND, ALM | **kein Endschalter-Eingang** (laut Handbuch keiner vorhanden) |
| separater Eingang am ESP32 | (V) Gabellichtschranke an 3-poliger Klemme (−, Signal, +) der Platine | **empfohlen:** Sensorsignal über Optokoppler einlesen |

### Bisherige Messungen an der Lichtschranke (XHZY-40-Platine eingeschaltet, nichts umgeklemmt)

| Messung | Ergebnis |
|---|---|
| Rot gegen Gelb/Grün | 1,2146 V (G) |
| Schwarz gegen Gelb/Grün, Licht unterbrochen | ca. 4,97 V (G) |
| Schwarz gegen Gelb/Grün, Licht frei | ca. 0,1685 V (G) |
| Gelb und Grün | beide Masse (G) |

Deutung (V, plausibel, nicht bestätigt): **keine fertige Sensorplatine mit Versorgung, sondern eine
„nackte“ Gabellichtschranke** (IR-LED + Fototransistor), beschaltet von der XHZY-40-Platine:
- Rot = Anode der IR-LED; 1,21 V ist typisch für die Durchlassspannung einer IR-LED, der Vorwiderstand
  sitzt dann auf der Platine. Es ist also **keine Versorgungsspannung** (die frühere Annahme
  „5/12/24 V“ ist damit hinfällig).
- Schwarz = Kollektor des Fototransistors mit Pull-up auf ca. 5 V auf der Platine; Gelb/Grün =
  LED-Kathode und Emitter an Masse.
- Pegel: **Licht frei -> ca. 0,17 V (low)**, **Licht unterbrochen -> ca. 4,97 V (high)**.

Folgen für den ESP32 (V):
- Das Signal ist ein 5-V-Signal: **nicht direkt** an einen ESP32-Eingang (nicht 5-V-tolerant).
- Parallel mitlesen, solange die Platine angeschlossen ist: nur hochohmig und getrennt (z. B. über
  Optokoppler oder Spannungsteiler/Komparator), damit die Platine nicht beeinflusst wird.
- Ersetzt der ESP32 später die Platine, braucht er selbst einen LED-Vorwiderstand und einen Pull-up
  für den Fototransistor (Werte noch offen).

Noch offen: Welcher Zustand (frei/unterbrochen) entspricht der **unteren Endlage**? Wie weit liegt der
Schaltpunkt über dem mechanischen Anschlag? (siehe offene Fragen)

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

- **Stufe 1 = kontrollierter Entwicklungs- und Testbetrieb.** Modbus läuft über den Waveshare-Adapter
  **am PC** (vorhandene Tools `tools/jss57p2n_modbus_scan.py`, `tools/jss57p2n_live_monitor.py`).
  Der ESP32 erzeugt PUL/DIR/ENA, prüft Software-Endlagen, Lichtschranke und Not-Aus-Rückmeldung,
  **kann die Encoderwerte aber nicht selbst überwachen**: er sieht sie nicht. Encoder-Plausibilität,
  Schleppfehler- und Bewegungsüberwachung (Abschnitt 2 und 4) laufen in Stufe 1 nur am PC und nur,
  solange PC und Monitor laufen. Deshalb nur unter Aufsicht, mit Hand am Not-Aus, kleinen Wegen und
  niedrigen Geschwindigkeiten; kein unbeaufsichtigter Betrieb.
- **Stufe 2:** isolierte RS232-Verbindung **direkt am ESP32** (UART2). Erst damit überwacht der ESP32
  den Encoder autonom (greift auch, wenn PC oder USB ausfallen). Voraussetzung für Normalbetrieb.
- App-Anbindung: TCode über USB (z. B. `L0500I200`), in der App schon vorhanden (Gerät-Fenster, Art „TCode“). ESP32 rechnet `L0` 0..9999 auf 2..138 mm um.

### Option C: Fahren über Modbus statt PUL/DIR (H, ungetestet)

Der Treiber hat laut Handbuch eine **eigene Fahrfunktion** mit Trapez-Rampen: Ziel (Parameter 26/27),
Höchsttempo (24/25), Beschleunigung/Bremsen (20–23), absolut/inkrementell (29) und Befehl (28:
1 Position, 2 Dauerlauf, 3 abbremsen, 4 sofort stopp); die Position zählt er in 30/31 mit.
- Vorteil: **keine Ausgangsstufe, keine Signalwandler**; nur der isolierte RS232-Wandler (Stufe 2).
  Absolute Positionen und Rampen macht der Treiber selbst.
- Offen: ob ein neues Ziel während einer Fahrt sauber übernommen wird (für Funscripts nötig), wie
  schnell Ziele bei 38400 Baud geschickt werden können, ob sich die Baudrate erhöhen lässt.
- Benötigt **Schreibzugriffe** (Funktion 06/16). Bisher ist alles nur lesend; Schreibtests nur nach
  eigener Freigabe, streng begrenzt, **nie Parameter 33 (Speichern) oder 34 (Werkseinstellung)**, vorher
  alle Parameter sichern (Backup liegt als jss57_backup.csv vor).
- Nicht gleichzeitig mit PUL/DIR der Originalplatine fahren.

### Pinbelegung ESP32-WROOM-32 (38 Pins)

Vermeidet Strapping-Pins (0, 2, 5, 12, 15) und Pins mit Boot-Signalen (1, 3, 14).

| Signal | GPIO | Richtung | Hinweis |
|---|---|---|---|
| PUL | 26 | Ausgang | über Ausgangsstufe (noch offen, siehe unten) |
| DIR | 27 | Ausgang | über Ausgangsstufe |
| ENA | 33 | Ausgang | über Ausgangsstufe; Polarität siehe unten (Parameter 14 = 1: **Strom durch ENA sperrt den Motor**) |
| Freigabe Ausgangsstufe | 32 | Ausgang | sperrt die Ausgangsstufe, bis die Firmware bereit ist (siehe „Sicherer Startzustand“) |
| ALM (optional) | 34 | Eingang | nur Eingang, Pull-up 10 kΩ an 3,3 V; nur falls am Motor vorhanden |
| PEND (optional) | 35 | Eingang | wie ALM |
| Lichtschranke | 36 (VP) | Eingang | über Optokoppler, Pull-up |
| Not-Aus-Rückmeldung | 39 (VN) | Eingang | über Optokoppler |
| UART2 RX/TX | 16/17 | – | nur Stufe 2, zum isolierten RS232-Wandler |
| USB | UART0 (CP2102) | – | TCode/Status zum PC |

ALM/PEND: **laut Handbuch vorhanden** (H) – Steuerklemme Pin 7/8 PEND+/−, Pin 9/10 ALM+/−, beide
Ausgänge mit offenem Kollektor (Optokoppler). Polarität laut Parameter 15/19 (gelesen 0): Alarm bzw.
„Position erreicht“ = Optokoppler leitet. Am **konkreten Motor bisher nicht gesehen** (nur PUL/DIR/ENA
beachtet) -> **prüfen, ob die Klemme 10 Pins hat.** Bis dahin bleiben sie optional; Modbus-Status
(0x00) ersetzt sie nicht, weil er laut Messung keine zuverlässige Anzeige ist.

**ENA-Polarität (H + G):** Parameter 14 „Enable level polarity“, gelesen **1**. Laut Handbuch bedeutet
1: Freigabe gilt, wenn der ENA-Optokoppler **nicht** leitet. Passt zur Beobachtung (G): ENA ist
unbeschaltet und der Motor läuft. Folgen:
- Motor sperren = Strom durch ENA (10 mA) schicken.
- **Fällt die Ansteuerung aus (ESP32 aus, Leitung ab), bleibt der Motor freigegeben.** ENA ist damit
  kein sicherer Abschaltweg; der Not-Aus über das Trennen der 36 V bleibt Pflicht.
- Parameter 14 auf 0 zu stellen würde das umkehren (Freigabe nur bei Strom), wäre ein Schreibzugriff
  und ändert das Verhalten der Originalplatine-Verkabelung -> nur nach eigener Entscheidung.

### Ausgangsstufe PUL/DIR/ENA – **nicht freigegeben**

Herstellerangaben (H, Handbuch): Logikeingangsstrom **„10 mA, 7–16 mA, empfohlen 10 mA“**; Steuereingänge
„Support 5–24 V“; Pulsfrequenz 0–200 kHz. **Die interne Eingangsschaltung ist damit nicht eindeutig
geklärt:** Das einzige Schaltbild im Handbuch („Typical wiring diagram“) zeigt einen internen Widerstand R
vor jeder Optokoppler-LED, ist aber mit **„iSS57-20“** beschriftet, also einer anderen Baureihe. Es wird
**nicht ungeprüft übernommen**; ein Widerstandswert ist nicht angegeben. Mindestpulsbreite und
DIR-Vorlaufzeit nennt das Handbuch nicht.

Sichere Messung zur Klärung (Vorschlag, ohne Bewegung): **Treiber ausgeschaltet**, am freien
ENA-Eingang 5 V über ein Multimeter (mA) in Reihe anlegen -> Strom I; daraus innerer Widerstand ≈
(5 V − ca. 1,2 V) / I. Die Eingangsseite ist vom Leistungsteil getrennt, ohne Versorgung bewegt sich nichts.

**Variante A – Logikpuffer 74AHCT125 (bisheriger Vorschlag, nicht freigegeben)**

```
 ESP32 GPIO26/27/33 ──▶ 74AHCT125 (an 5 V) ──▶ ggf. Vorwiderstand ──▶ PUL+/DIR+/ENA+
 ESP32 GND ─────────────────────────────────────────────────────────▶ PUL−/DIR−/ENA−
```

- Offen: Die **garantierte** Ausgangsbelastbarkeit des 74AHCT125 bei 10–16 mA je Ausgang und der
  dann verbleibende Ausgangspegel sind im Datenblatt des konkret verwendeten Bausteins zu prüfen
  (alle Ausgänge gleichzeitig, Erwärmung, Pegelabfall).
- **Ungeeignet ist die bisher gezeigte dauerhaft aktive `/OE`-Beschaltung (`/OE` fest an GND).**
  Dann sind die Ausgänge ab dem Einschalten aktiv, auch während der ESP32 bootet und seine Pins
  noch undefiniert sind. Siehe „Sicherer Startzustand“.

**Variante B – Transistor-Ausgangsstufe (Alternative, noch nicht dimensioniert)**

Je Signal (PUL, DIR, ENA) ein Schalttransistor, der den Eingangsstrom aus der 5-V-Versorgung
(oder einer anderen geeigneten Spannung im zulässigen Bereich) schaltet; der ESP32-Pin steuert
nur die Basis bzw. das Gate. Vorteile: Strom unabhängig von der Treibfähigkeit eines Logik-ICs,
definierter Strom über den Vorwiderstand. Zu klären vor einer Festlegung:
- Typ (NPN/N-MOSFET, Low-Side oder High-Side) passend zur noch ungeklärten Eingangsschaltung
- Schaltgeschwindigkeit für PUL (Flanken bei der benötigten Frequenz, siehe unten)
- Vorwiderstände für 10 mA (empfohlen), **keine Werte festgelegt**
- Ruhezustand: Ausgang muss beim Booten und bei offenem ESP32-Pin sicher „aus“ sein (Pull-down an Basis/Gate)

**Sicherer Startzustand (gilt für jede Variante)**

- Die Ausgangsstufe ist beim Einschalten und während des Bootens **gesperrt**:
  - Variante A: `/OE` über Pull-up auf „gesperrt“, Freigabe nur durch GPIO32 nach erfolgreichem Start
  - Variante B: Pull-downs an Basis/Gate, sodass kein Strom fließt, solange der ESP32 nicht aktiv treibt
- ENA: bei Parameter 14 = 1 bedeutet „kein Strom“ = Motor **frei**. Ein gesperrter Ruhezustand ist mit
  ENA allein also **nicht** erreichbar, solange die Ausgangsstufe aus ist (siehe ENA-Polarität oben);
  sicherer Halt beim Start kommt dann nur über „keine Impulse“ plus Not-Aus/Leistungstrennung.
- Freigabe erst, wenn Firmware läuft, Not-Aus frei ist und die Referenzfahrt beginnt

**Übrige Eingänge (unverändert, langsame Signale)**

```
 Lichtschranke-Signal ──[R]──▶ Optokoppler-LED ──▶ Transistor ──▶ GPIO36 (Pull-up 10 kΩ an 3,3 V)   (Pegel erst messen)
 Not-Aus 2. Öffner ─────[R]──▶ Optokoppler-LED ──▶ Transistor ──▶ GPIO39 (Pull-up 10 kΩ an 3,3 V)
 ALM / PEND (optional, nur falls vorhanden) ──▶ GPIO34 / 35 (Pull-up 10 kΩ an 3,3 V); Bezug prüfen
```

- Trennung: (V) Die Steuereingänge haben vermutlich eingebaute Optokoppler (H: 5–24 V, 10–16 mA
  passen dazu), **bestätigt ist die interne Schaltung nicht**. Erst nach Klärung gilt: PUL−/DIR−/ENA−
  nur an ESP32-Masse, nie an Motormasse. **RS232 ist nicht isoliert** (H) -> isolierter Wandler
  Pflicht (Stufe 1 Waveshare am PC, Stufe 2 isolierter Wandler am ESP32, z. B. mit ADM3251E).
- **Kein PC817 im Impulspfad**; für Lichtschranke/Not-Aus-Rückmeldung (langsam) ist PC817 in Ordnung.
- Frequenz: Bedarf 4,8 kHz (300 mm/s) bis 11 kHz (700 mm/s); (H) Treiber bis 200 kHz. Impulse per
  Hardware (RMT/MCPWM, z. B. Bibliothek FastAccelStepper) mit Rampen. Die gewählte Ausgangsstufe muss
  mindestens den tatsächlich genutzten Frequenzbereich sauber schalten.

### Komponentenliste

| Teil | Zweck | Stand |
|---|---|---|
| ESP32-WROOM-32 DevKit | Controller | vorhanden |
| Waveshare isol. USB-RS232/485 (B) | Modbus Stufe 1 | vorhanden |
| Ausgangsstufe PUL/DIR/ENA: 74AHCT125 (Variante A) **oder** 3 Transistoren + Widerstände (Variante B) | Signalaufbereitung | **noch nicht kaufen**, erst nach Klärung der Eingangsschaltung |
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
| Encoder-/Modbus-Fehler (Stufe 2; in Stufe 1 nur am PC) | keine Antwort > 100 ms, CRC-Fehler in Folge, Sprung > halbe Umdrehung: Position **unsicher** -> Stopp, ENA aus, Referenzfahrt nötig |
| Unerwartete Bewegung (Stufe 2; in Stufe 1 nur am PC) | Encoder > 1 mm ohne Impulse, gegen Fahrtrichtung, oder Soll/Ist > 2 mm -> Fehler, Stopp, ENA aus |
| ALM (laut Handbuch vorhanden, am Motor prüfen) | sofort Impulse stopp, ENA sperren, Fehler. Hinweis: Schleppfehler-Alarm erst ab Parameter 10 = 4000 Zählschritte (= 100 mm), also viel zu spät als alleinige Überwachung |
| ESP32 hängt / bootet | Hardware-Watchdog; Ausgangsstufe ist beim Einschalten und Booten gesperrt (siehe „Sicherer Startzustand“); nach Neustart ENA gesperrt, Referenzfahrt nötig |

### Ablauf Referenzfahrt

```
 START ──▶ Not-Aus frei? ──nein──▶ FEHLER
             │ja
             ▼
   Lichtschranke meldet „unten“? ──ja──▶ 10 mm langsam nach oben (5 mm/s)
             │nein                              │
             ▼◀─────────────────────────────────┘
   langsam nach unten (5 mm/s), max. Suchweg S_max (siehe unten), max. Zeit S_max / 5 mm/s + 2 s
             │
   Sensor meldet „unten“? ──nein (Weg/Zeit überschritten)──▶ FEHLER „Endschalter nicht gefunden“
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

**Suchweg begrenzen (Korrektur):** Der frühere Wert „max. 150 mm“ war **unzulässig**: er ist länger
als der gemessene mechanische Hub von 140 mm. Startet die Referenzfahrt oben und wird der Sensor nicht
erkannt, würde der Antrieb gegen den unteren Anschlag fahren.
- `S_max = Hub − Abstand Schaltpunkt über unterem Anschlag`, also **höchstens 140 mm**, sobald der
  Abstand gemessen ist entsprechend weniger. Bis zur Messung gilt S_max **nicht** als freigegeben.
- Da die Startposition vor dem Homing unbekannt ist, kann auch ein korrekter S_max am Anschlag enden,
  wenn der Sensor ausfällt. Darum zusätzlich:
  - Referenzfahrt nur mit niedriger Geschwindigkeit (5 mm/s, Feinsuche 1 mm/s)
  - in Stufe 1 nur unter Aufsicht mit Hand am Not-Aus (der ESP32 sieht den Encoder nicht)
  - in Stufe 2 Abbruch, sobald der Encoder einen Stillstand trotz Impulsen bzw. eine Soll/Ist-Abweichung
    > 1 mm zeigt (Anschlag oder Blockade)
- „Sensor wieder frei bei 2 mm“ setzt voraus, dass der Schaltpunkt unterhalb von 2 mm liegt. Das ist
  **nicht bestätigt**; der Prüfschritt wird erst nach der Messung des Schaltpunkts festgelegt.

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

## 5. Offene technische Fragen

Ausgangsstufe und Eingänge des JSS57P2N:
1. Interne Eingangsschaltung von PUL/DIR/ENA: interner Vorwiderstand? Optokoppler-Typ? Gemeinsame
   Anode/Kathode oder getrennt? (aus der JSS57P-Unterlage nicht eindeutig; keine Übernahme von
   Schaltbildern anderer JMC-Baureihen)
2. Damit: benötigter Vorwiderstand für 10 mA bei 5 V (oder höherer Spannung)
3. Garantierte Ausgangsbelastbarkeit des konkret verwendeten 74AHCT125 bei 10–16 mA je Ausgang
   (Variante A) bzw. Transistortyp, Schaltgeschwindigkeit, Widerstände (Variante B)
4. ~~ENA-Polarität~~ -> geklärt: Parameter 14 = 1, Strom durch ENA sperrt (H + G)
5. Mindestpulsbreite und DIR-Vorlaufzeit vor PUL (im Handbuch nicht angegeben)
6. ALM/PEND laut Handbuch vorhanden (offener Kollektor): am konkreten Motor vorhanden/beschaltet?
   Bezugspotential und maximaler Strom/Spannung der Ausgänge (nicht angegeben)
7. ~~Home-/Referenzeingang~~ -> laut Handbuch keiner (H)
12. DIP S1: bedeutet „unten“ = OFF? Dann 25 ms Impulsfilter statt 3 ms (V, aus 1600 Impulse/U abgeleitet)
13. Option C (Fahren über Modbus): übernimmt der Treiber ein neues Ziel mitten in der Fahrt? Wie schnell
    lassen sich Ziele bei 38400 Baud schicken? (nur mit freigegebenen Schreibtests klärbar)
8. Stromaufnahme bei 36 V (Relais, Sicherung)

Am Gerät messen (ohne Umbau):
9. Lichtschranke: welcher Zustand (frei/unterbrochen) bedeutet „unten“? Vorwiderstand der IR-LED und
   Pull-up des Fototransistors auf der XHZY-40-Platine (Werte)? (Pegel bereits gemessen, Abschnitt 1)
10. Abstand des Schaltpunkts der Lichtschranke über dem unteren mechanischen Anschlag -> ergibt S_max
    für die Referenzfahrt

Stufe 2:
11. Auswahl und Versorgung des isolierten RS232-Wandlers am ESP32

---

## 6. Arbeitsplan (Reihenfolge)

Grundsatz: erst messen und klären, dann entscheiden, erst dann kaufen und bauen. Bluetooth-Steuerung
bleibt Rückfallebene. Kein Fahren über PUL/DIR, bis die Ausgangsstufe freigegeben ist.

**A. Messen am Gerät (ohne Umbau, ohne Schreibzugriffe)**
1. Steuerklemme des Motors ansehen: 10 Pins? PEND/ALM beschaltet? (Frage 6)
2. DIP-Schalter: bedeutet „oben“ = ON? (Beschriftung/Foto) (Frage 12)
3. Lichtschranke: Spannung an Schwarz bei Bluetooth-Position 0 und 150 -> welcher Zustand ist „unten“? (Frage 9)
4. Lichtschranke: Abstand Schaltpunkt über unterem Anschlag -> S_max (Frage 10)
5. ENA-Eingangsstrom bei **ausgeschaltetem** Treiber mit 5 V und Multimeter (mA) messen -> innerer
   Widerstand (Fragen 1–2)

**B. Entscheidung: wie wird gefahren?**
6. Option C (Modbus-Fahrfunktion) prüfen, weil sie ohne neue Hardware auskommt: Testskript mit eng
   begrenzten Schreibzugriffen (nur Parameter 20–29, nie 33/34, vorher Backup), kleine Wege, langsam,
   unter Aufsicht. Frage: übernimmt der Treiber neue Ziele flüssig während der Fahrt? (Frage 13)
   **Nur nach ausdrücklicher Freigabe.**
7. Danach entscheiden: Option C (nur RS232) oder PUL/DIR mit Ausgangsstufe (Variante A/B).

**C. Nur falls PUL/DIR:** Ausgangsstufe dimensionieren (Fragen 3, 5), Schaltung freigeben, dann Bauteile kaufen.

**D. Aufbau (erst nach B/C)**
8. Isolierter RS232-Wandler am ESP32 (Stufe 2) auswählen (Frage 11)
9. Not-Aus mit Leistungstrennung 36 V (Relais/Schütz, Sicherung; Frage 8)
10. Lichtschranke getrennt an den ESP32 (nach A3/A4)

**E. Software**
11. ESP32-Firmware: Zustandsmaschine, absolute Position, Endlagen, Referenzfahrt, Watchdog, TCode über USB
    (kann vorab mit gesperrten Ausgängen entwickelt und am PC getestet werden)
12. Anbindung an die App über TCode (vorhanden), Tests mit kleinen Wegen, dann schrittweise schneller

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

Holding-Register 0x00..0x22 = **Parameter 0..34 des Handbuchs, 1:1** (H + G: alle gelesenen Werte
entsprechen der Tabelle):

| Reg | Parameter (H) | gelesen (G) | Bedeutung |
|---|---|---|---|
| 0 | Treibermodell (nur lesen) | 57 | |
| 1 | 0 Open Loop / 1 Closed Loop | 1 | Closed Loop |
| 2 | Motortyp | 0 | |
| 3 / 4 | Stromregler Kp / Ki (nur lesen) | 1000 / 200 | |
| 5 / 6 / 7 | Lageregler Kp / Drehzahlregler Kp / Ki | 300 / 400 / 80 | Standard |
| 8 | Impulse/U der Standard-DIP-Stellung | 400 | |
| 9 | Encoderauflösung (1000 Linien × 4) | 4000 | |
| 10 | Schleppfehler-Alarmschwelle (Encoder-Zählschritte) | **4000** | Standard 1000; hier 1 Umdrehung = 100 mm |
| 11 / 12 | Haltestrom Open Loop / Spitzenstrom Closed Loop (×100 mA) | 30 / 60 | 3 A / 6 A |
| 13 | Impulsfilter (×50 µs), wirksam bei DIP S1 = ON | 60 | 3 ms |
| 14 | ENA-Polarität | 1 | Strom durch ENA sperrt |
| 15 | ALM-Polarität | 0 | Alarm = Optokoppler leitet |
| 16 / 17 | Impulsmodus (0 = PUL/DIR) / wirksame Flanke | 0 / 0 | |
| 18 / 19 | PEND-Funktion (0 = Position erreicht) / PEND-Polarität | 0 / 0 | |
| 20–21 | Beschleunigung interne Fahrfunktion (Impulse/s², 32 Bit) | 6400 | |
| 22–23 | Bremsen interne Fahrfunktion (Impulse/s², 32 Bit) | 6400 | |
| 24–25 | Höchsttempo interne Fahrfunktion (Impulse/s, 32 Bit, vorzeichenbehaftet) | 1600 | |
| 26–27 | Zielweg interne Fahrfunktion (Impulse, 32 Bit, vorzeichenbehaftet) | 3200 | |
| 28 | Fahrbefehl: 1 Position, 2 Dauerlauf, 3 abbremsen, 4 sofort stopp | 0 | |
| 29 | Positionsmodus: 0 inkrementell, 1 absolut (Nullpunkt = Einschalten) | 0 | |
| 30–31 | **Absolute Position** (Impulse, nur lesen) | 0 | zählt nur die **interne** Fahrfunktion |
| 32 | interner Impulsstatus (nur lesen) | 1 | |
| 33 | **Parameter ins EEPROM speichern** | 0 | **nie beschreiben** |
| 34 | **Werkseinstellung** | 0 | **nie beschreiben** |

**Korrektur:** 0x1E/0x1F **sind** „Parameter 30/31 absolute Position“. Sie bleiben 0, weil sie laut
Handbuch nur die Impulse der internen Fahrfunktion (Parameter 28) zählen, nicht die PUL-Impulse der
Originalplatine.

DIP-Schalter (H, Handbuch): SW1 Impulsfilter (ON = 3 ms bzw. Parameter 13, OFF = 25 ms), SW2 Drehrichtung
(ON = CW), SW3..SW6 Impulse/U. Eure Stellung (S1 unten, S2 oben, S3 oben, S4 unten, S5 oben, S6 oben)
ergibt genau dann 1600 Impulse/U (SW3 on, SW4 off, SW5 on, SW6 on), wenn **„oben“ = ON** ist (V). Dann
gilt **SW1 = OFF -> 25 ms Impulsfilter**: glättet die Bewegung und verzögert sie um etwa 25 ms (Teil des
in der App eingestellten Zeitversatzes).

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

---

## Änderungsprotokoll

**Überarbeitung nach technischer Prüfung (28.11.2026)**
1. 74AHCT125-Direktansteuerung nicht mehr als freigegebene Schaltung; Herstellerangabe Eingangsstrom
   10–16 mA (empfohlen 10 mA) ergänzt; garantierte Ausgangsbelastbarkeit des 74AHCT125 als offen markiert.
2. Transistor-Ausgangsstufe als Variante B dokumentiert, ohne Widerstandswerte und Verdrahtung.
3. Gekennzeichnet, dass die JSS57P-Unterlage die interne Eingangsschaltung für eine abschließende
   Dimensionierung bei 5 V nicht eindeutig liefert; keine Übernahme anderer JMC-Schaltbilder.
4. Dauerhaft aktive `/OE`-Beschaltung (fest an GND) als ungeeignet markiert; sicherer Startzustand mit
   gesperrter Ausgangsstufe (Freigabe über GPIO32 bzw. Pull-downs) ergänzt.
5. Stufe 1 korrigiert: Modbus am PC über Waveshare; ESP32 überwacht den Encoder nicht autonom;
   Stufe 1 ausdrücklich kontrollierter Entwicklungs- und Testbetrieb.
6. Stufe 2: isolierte RS232-Verbindung am ESP32 für autonome Encoderüberwachung.
7. ALM/PEND als optionale Signale bis zur Bestätigung am Motor.

Unverändert: alle Messwerte und bestätigten Erkenntnisse (Abschnitt „Messergebnisse“), Positionsverwaltung,
Endschalter-Abschnitt, Referenzfahrt und Zustände.

**Korrektur nach Prüfung (28.11.2026, 2. Runde)**
8. Referenzfahrt: Suchweg „max. 150 mm“ als unzulässig gestrichen (länger als der 140-mm-Hub);
   ersetzt durch `S_max ≤ 140 mm` abzüglich Schaltpunkt-Abstand, Zeitgrenze daraus abgeleitet,
   zusätzliche Absicherung (langsam, Aufsicht in Stufe 1, Encoder-Abbruch in Stufe 2).
   Prüfschritt „Sensor frei bei 2 mm“ als unbestätigt markiert.
9. Lichtschranke: vorhandene Messwerte (Rot 1,2146 V; Schwarz 4,97 V unterbrochen / 0,1685 V frei;
   Gelb/Grün Masse) ergänzt; Deutung als nackte Gabellichtschranke mit Beschaltung auf der Platine
   (Vermutung); Annahme „Sensorversorgung 5/12/24 V“ entfernt; offene Fragen 9 und 10 angepasst.

**Abgleich mit dem JSS57P2N-Handbuch (Instruction manual, 10 Seiten)**
10. Holding-Register 0x00..0x22 als Parameter 0..34 des Handbuchs bestätigt (alle gelesenen Werte passen);
    Tabelle mit Bedeutung ergänzt. Korrektur: 0x1E/0x1F sind Parameter 30/31 „absolute Position“, zählen
    aber nur die interne Fahrfunktion.
11. ENA-Polarität geklärt: Parameter 14 = 1, Strom durch ENA sperrt; Folge: Ausfall der Ansteuerung lässt
    den Motor freigegeben -> Leistungstrennung bleibt Pflicht; Startzustand-Text angepasst.
12. ALM/PEND laut Handbuch vorhanden (offener Kollektor, Polarität Parameter 15/19); am Motor prüfen.
    Schleppfehler-Alarm erst ab 4000 Zählschritten (Parameter 10).
13. Eingangsangaben aus dem Handbuch übernommen (10 mA, 7–16 mA, 5–24 V); Schaltbild als „iSS57-20“
    gekennzeichnet und nicht übernommen; sichere Strommessung am ENA bei ausgeschaltetem Treiber vorgeschlagen.
14. Kein Home-Eingang am Treiber (H). DIP-Bedeutung ergänzt; S1 = OFF -> 25 ms Filter (V).
15. Option C (Fahren über die interne Modbus-Fahrfunktion) als ungetestete Alternative dokumentiert.
16. Arbeitsplan (Abschnitt 6) ergänzt.
