# Gardena Smart System for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz)
[![GitHub Release](https://img.shields.io/github/v/release/kayloehmann/ha-gardena-smart-system)](https://github.com/kayloehmann/ha-gardena-smart-system/releases)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.12%2B-blue)](https://www.home-assistant.io/)
[![License](https://img.shields.io/github/license/kayloehmann/ha-gardena-smart-system)](https://github.com/kayloehmann/ha-gardena-smart-system/blob/main/LICENSE)
[![Quality Scale](https://img.shields.io/badge/Quality%20Scale-Platinum-blueviolet)](https://developers.home-assistant.io/docs/core/integration-quality-scale/)
[![mypy](https://img.shields.io/badge/type%20checked-mypy%20strict-blue)](https://mypy-lang.org/)
[![Test Coverage](https://img.shields.io/badge/coverage-99%25-brightgreen)](https://github.com/kayloehmann/ha-gardena-smart-system)

A Home Assistant custom integration for **Husqvarna smart garden devices** — supporting both the **Gardena Smart System API** and the **Automower Connect API** through a single integration. Real-time WebSocket push with automatic polling fallback.

> **📖 Full documentation lives in the [Wiki](https://github.com/kayloehmann/ha-gardena-smart-system/wiki) — available in English and German / Vollständige Dokumentation im [Wiki](https://github.com/kayloehmann/ha-gardena-smart-system/wiki) — auf Englisch und Deutsch.**

> **⚠️ Breaking change in v2.0.0 — the integration domain was renamed `gardena_smart_system` → `gardena_smart_system_ng`** (required for HACS default-catalog inclusion; the old domain is taken by another integration). There is no automatic migration: delete the old entry, update to 2.0.0, delete the orphaned `custom_components/gardena_smart_system/` folder, restart, and re-add the integration with the same credentials. Full steps in the [CHANGELOG](CHANGELOG.md#200---2026-05-16).
>
> **⚠️ Breaking Change in v2.0.0 — die Integrations-Domain wurde umbenannt von `gardena_smart_system` zu `gardena_smart_system_ng`** (erforderlich für die Aufnahme in den HACS-Default-Katalog; die alte Domain ist von einer anderen Integration belegt). Es gibt keine automatische Migration: alten Eintrag löschen, auf 2.0.0 aktualisieren, den verwaisten Ordner `custom_components/gardena_smart_system/` löschen, neu starten und die Integration mit denselben Zugangsdaten neu hinzufügen. Vollständige Schritte im [CHANGELOG](CHANGELOG.md#200---2026-05-16).

---

## English

### Gateway-only irrigation (optional)

Pair through the cloud once and connect the local gateway in hybrid mode. For irrigation and soil sensors only, turn off MQTT and enable the local irrigation option. Home Assistant stores device and valve identities and labels, never readings. Subsequent starts use the gateway without Gardena cloud login, polling or cloud command retries. Missing devices stay unavailable. A missing acknowledgement can still mean a command reached the valve. Check its state before retrying.

Keep hybrid mode for mowers, sockets, MQTT or cloud scheduling data. To refresh the inventory, disable the option, reconnect in hybrid mode and enable it again. Device schedules remain unchanged. Weather services have separate network requirements.

### Quickstart

1. **Get Husqvarna API credentials.** Go to the [Husqvarna Developer Portal](https://developer.husqvarnagroup.cloud), create an Application (redirect URI `https://localhost`), and enable the **Gardena Smart System API** and/or **Automower Connect API**. Note the **Application Key** and **Application Secret**.
2. **Install via HACS.** Open HACS → Integrations → search for *Gardena Smart System* → Download → restart Home Assistant. *(If not listed: add `https://github.com/kayloehmann/ha-gardena-smart-system` as a custom repository, category Integration.)*
3. **Add the integration.** Go to **Settings → Devices & Services → Add Integration** → search *Gardena Smart System* → enter your Application Key and Secret → choose the API (Gardena or Automower).

To use both APIs, add the integration twice with the same credentials.

### Documentation

| Topic | Link |
|-------|------|
| Installation | [Wiki / Installation](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/Installation-EN) |
| Configuration | [Wiki / Configuration](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/Configuration-EN) |
| Supported Devices | [Wiki / Supported Devices](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/Supported-Devices-EN) |
| Entities & Services | [Wiki / Entities and Services](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/Entities-and-Services-EN) |
| API Rate Limits | [Wiki / API Rate Limits](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/API-Rate-Limits-EN) |
| MQTT Bridge | [Wiki / MQTT Bridge](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/MQTT-Bridge-EN) |
| Automation Examples | [Wiki / Automation Examples](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/Automation-Examples-EN) |
| Limitations | [Wiki / Limitations](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/Limitations-EN) |
| Troubleshooting | [Wiki / Troubleshooting](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/Troubleshooting-EN) |
| Contributing | [Wiki / Contributing](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/Contributing-EN) |

### Local access (preview)

Talk to the GARDENA smart Gateway directly over your LAN, alongside the cloud. When enabled and reachable, **local state takes precedence** over the cloud and **commands are sent locally first** (the cloud stays as the fallback) — lower latency, and monitoring/control keep working during a cloud or internet outage. Built on the official [`gardena-smart-local-api`](https://github.com/cloudless-garden/gardena-smart-local-api) (GARDENA GmbH).

**One-time gateway setup (required).** The gateway's local WebSocket service is off by default and can only be enabled via shell on the gateway itself — the integration cannot do it. After enabling SSH on the gateway:

```sh
touch /etc/enable-websocketd   # survives reboots and firmware updates
systemctl restart firewall     # opens 8443/TCP — easy to forget!
systemctl start websocketd
```

**Integration setup.** Settings → Devices & Services → Gardena → *Configure*, then set **Enable local gateway access**, the **host/IP** (e.g. `10.0.0.5` or `GARDENA-xxxxxx.local`), the **password** (the first 8 characters of the gateway's device id, printed on the underside), and the **port** (default `8443`).

Two entities surface the behaviour: a **Local gateway connected** binary sensor and a per-device **Last command via** (`local`/`cloud`) diagnostic sensor.

Notes: the gateway uses a self-signed certificate (verification is disabled for it) and sends no initial state snapshot, so the cloud still provides the initial device state after a restart. If Home Assistant sits on a different VLAN than the gateway, allow it to reach the gateway on TCP 8443.

---

## Deutsch

### Bewässerung nur über das Gateway (optional)

Einmal über die Cloud einrichten und das lokale Gateway im Hybridbetrieb verbinden. Bei Anlagen mit ausschließlich Bewässerung und Bodensensoren MQTT ausschalten und den lokalen Bewässerungsmodus aktivieren. Home Assistant speichert Geräte- und Ventilkennungen sowie Namen. Messwerte kommen bei jedem Neustart direkt vom Gateway. Die Gardena-Anmeldung, Cloud-Abfragen und Cloud-Ersatzbefehle entfallen. Fehlende Geräte bleiben nicht verfügbar. Bei fehlender Bestätigung vor einem erneuten Versuch den Ventilzustand prüfen. Der Befehl kann trotzdem angekommen sein.

Für Mäher, Steckdosen, MQTT und Cloud-Zeitplandaten den Hybridbetrieb verwenden. Nach Änderungen am Gerätebestand die Option ausschalten, im Hybridbetrieb neu verbinden und wieder einschalten. Gerätezeitpläne bleiben unverändert. Wetterdienste können weiterhin Internetzugriff benötigen.

### Schnellstart

1. **Husqvarna-API-Zugangsdaten anlegen.** Auf das [Husqvarna Developer Portal](https://developer.husqvarnagroup.cloud) gehen, eine Application erstellen (Redirect-URI `https://localhost`) und die **Gardena Smart System API** und/oder die **Automower Connect API** aktivieren. **Application Key** und **Application Secret** notieren.
2. **Über HACS installieren.** HACS → Integrationen → nach *Gardena Smart System* suchen → Herunterladen → Home Assistant neu starten. *(Nicht gelistet? `https://github.com/kayloehmann/ha-gardena-smart-system` als Custom Repository der Kategorie Integration hinzufügen.)*
3. **Integration hinzufügen.** **Einstellungen → Geräte & Dienste → Integration hinzufügen** → *Gardena Smart System* suchen → Application Key und Secret eingeben → API auswählen (Gardena oder Automower).

Um beide APIs zu nutzen, die Integration zweimal mit denselben Zugangsdaten hinzufügen.

### Dokumentation

| Thema | Link |
|-------|------|
| Installation | [Wiki / Installation](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/Installation-DE) |
| Konfiguration | [Wiki / Konfiguration](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/Configuration-DE) |
| Unterstützte Geräte | [Wiki / Unterstützte Geräte](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/Supported-Devices-DE) |
| Entities & Services | [Wiki / Entities und Services](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/Entities-and-Services-DE) |
| API-Rate-Limits | [Wiki / API-Rate-Limits](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/API-Rate-Limits-DE) |
| MQTT-Bridge | [Wiki / MQTT-Bridge](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/MQTT-Bridge-DE) |
| Automatisierungsbeispiele | [Wiki / Automatisierungsbeispiele](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/Automation-Examples-DE) |
| Einschränkungen | [Wiki / Einschränkungen](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/Limitations-DE) |
| Fehlerbehebung | [Wiki / Fehlerbehebung](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/Troubleshooting-DE) |
| Mitwirken | [Wiki / Mitwirken](https://github.com/kayloehmann/ha-gardena-smart-system/wiki/Contributing-DE) |

### Lokaler Zugriff (Vorschau)

Direkt mit dem GARDENA smart Gateway über das LAN kommunizieren, parallel zur Cloud. Wenn aktiviert und erreichbar, hat der **lokale Zustand Vorrang** vor der Cloud und **Befehle gehen zuerst lokal** raus (die Cloud bleibt Fallback) — geringere Latenz, und Überwachung/Steuerung funktionieren auch bei Cloud- oder Internet-Ausfall weiter. Basiert auf der offiziellen [`gardena-smart-local-api`](https://github.com/cloudless-garden/gardena-smart-local-api) (GARDENA GmbH).

**Einmalige Gateway-Einrichtung (erforderlich).** Der lokale WebSocket-Dienst des Gateways ist standardmäßig aus und lässt sich nur per Shell am Gateway selbst aktivieren — die Integration kann das nicht. Nach dem Aktivieren von SSH am Gateway:

```sh
touch /etc/enable-websocketd   # übersteht Reboots und Firmware-Updates
systemctl restart firewall     # gibt 8443/TCP frei — leicht zu vergessen!
systemctl start websocketd
```

**Einrichtung in der Integration.** Einstellungen → Geräte & Dienste → Gardena → *Konfigurieren*, dann **Lokalen Gateway-Zugriff aktivieren**, **Host/IP** (z. B. `10.0.0.5` oder `GARDENA-xxxxxx.local`), **Passwort** (die ersten 8 Zeichen der Geräte-ID vom Aufkleber) und **Port** (Standard `8443`) setzen.

Zwei Entitäten machen das sichtbar: ein Binary-Sensor **Lokales Gateway verbunden** und ein Diagnose-Sensor **Letzter Befehl über** (`local`/`cloud`) je Gerät.

Hinweise: Das Gateway nutzt ein selbstsigniertes Zertifikat (Verifikation dafür deaktiviert) und sendet keinen initialen Zustands-Snapshot — der Anfangszustand kommt nach einem Neustart weiter aus der Cloud. Liegt Home Assistant in einem anderen VLAN als das Gateway, muss der Zugriff auf TCP 8443 freigegeben werden.

---

## Development workflow

Open code changes for review on Gitea. Gitea Actions runs the secret scan,
lint, type checks, tests, coverage, vendored-library checks, Hassfest, and the
checkout-local HACS contract for pull requests to `main` and pushes to `main`.
Gitea Renovate opens dependency updates. GitHub is a downstream push mirror
and does not run workflows.

The token-free HACS contract validates the files and layout in this checkout.
It deliberately does not claim GitHub visibility, default-branch correctness,
release or asset availability, ref resolution, or successful registration in
HACS; those are remote service behaviours outside a deterministic repository
gate.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
