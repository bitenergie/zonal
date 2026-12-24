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

<figure markdown="span">
  ![Ein Grundriss aus drei horizontalen Flächen, alle ausgewählt.](../../img/modeling/spaces-diagram-1.webp)
  <figcaption>Ein Grundriss aus drei horizontalen Flächen, alle ausgewählt.</figcaption>
</figure>

<figure markdown="span">
  ![Nach Räume aus Plan erstellen mit zwei Geschossen: sechs Räume (obere Dächer ausgeblendet).](../../img/modeling/spaces-diagram-2.webp)
  <figcaption>Nach Räume aus Plan erstellen mit zwei Geschossen: sechs Räume (obere Dächer ausgeblendet).</figcaption>
</figure>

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

<figure markdown="span">
  ![Ein Mesh aus zwei aneinandergrenzenden Volumen.](../../img/modeling/spaces-mesh-1.webp)
  <figcaption>Ein Mesh aus zwei aneinandergrenzenden Volumen.</figcaption>
</figure>

<figure markdown="span">
  ![Nach Räume aus Mesh erstellen: zwei Räume mit getrennten Oberflächen und einer zugeordneten Wand (Dächer ausgeblendet).](../../img/modeling/spaces-mesh-2.webp)
  <figcaption>Nach Räume aus Mesh erstellen: zwei Räume mit getrennten Oberflächen und einer zugeordneten Wand (Dächer ausgeblendet).</figcaption>
</figure>

## Attribute für ausgewählte Räume setzen

Werte jedem Raum zuweisen, der eine ausgewählte Oberfläche hat. Leere Felder bleiben unverändert.

Raumtyp, Thermische Zone, Gebäudestockwerk, Gebäudeeinheit, Konstruktionssatz
:   Die zuzuweisenden Werte, gewählt aus der [Namensbibliothek](../library/library.md).

Neue Thermische Zone pro Raum
:   Die Zone jedes Raums wie den Raum benennen.

<figure markdown="span">
  ![Zwei von drei Räumen über ihre Böden ausgewählt, nach Raumtyp eingefärbt.](../../img/modeling/attributes-1.webp)
  <figcaption>Zwei von drei Räumen über ihre Böden ausgewählt, nach Raumtyp eingefärbt.</figcaption>
</figure>

<figure markdown="span">
  ![Nach dem Setzen eines Büro-Raumtyps für die ausgewählten Räume: Nur diese ändern sich.](../../img/modeling/attributes-2.webp)
  <figcaption>Nach dem Setzen eines Büro-Raumtyps für die ausgewählten Räume: Nur diese ändern sich.</figcaption>
</figure>

## Zone pro Raum

Jedem Raum eine eigene Thermische Zone geben, benannt wie der Raum.

<figure markdown="span">
  ![Drei Räume ohne thermische Zone.](../../img/modeling/zone-per-space-1.webp)
  <figcaption>Drei Räume ohne thermische Zone.</figcaption>
</figure>

<figure markdown="span">
  ![Nach Zone pro Raum: Jeder Raum hat eine eigene Zone und Farbe.](../../img/modeling/zone-per-space-2.webp)
  <figcaption>Nach Zone pro Raum: Jeder Raum hat eine eigene Zone und Farbe.</figcaption>
</figure>
