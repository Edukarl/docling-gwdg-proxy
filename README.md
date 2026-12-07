# docling-gwdg-proxy

Ein schlanker FastAPI-Proxy, der die docling-serve-kompatible Schnittstelle von **Open WebUI** auf die **GWDG-Docling-API** übersetzt — Open WebUI bleibt unverändert, die Dokumentkonvertierung passiert bei GWDG.

```
Open WebUI  ──POST /v1/convert/file (multipart, Feld "files")──▶  Proxy (FastAPI)
                                                                     │
                                                    Bearer-Token     │
                                                                     ▼
                                                              GWDG Docling API
                                                                     │
Open WebUI  ◀──────────────── Markdown ◀────────────────────────────┘
```

## Herkunft

Dieses Repository ist ein Fork innerhalb einer kurzen Kette:

| Stufe | Repository |
|---|---|
| Original | [`scharc/docling-gwdg-proxy`](https://github.com/scharc/docling-gwdg-proxy) |
| Umzug | `marc-schuetze/docling-gwdg-proxy` |
| Dieser Fork | `Edukarl/docling-gwdg-proxy` |

Der Proxy selbst stammt aus dem Original; die hier beschriebenen Korrekturen wurden in diesem Fork ergänzt. Bei Fragen zur ursprünglichen Intention ist das Original die maßgebliche Quelle.

## Was dieser Fork ändert

Vier Fehler des Upstream, die den Proxy in der Praxis unbrauchbar machten:

| Fehler | Auswirkung im Original | Korrektur im Fork |
|---|---|---|
| Falscher Env-Variablenname `GWDG_API_ KEY` | Der Key wurde nie gelesen; Anfragen gingen ohne bzw. mit leerem Token an GWDG und scheiterten an der Authentifizierung | Variable heißt `GWDG_API_KEY` |
| Fehlendes `/file` in der Default-URL | Default zeigte auf den Basis-Convert-Endpunkt statt auf die Datei-Konvertierung; Uploads liefen ins Leere | Default-URL endet auf `.../convert/file` |
| Falscher Antwortpfad `markdown` | Die Antwort von GWDG wurde nicht gefunden, der Proxy gab leere oder fehlerhafte Ergebnisse zurück | Korrekt wird `document.md_content` ausgelesen |
| Falscher Multipart-Feldname `document` | Open WebUI sendet das Feld `files`; der Proxy fand keine Datei und wies Uploads ab | Der Proxy liest das Feld `files` |

## Endpunkte

| Methode & Pfad | Zweck |
|---|---|
| `POST /v1/convert/file` | Datei-Upload zur Konvertierung. Multipart-Feld: `files`. Optionale Formularfelder werden unverändert an die GWDG-API durchgereicht, sodass deren Parameter (z. B. Ausgabeformate und Konvertierungsoptionen) nutzbar bleiben. Antwort im docling-serve-Format, sodass Open WebUI sie direkt verarbeitet. |
| `GET /health` | Health-Check des Proxys; HTTP 200 bei laufendem Dienst. |
| `GET /` | Root-Endpunkt; einfache Antwort zur Identifikation des Dienstes. |

Der Proxy hält keinen eigenen Zustand und speichert hochgeladene Dateien nicht dauerhaft: Die Datei wird je Anfrage an GWDG weitergegeben, das Ergebnis zurückübersetzt und ausgeliefert.

## Installation

Zwei Wege — primär der native Betrieb, Docker als Alternative.

### Nativ in einem Debian-LXC (primärer Weg dieses Forks)

Betrieben wird der Proxy in einem Debian-LXC mit Python 3.13.5: eigenes `venv`, Start über eine systemd-Unit, Bindung ausschließlich an `127.0.0.1:5001`. Ablauf in Kurzform: Repository klonen, virtuelles Environment mit Python 3.13.5 anlegen und aktivieren, die im Projekt hinterlegten Abhängigkeiten installieren, `.env` bzw. systemd-`Environment=`-Werte setzen, systemd-Unit aktivieren und starten.

Die vollständigen Befehle, der Aufbau der systemd-Unit und Hinweise zum Update stehen in **[`deploy/README.md`](deploy/README.md)** — dort ist der native Betrieb im Detail dokumentiert; hier wird das nicht doppelt geführt.

### Docker Compose (Alternative)

```bash
cp sample.env .env
# GWDG_API_KEY in .env eintragen
docker compose up -d
```

Die Portfreigabe muss auf die Loopback-Adresse zeigen: `127.0.0.1:5001:5001` statt `5001:5001`. Der Proxy hat keine eigene Authentifizierung — eine Bindung an `0.0.0.0` würde den GWDG-Key und das Kontingent für alle im Netz erreichbar machen.

## Konfiguration

Konfiguration erfolgt ausschließlich über Umgebungsvariablen.

| Variable | Pflicht | Default | Bedeutung |
|---|---|---|---|
| `GWDG_API_KEY` | ja | — | Bearer-Token für die GWDG-API. Ohne gültigen Key schlagen alle Konvertierungen fehl. |
| `GWDG_API_URL` | nein | `https://chat-ai.academiccloud.de/v1/documents/convert/file` | Ziel-Endpunkt der Datei-Konvertierung. Der Default enthält `/file`; ein eigener Wert muss ebenfalls auf den Datei-Endpunkt zeigen. |
| `GWDG_TIMEOUT` | nein | `180` | Timeout in Sekunden für den Aufruf der GWDG-API. |
| `LOG_LEVEL` | nein | `INFO` | Log-Level des Proxys (z. B. `DEBUG`, `INFO`, `WARNING`). |

## Anbindung an Open WebUI

Open WebUI spricht den Proxy wie einen docling-serve-Dienst an. Zwei Einstellungen sind nötig, egal ob über Umgebungsvariablen oder über die Oberfläche:

- **Docling-URL** auf den Proxy zeigen lassen, inklusive Pfad: `http://127.0.0.1:5001/v1/convert/file`.
- **`DOCLING_API_KEY` leer lassen.** Der Proxy erwartet keine Authentifizierung; ein gesetzter Wert wird als Bearer-Token mitgeschickt und kann die Anfrage scheitern lassen. Der eigentliche GWDG-Key gehört ausschließlich in die Konfiguration des Proxys, nicht in Open WebUI.

In der Oberfläche liegen die Einstellungen im Admin-Bereich unter Einstellungen → Dokumente (Docling); alternativ per Env-Variablen beim Start von Open WebUI. Der Proxy muss aus Sicht von Open WebUI erreichbar sein — bei getrennten Containern ist `127.0.0.1` die falsche Adresse, dann ist die Host-IP bzw. der Dienstname des LXC zu verwenden (siehe Grenzen und Risiken).

## Grenzen und Risiken

- **Datenabfluss an GWDG.** Jedes konvertierte Dokument wird vollständig an einen externen Dienst übertragen. Der Proxy filtert nichts und hat keinen lokalen Modus. Für vertrauliche oder personenbezogene Dokumente ist vorab zu klären, ob eine Übertragung an GWDG zulässig ist.
- **Kontingentverbrauch.** Die Konvertierungen laufen auf das GWDG-Konto, dessen Key eingetragen ist. Jede Anfrage aus Open WebUI verbraucht dieses Kontingent; ein ausgeschöpftes Kontingent äußert sich als Fehler in Open WebUI, nicht als Hinweis des Proxys.
- **Keine Authentifizierung am Proxy.** Wer den Port erreicht, kann konvertieren — auf Kosten des hinterlegten Keys. Deshalb ist die Bindung an `127.0.0.1` zwingend; eine Freigabe ins Netz ist nur mit vorgelagertem Auth-Proxy vertretbar.
- **Timeout-Asymmetrie.** Der Proxy wartet bis `GWDG_TIMEOUT` (Default 180 s) auf GWDG. Hat der Client — also Open WebUI — ein kürzeres Timeout, bricht er die Anfrage früher ab, während der Proxy weiter auf GWDG wartet. Das Ergebnis ist ein Fehler im Client bei erfolgreicher Konvertierung, plus unnötiger Kontingentverbrauch. Das Client-Timeout sollte daher mindestens so hoch sein wie `GWDG_TIMEOUT`.
- **Kein lokaler Fallback.** Ist die GWDG-API nicht erreichbar oder der Key ungültig, schlägt die Konvertierung fehl; der Proxy fällt nicht auf eine lokale Docling-Instanz zurück. Für den Betrieb ohne externe Abhängigkeit ist docling-serve lokal die passendere Wahl.

## Lizenz

Die Lizenzangaben widersprechen sich und sind nicht aufgelöst:

- Der **Dateikopf** der Quelldateien nennt eine **BSD-artige** Lizenz.
- Die **GitHub-Angabe** des Repositories lautet **BSD-2-Clause**.
- Die **alte README** nannte **MIT**.

Für diesen Fork gilt die **BSD-2-Clause**-Angabe des Repositories. Der Widerspruch stammt aus dem Upstream und ist dort zu klären; bis dahin sollten Weiterverwender die BSD-2-Clause-Bedingungen zugrunde legen.

## Credits

- **Docling** — IBM Research, die Konvertierungs-Engine hinter der API.
- **GWDG** — Gesellschaft für wissenschaftliche Datenverarbeitung mbH Göttingen, Betrieb der genutzten Docling-API.
- **Open WebUI** — Client, dessen docling-serve-kompatible Schnittstelle dieses Projekt bedient.
- **Marc Schütze** — Autor des Upstream, von dem dieser Fork abstammt.
