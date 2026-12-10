<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="custom_components/sonnen_local/brand/dark_icon@2x.png">
    <img src="custom_components/sonnen_local/brand/icon@2x.png" alt="Icon: Batterie mit Sonne" width="160">
  </picture>
</p>

<h1 align="center">sonnenBatterie – lokale API v2 für Home Assistant</h1>

<p align="center">
  <a href="https://hacs.xyz/docs/faq/custom_repositories"><img src="https://img.shields.io/badge/HACS-Custom-41BDF5.svg" alt="HACS Custom"></a>
  <a href="https://github.com/utigernils/ha-sonnen-local/actions/workflows/validate.yml"><img src="https://github.com/utigernils/ha-sonnen-local/actions/workflows/validate.yml/badge.svg" alt="Validate"></a>
</p>

Custom Integration für die **sonnenBatterie** (eco 8/9, sonnenBatterie 10, performance, sonnenCore …), die **lokal** über die offizielle **JSON-API v2** mit Auth-Token arbeitet. Kein Cloud-Zugang, kein Benutzername/Passwort, keine YAML-Konfiguration: Einrichtung komplett über die Oberfläche.

> 🇬🇧 **English:** Home Assistant custom integration for sonnenBatterie using the local, token based JSON API v2. UI setup (config flow), about 70 entities enabled out of the box and 150+ in total (every power meter phase, cell, inverter value and status flag as optional diagnostics), energy dashboard counters, and full control: operating mode, backup reserve, manual charge/discharge, time-of-use schedule. Install via HACS as a custom repository, then *Settings → Devices & services → Add integration → sonnenBatterie*. Entity names are translated (English/German).

---

## Funktionen

- ✅ **Einrichtung per UI** (Config Flow) inkl. Token-Erneuerung (Reauth), Verbindung ändern (Reconfigure) und Optionen
- ✅ **Rund 70 aktive Entitäten, insgesamt über 150** aus allen Lese-Endpoints der API v2: `status`, `latestdata`, `powermeter`, `battery`, `inverter`, `io`, `configurations`
- ✅ **Energie-Dashboard fertig**: kWh-Zähler für Netzbezug, Einspeisung, Batterie laden/entladen, PV und Verbrauch
- ✅ **Steuerung**: Betriebsmodus, Notstromreserve, manuelles Laden/Entladen mit Leistung in W, Time-of-Use-Zeitplan
- ✅ **10 Aktionen (Services)** für Automationen, inkl. Antwortdaten (z. B. ToU-Zeitplan lesen)
- ✅ **Problem-Sensor**, der Abschaltgründe, Fehlerstatus, rote LED und BMS-Alarm zusammenfasst
- ✅ **Robust**: Endpoints, die deine Firmware nicht kennt (404), werden automatisch ausgelassen; unbekannte neue Felder erscheinen als deaktivierte Diagnose-Entitäten
- ✅ **Schonend**: Anfragen werden nacheinander gestellt; selten ändernde Daten (Konfiguration, Zelldaten, IOs) werden in einem langsameren Intervall gelesen
- ✅ Diagnose-Download (Token wird geschwärzt), Übersetzungen Deutsch/Englisch, Tests
- ✅ Eigenes Icon (hell/dunkel), wird ab Home Assistant 2026.3 direkt aus der Integration angezeigt

## Voraussetzungen

1. Home Assistant **2025.3** oder neuer (das Integrations-Icon erscheint ab **2026.3**, davor ein Platzhalter).
2. Im lokalen Dashboard der Batterie (`http://<IP-der-Batterie>`) unter **Software-Integration**:
   - **JSON API / Read API** aktivieren → Token kopieren
   - **Write API** aktivieren, wenn du die Batterie aus Home Assistant steuern willst
3. Die Batterie sollte eine feste IP-Adresse haben (DHCP-Reservierung im Router).

> ℹ️ Ist ein **VPP** (virtuelles Kraftwerk, z. B. sonnenFlat/Community-Regelung) aktiv, lehnt die Batterie Änderungen des Betriebsmodus und Lade-/Entladebefehle ab. Lesen funktioniert trotzdem.

## Installation

### Über HACS (empfohlen)

