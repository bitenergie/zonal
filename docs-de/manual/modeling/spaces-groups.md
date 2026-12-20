# Räume & Gruppen

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Modus
    :   Object Mode

    Panel
    :   Seitenleiste ‣ Zonal ‣ Modellierung ‣ Räume & Gruppen

<figure markdown="span">
  ![Der Abschnitt Räume & Gruppen](../../img/panel-modeling-spaces.png){ width="465" }
  <figcaption>Der Abschnitt Räume & Gruppen.</figcaption>
</figure>

## Räume aus Plan erstellen

Die ausgewählten horizontalen Flächen (einen 2D-Grundriss) zu Räumen extrudieren: eine Sammlung pro Raum und Geschoss, mit Boden,
Dach und einer Wand pro Kante.

Geschosshöhe, Anzahl Geschosse
:   Höhe eines Geschosses und wie viele gestapelt werden.

Thermische Zone pro Raum
:   Jedem neuen Raum eine Thermische Zone mit seinem Namen geben.

Planflächen entfernen
:   Die Plan-Objekte anschließend löschen.

## Räume aus Mesh erstellen

Ein 3D-Mesh aus mehreren Volumen (geschlossene Hüllen, Räume mit gemeinsamen Wänden, teilweise überlappende Wände) in Räume umwandeln: eine
Sammlung pro umschlossenem Volumen und ein Objekt pro Fläche.

Toleranz
:   Abstand für das Verschweißen.

Modifikatoren anwenden
:   Das Mesh so verwenden, wie die Modifikatoren es formen (Spiegeln, Array, Verfestigen, ...).

Zuerst Flächen schneiden
:   Flächen dort schneiden, wo andere Flächen hindurchgehen, etwa eine Trennwand, die in einer Wand endet, oder sich überlappende Räume.
    Überlappende Volumen werden zu zusätzlichen Räumen.

Koplanare Flächen verschmelzen
:   Sich berührende koplanare Flächen eines Raums zu einer Oberfläche verbinden.

Offene Volumen behalten
:   Auch für ein nicht wasserdichtes Volumen einen Raum erstellen.

Oberflächen schneiden und zuordnen
:   Nur teilweise gemeinsame Wände teilen und die gemeinsamen zuordnen.

Gebäudestockwerke zuweisen
:   Räume nach ihrer tiefsten Ebene in `Story 1`, `Story 2`, ... gruppieren.

Thermische Zone pro Raum
:   Jedem neuen Raum eine Thermische Zone mit seinem Namen geben.

Quell-Mesh entfernen
:   Die ausgewählten Mesh-Objekte anschließend löschen.

## Attribute für ausgewählte Räume setzen

Werte jedem Raum zuweisen, der eine ausgewählte Oberfläche hat. Leere Felder bleiben unverändert.

Raumtyp, Thermische Zone, Gebäudestockwerk, Gebäudeeinheit, Konstruktionssatz
:   Die zuzuweisenden Werte, gewählt aus der [Namensbibliothek](../library/library.md).

Neue Thermische Zone pro Raum
:   Die Zone jedes Raums wie den Raum benennen.

## Zone pro Raum

Jedem Raum eine eigene Thermische Zone geben, benannt wie der Raum.
