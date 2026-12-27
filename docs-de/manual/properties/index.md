# Eigenschaften

!!! reference "Referenz"

    Editor
    :   3D-Viewport oder Eigenschaften-Editor ‣ Objekt ‣ Zonal

    Panel
    :   Seitenleiste ‣ Zonal ‣ Eigenschaften

<figure markdown="span">
  ![Das Panel Eigenschaften](../../img/panel-properties.png){ width="320" }
  <figcaption>Das Panel Eigenschaften einer Wand.</figcaption>
</figure>

Das Panel bearbeitet das **aktive** Mesh-Objekt. Leer oder *Standard* bedeutet „OpenStudio-Standard verwenden“.

!!! tip "Tipp"
    ++alt++ beim Bestätigen eines Werts wendet ihn auf **jedes ausgewählte** Objekt an.

## Oberfläche

Oberflächentyp
:   Wand, Boden, Dach, einer der Teiloberflächentypen, ein Verschattungstyp oder eine Innentrennwand.

Übergeordnete Oberfläche
:   Nur Teiloberflächen: die Oberfläche, die sie enthält.

Raum
:   Nur Raumverschattung: der Raum, zu dem sie gehört.

Konstruktion
:   Konstruktion dieser Oberfläche.

Transmissions-Zeitplan
:   Nur Verschattungsflächen.

## Feldschaltflächen

Die Schaltflächen neben einem Feld:

Neu
:   Ein benanntes Objekt erstellen und zuweisen.

Objekte auswählen
:   Alles auswählen, was zum genannten Raum, zur Zone, zum Stockwerk usw. gehört oder die Konstruktion oder den Zeitplan
    verwendet. Bei einer übergeordneten oder angrenzenden Oberfläche: diese Oberfläche auswählen. ++shift++ erweitert die
    Auswahl.

Oberfläche wählen
:   Pipette: eine Oberfläche im Viewport anklicken.

Löschen
:   Den Wert von den ausgewählten Objekten entfernen.

## Abschnitte

Werden für Verschattungsflächen nicht angezeigt.

- [Raum](space.md)
- [Thermische Zone](thermal-zone.md)
- [Randbedingung](boundary.md)
