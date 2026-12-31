# Ergebnisse

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Panel
    :   Seitenleiste ‣ Zonal-Daten ‣ Ergebnisse

<figure markdown="span">
  ![Das Panel Ergebnisse vor dem Laden einer Datei](../../img/panel-results.png){ width="320" }
  <figcaption>Das Panel Ergebnisse.</figcaption>
</figure>

EnergyPlus-Ergebnisse auf dem Modell animieren. Die Werte werden als Keyframes gesetzt, sie lassen sich also abspielen und rendern.

## Optionen

SQL-Datei
:   Eine `eplusout.sql`, mit Schaltflächen zum Durchsuchen und Laden.

Zeitraum, Häufigkeit
:   Simulationszeitraum und Berichtshäufigkeit.

Variable
:   Die Ausgabevariable, gewählt aus der Liste.

Schlüsselfilter
:   Nur Schlüssel, die diesen Text enthalten.

Nur ausgewählte Objekte
:   Die Zuordnung auf die Auswahl beschränken.

Variable anwenden
:   Den Wert als Keyframe auf jede Oberfläche (nach Objektname) oder Zone (nach Thermischer Zone, Raum oder Sammlung) setzen.

Löschen
:   Keyframes und Beschriftungen entfernen und die ursprünglichen Materialien wiederherstellen.

## Abschnitte

Werden angezeigt, sobald eine Datei geladen ist.

- [Heatmap](heatmap.md)
- [Beschriftungen](labels.md)
- [Animation](animation.md)
- HLK-Anlagen: Dieselbe Datei zeigt auch [Ergebnisse auf den Nodes](../hvac/results.md) des Node-Editors.