1. HACS → ⋮ (oben rechts) → **Benutzerdefinierte Repositories**
2. URL `https://github.com/utigernils/ha-sonnen-local`, Typ **Integration** → Hinzufügen
3. „sonnenBatterie (local API v2)“ suchen → **Herunterladen**
4. Home Assistant neu starten

### Manuell

Den Ordner `custom_components/sonnen_local` nach `<config>/custom_components/sonnen_local` kopieren und Home Assistant neu starten.

## Einrichtung

**Einstellungen → Geräte & Dienste → Integration hinzufügen → „sonnenBatterie“**

| Feld | Beispiel |
|---|---|
| Host | `192.168.1.35` (auch `http://192.168.1.35/` wird akzeptiert) |
| API-Token | Token aus *Software-Integration* |
| Port | `80` |
| Name | `sonnenBatterie` |

Beim Speichern wird geprüft, ob die Batterie erreichbar ist und das Token akzeptiert wird.

### Optionen (Zahnrad bei der Integration)

| Option | Standard | Bedeutung |
|---|---|---|
| Aktualisierungsintervall | 15 s | Leistungswerte, Ladezustand, Zähler, Wechselrichter |
| Intervall Konfiguration/Batteriedetails | 120 s | Betriebsmodus, Reserve, ToU, Zellwerte, IOs (nach eigenen Änderungen sofort) |
| Automatisch in den manuellen Modus wechseln | an | Ein Lade-/Entladebefehl schaltet die Batterie vorher in den Modus *Manuell* |

## Entitäten

Entitäts-IDs richten sich nach der Sprache von Home Assistant beim Einrichten (z. B. `sensor.sonnenbatterie_ladezustand` oder `sensor.sonnenbatterie_state_of_charge`).

### Standardmässig aktiv

| Bereich | Entitäten |
|---|---|
| **Leistung** | PV-Produktion, Hausverbrauch, Netzleistung (+ Einspeisung / − Bezug), Netzbezug, Netzeinspeisung, Batterieleistung (+ Entladen / − Laden), Batterie-Ladeleistung, Batterie-Entladeleistung, Autarkiegrad |
| **Batterie** | Ladezustand (USOC), Nutzbare Restenergie, Zeit bis voll, Zeit bis leer, Batteriezustand (Lädt/Entlädt/Ruhezustand) |
| **Energie (kWh)** | Netzbezug, Netzeinspeisung, Batterie geladen, Batterie entladen, PV-Produktion*, Hausverbrauch* |
| **Zähler** (`/powermeter`) | Produktions- und Verbrauchszähler: Leistung, Energie bezogen (kWh-Zählerstand der Batterie) |
| **Status** | Systemstatus, Problem, Netz verbunden, Lädt, Entlädt, Energieflüsse (PV→Haus, PV→Batterie, PV→Netz, Netz→Haus, Netz→Batterie, Batterie→Haus) |
| **Steuerung** | Betriebsmodus (Select), Notstromreserve (Slider), Manuelle Lade-/Entladeleistung (W), Buttons „Manuelles Laden/Entladen stoppen“ und „Zurück in Automatikmodus“ |
| **Diagnose** | Ladezustand real (RSOC), Kapazität bei Vollladung, AC-/Batteriespannung, Netzfrequenz, Letzte Vollladung, BMS-/Wechselrichter-/Core-Zustand, Batteriemodule, Eclipse-LED, aktiver Sollwert, Softwareversion, max. Wechselrichterleistung, Ladezyklen, Zelltemperaturen/-spannungen, Batterie-DC-Spannung/-Strom, Wechselrichter-Temperatur, PV-String 1, Time-of-Use-Zeitfenster, BMS-Alarm/-Warnung, Ausgleichsladung |

\* Die integrierten PV-/Verbrauchszähler starten deaktiviert, wenn die Batterie eigene kWh-Zählerstände liefert (die sind genauer).

### Optional (deaktiviert, unter *Entitäten → Deaktivierte anzeigen*)

