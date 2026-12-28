# Berichte

!!! reference "Referenz"

    Panel
    :   Seitenleiste ‣ Zonal-Daten ‣ Skripte

    Ordner
    :   Reports

Dateien schreiben oder Probleme auflisten, ohne die Szene zu ändern.

Die Bilder zeigen die Skripte vor und nach dem Ausführen an einem kleinen Beispielmodell.

## Export RPX File

Die Geometrie einer Thermischen Zone als RPX-Datei schreiben.

Variablen
:   Thermal Zone to Export (Auswahl aus dem Modell)<br>
    Output Path (Datei)

Hinweis
:   Modell unverändert

## OSM Diagnostic Script

Nach ungültigen Objekten, entarteten oder winzigen Oberflächen, doppelter Geometrie und doppelten Vertices suchen; optional die Verursacher aus dem Modell entfernen.

Variablen
:   Remove Objects with Errors? (ein)<br>
    Remove Objects with Warnings? (aus)

<figure markdown="span">
  ![Auf der hinteren Wand liegt eine zweite Fläche (für dieses Bild im Vordergrund gezeichnet).](../../img/scripts/diagnostic-1.webp)
  <figcaption>Auf der hinteren Wand liegt eine zweite Fläche (für dieses Bild im Vordergrund gezeichnet).</figcaption>
</figure>

<figure markdown="span">
  ![Das Duplikat ist entfernt.](../../img/scripts/diagnostic-2.webp)
  <figcaption>Das Duplikat ist entfernt.</figcaption>
</figure>

## Space Type Report

Eine CSV mit Grundflächen und Lastdichten pro Gebäude, Stockwerk, Raumtyp und Raum schreiben.

Variablen
:   Save Space Type Report As (Datei)

Hinweis
:   Modell unverändert
