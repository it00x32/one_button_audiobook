<p align="center">
  <img src="assets/logo.png" alt="One Button Audiobook Logo" width="180" />
</p>

# One Button Audiobook

Eine Home-Assistant-Custom-Integration im Stil des *Hörspielhelfers* auf Basis von **Music Assistant**: Wähle einen Hörspiel-Interpreten (z. B. *Sherlock Holmes Chronicles* über Apple Music oder lokale Dateien) und einen Lautsprecher — ein einzelner Knopfdruck (z. B. per Fernbedienung am Bett) startet jeden Abend automatisch die nächste Folge.

## Features

- **Ein-Knopf-Bedienung (`Play next episode`):** Spielt das nächste durchnummerierte Album ab und zählt automatisch weiter.
- **Stoppt automatisch nach dem Album:** Setzt die Music-Assistant-Warteschlange immer mit `enqueue: replace` und `radio_mode: false` (fest eingebaut, nicht abschaltbar).
- **Kein Endlos-Loop:** Nach der letzten Folge stoppt die Serie sauber, bis neue Folgen synchronisiert werden oder die nächste Folge manuell geändert wird.
- **Aktuelle Folge wiederholen (`Replay current episode`):** Perfekt, wenn man am Vorabend eingeschlafen ist — spielt die letzte Folge nochmal ab, ohne weiterzuzählen.
- **Wiedergabe stoppen (`Stop playback`):** Stoppt die Wiedergabe auf dem konfigurierten Lautsprecher, ohne die Folgen-Position zu verändern.
- **Editierbare nächste Folge (`Next episode`):** Direkt z. B. auf Folge `21` stellen, wenn man Folgen 1–20 bereits kennt.
- **Optionale Start-Lautstärke:** Setzt den Ziel-Lautsprecher vor dem Start automatisch auf eine gewünschte Lautstärke (z. B. 25 %).
- **Optionale TTS-Ansage vor dem Start:** Sagt Interpret und Folgentitel vor dem Abspielen per Music Assistant (`music_assistant.play_announcement`) und beliebiger TTS-Entität (z. B. Piper) an — standardmäßig deaktiviert, Text mit `{artist}`, `{title}`, `{episode}`, `{total}` anpassbar.
- **Natürliche Folgen-Sortierung & Sync (`Sync albums`):** Sortiert `Folge 1`, `Folge 2`, …, `Folge 10`, `Folge 131.1`, `Folge 131.2` korrekt numerisch, dedupliziert Bibliothek & Streaming-Provider und behält beim erneuten Sync die aktuelle Position bei.
- **Gesamtanzahl als Sensor (`Synced albums` / `Gesyncte Alben`):** Zeigt direkt die Gesamtanzahl der synchronisierten Alben als eigene Sensor-Entity an.
- **Stabile Buttons & jederzeit wechselbarer Interpret:** Alle Entities gehören zu einem festen Gerät (Standard: `One Button Audiobook`). Der Interpret lässt sich jederzeit über **Konfigurieren** wechseln (lädt Alben neu und startet bei Folge 1), ohne deine Fernbedienungs-Automation anzupassen.

## Voraussetzungen

- Home Assistant `2024.12.0` oder neuer
- Eingerichtete **Music Assistant**-Integration (`music_assistant`) mit mindestens einem konfigurierten Musik-Provider (z. B. Apple Music, lokale Dateien, Spotify etc.) und mindestens einem `media_player`-Lautsprecher.

## Installation

### Über HACS (Custom Repository)
1. In Home Assistant **HACS → Custom repositories** öffnen.
2. Repository-URL `https://github.com/it00x32/one_button_audiobook` hinzufügen (Kategorie: **Integration**).
3. **One Button Audiobook** installieren und Home Assistant neu starten.

### Manuell
Den Ordner `custom_components/one_button_audiobook` nach `/config/custom_components/one_button_audiobook` kopieren und Home Assistant neu starten.

## Einrichtung

1. **Einstellungen → Geräte & Dienste → Integration hinzufügen → One Button Audiobook**
2. Namen (Standard: `One Button Audiobook`), Music-Assistant-Instanz, Ziel-Lautsprecher und optional Start-Lautstärke wählen.
3. Interpreten direkt suchen (oder später jederzeit über **Konfigurieren** auswählen bzw. wechseln).

## Beispiel-Automation (Fernbedienung am Bett)

```yaml
alias: "Bett-Schalter: Nächste Hörspiel-Folge"
trigger:
  - platform: state
    entity_id: event.nachttisch_taster
action:
  - action: button.press
    target:
      entity_id: button.one_button_audiobook_play_next_episode
```
