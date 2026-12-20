# Import / Export

!!! reference "Referenz"

    Editor
    :   Eigenschaften-Editor ‣ Szene

    Panel
    :   Zonal

    Menü
    :   File ‣ Import und File ‣ Export

<figure markdown="span">
  ![Das Zonal-Panel in den Szeneneigenschaften](../img/panel-file.png){ width="450" }
  <figcaption>Das Zonal-Panel der Szeneneigenschaften.</figcaption>
</figure>

## Operatoren

.osm exportieren
:   Liest die ausgewertete Szene direkt (keine glTF-Zwischendatei), erstellt das Modell mit der OpenStudio-API und
    schreibt eine `.osm`.

.osm importieren
:   Liest eine `.osm` zurück: eine Sammlung pro Raum, ein Mesh-Objekt pro Oberfläche, Teiloberfläche und Verschattungsfläche.

Der Pfeil neben jeder Schaltfläche öffnet ein Menü mit den anderen Formaten. Alle werden über das OpenStudio-Modell konvertiert.

| Format | Export | Import |
| --- | --- | --- |
| OpenStudio-Modell (`.osm`) | ja | ja |
| gbXML (`.xml`) | ja | ja |
| EnergyPlus (`.idf`) | ja | ja |
| SDD (`.xml`) | ja | nur SDD-Ergebnisdateien |
| OpenStudio glTF (`.glb`, `.gltf`) | ja | ja |

## Exportoptionen

Werden im Dateibrowser angezeigt.

Nur Auswahl
:   Nur die ausgewählten Objekte exportieren.

Einheitenskalierung anwenden
:   Koordinaten mit der *Unit Scale* der Szene multiplizieren, sodass eine Blender-Einheit *Unit Scale* Metern entspricht. Die gleichnamige
    Importoption macht das Gegenteil.

Platzhalter-Konstruktionen
:   Für jeden Konstruktionsnamen, den keine Vorlage liefert, eine leere Konstruktion erstellen.

Oberflächen zuordnen
:   Deckungsgleiche Oberflächen verschiedener Räume verknüpfen.

Unübersetzt
:   Nur IDF. Die OpenStudio-Objekte (`OS:`) ohne EnergyPlus-Übersetzung als IDF-Text schreiben.

## Werkzeuge

Ein eingeklapptes Unterpanel unterhalb der Schaltflächen.

In OpenStudioApplication öffnen
:   Die Szene exportieren (neben die `.blend`-Datei oder, bei ungespeicherter Datei, in den temporären Ordner) und in der
    OpenStudio Application öffnen. Die ausführbare Datei wird in den [Einstellungen](preferences.md) festgelegt.

Fehler und Warnungen anzeigen
:   Jede Warnung des letzten Exports oder Imports auflisten und in den Text `Zonal Report` schreiben.

!!! note "Hinweis"
    Lassen sich die OpenStudio-Bindings nicht laden, zeigt das Panel den Grund oberhalb der Schaltflächen an.