Zählerwerte je Phase (Leistung, Strom, Spannung L-N/L-L, Schein-/Blindleistung, Energie abgegeben), alle Werte aus `/battery` und `/inverter` (Stromgrenzen, Modultemperaturen/-spannungen, Microgrid-Leistung, cos φ, weitere PV-Strings …), sämtliche Konfigurationswerte (Kaskade, Heizstab, cos-φ-Einstellungen, Generator …), jedes einzelne `ic_status`-Flag (DC-Abschaltgründe, Microgrid-Status, Setpoint-Priorität, Selbsttest …), die digitalen Ein-/Ausgänge (`/io`), Scheinleistung je Phase, Systemzeit u. a.

## Energie-Dashboard

**Einstellungen → Dashboards → Energie**

| Dashboard-Feld | Entität |
|---|---|
| Netzbezug | *Netzbezug Energie* |
| Netzeinspeisung | *Netzeinspeisung Energie* |
| Solarproduktion | *Produktionszähler Energie bezogen* (oder *PV-Produktion Energie*) |
| Batterie – in die Batterie | *Batterie geladen Energie* |
| Batterie – aus der Batterie | *Batterie entladen Energie* |

Die API liefert nur für PV und Verbrauch echte Zählerstände. Netz- und Batterie-Energie werden deshalb aus den Leistungswerten integriert (Trapezregel, bei jedem Update; Lücken > 5 min werden nicht mitgezählt, Werte überleben Neustarts). Sie starten bei 0 kWh.

## Steuerung

### Betriebsmodi

| Modus | Wert | Beschreibung |
|---|---|---|
| Automatisch (Eigenverbrauch) | `2` | Normalbetrieb |
| Manuell | `1` | Batterie folgt nur noch Lade-/Entladebefehlen |
| Time-of-Use | `10` | Laden aus dem Netz in definierten Zeitfenstern |

Modi, die vom Installateur oder VPP gesetzt werden (Test `4`, Modul-Erweiterung `6`, Optimierung `11`), werden angezeigt, können aber nicht aus HA gewählt werden.

> ⚠️ Ein Lade-/Entladesollwert bleibt laut sonnen-Doku aktiv, **bis ein neuer kommt**. Wer manuell steuert, sollte immer mit „Zurück in Automatikmodus“ (oder `sonnen_local.set_operating_mode: automatic`) abschliessen.

### Aktionen (Services)

`config_entry_id` ist nur nötig, wenn mehrere Batterien eingerichtet sind.

| Aktion | Zweck |
|---|---|
| `sonnen_local.set_operating_mode` | `manual` / `automatic` / `time_of_use` |
| `sonnen_local.charge` | Mit `power` W laden (schaltet bei Bedarf auf Manuell) |
| `sonnen_local.discharge` | Mit `power` W entladen |
| `sonnen_local.stop` | Sollwert 0 W |
| `sonnen_local.set_backup_reserve` | Notstromreserve in % |
| `sonnen_local.set_tou_schedule` | Time-of-Use-Zeitplan ersetzen (optional gleich in ToU-Modus wechseln) |
| `sonnen_local.clear_tou_schedule` | Zeitplan löschen |
| `sonnen_local.get_tou_schedule` | Zeitplan zurückgeben (Response) |
| `sonnen_local.get_configurations` | Alle Konfigurationswerte zurückgeben (Response) |
| `sonnen_local.set_configuration` | Beliebigen Konfigurationsschlüssel schreiben (Experten) |

### Beispiele

**Nachts günstig aus dem Netz laden (Time-of-Use):**

```yaml
action: sonnen_local.set_tou_schedule
data:
  schedule:
    - start: "02:00"
      stop: "05:00"
      threshold_p_max: 4000   # max. Leistung aus dem Netz in W
  switch_to_time_of_use: true
```

**Bei negativem Strompreis 1 Stunde mit 3 kW laden, dann zurück auf Automatik:**

```yaml
automation:
  - alias: sonnen – bei negativem Preis laden
    triggers:
      - trigger: numeric_state
        entity_id: sensor.strompreis
        below: 0
    actions:
      - action: sonnen_local.charge
        data:
          power: 3000
      - delay: "01:00:00"
      - action: sonnen_local.set_operating_mode
        data:
          mode: automatic
```

**Vor einem angekündigten Stromausfall die Reserve erhöhen:**

```yaml
action: sonnen_local.set_backup_reserve
data:
  reserve: 80
```

**Zeitplan in einer Variable verwenden:**

```yaml
- action: sonnen_local.get_tou_schedule
  response_variable: tou
- action: notify.mobile_app_handy
  data:
    message: "ToU-Fenster: {{ tou.schedule | count }}"
```

## Umstieg von der REST-Konfiguration

Wenn du bisher `rest:` mit `/api/v2/latestdata` verwendet hast, entspricht das:

| Alter REST-Sensor | Neue Entität |
|---|---|
| `solar_power_w` (`Production_W`) | PV-Produktion |
| `battery_soc` (`USOC`) | Ladezustand |
| `battery_consumption_production_diff` (`Pac_total_W`) | Batterieleistung (+ Entladen / − Laden) |
| `house_consumption` (`Consumption_W`) | Hausverbrauch |
| `battery_capacity` (`FullChargeCapacity`) | Kapazität bei Vollladung |
| `battery_soc_energy` (`USOC × FullChargeCapacity`) | Nutzbare Restenergie |

Danach den `rest:`-Block aus der `configuration.yaml` entfernen. Wer die alten Entitäts-IDs behalten möchte (wegen Dashboards/Automationen), löscht zuerst die alten Entitäten und benennt die neuen in der UI auf die alte ID um – so bleiben auch die Verläufe erhalten.

## Fehlerbehebung

| Problem | Lösung |
|---|---|
| „Token abgelehnt“ | Token neu in *Software-Integration* kopieren, *Read API* aktiv? HA fragt automatisch nach einem neuen Token. |
| Schreiben schlägt fehl | *Write API* aktivieren; bei aktivem VPP sind Schreibzugriffe gesperrt. |
| Laden/Entladen wirkt nicht | Funktioniert nur im Modus *Manuell* – Option „Automatisch in den manuellen Modus wechseln“ prüfen. |
| Einzelne Sensoren fehlen | Manche Firmware-Versionen haben `/battery`, `/inverter` oder `/io` nicht. Sie werden dann ausgelassen. |
| Webserver der Batterie langsam | Aktualisierungsintervall in den Optionen erhöhen. |

**Debug-Log:**

```yaml
logger:
  logs:
    custom_components.sonnen_local: debug
```

**Diagnose:** Geräteseite → ⋮ → *Diagnose herunterladen* liefert alle Rohdaten (Token geschwärzt) – ideal für Issues und um neue Firmware-Felder einzubauen.

## Verwendete API

Dokumentation auf der Batterie selbst: `http://<IP-der-Batterie>/api/doc.html`

| Methode | Pfad | Verwendung |
|---|---|---|
| GET | `/api/v2/status` | Leistung, SoC, Flüsse, Systemstatus (ohne Token) |
| GET | `/api/v2/latestdata` | SoC, Kapazität, Sollwert, `ic_status` (Zustände, Flags, LED) |
| GET | `/api/v2/powermeter` | Produktions-/Verbrauchszähler je Phase + kWh |
| GET | `/api/v2/battery` | Zyklen, Zellwerte, Ströme, Alarme |
| GET | `/api/v2/inverter` | Wechselrichter-Messwerte, PV-Strings |
| GET | `/api/v2/io` | Digitale Ein-/Ausgänge |
| GET/PUT | `/api/v2/configurations` | Betriebsmodus, Reserve, ToU, Systemeinstellungen |
| POST | `/api/v2/setpoint/charge/{W}` | Laden mit Leistung W |
| POST | `/api/v2/setpoint/discharge/{W}` | Entladen mit Leistung W |

## Entwicklung

```bash
python3.13 -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
pytest -q
ruff check custom_components tests
```

Die Tests laden die Integration in einem echten Home Assistant gegen eine simulierte Batterie (Config Flow, Reauth/Reconfigure, Optionen, alle Plattformen, Schreibzugriffe, fehlende Endpoints, Übersetzungen).


## Haftungsausschluss

Kein offizielles Produkt der sonnen GmbH. Nutzung auf eigene Verantwortung – insbesondere beim Schreiben von Konfigurationswerten. „sonnen“ und „sonnenBatterie“ sind Marken ihrer jeweiligen Inhaber.

## Lizenz

MIT
