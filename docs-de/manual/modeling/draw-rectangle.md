# Rechteck zeichnen

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Modus
    :   Object Mode

    Werkzeug
    :   Werkzeugleiste ‣ Rechteck zeichnen

<figure markdown="span">
  ![Ein Rechteck auf einer Wand zeichnen](../../img/view-draw-rectangle-tool.png)
  <figcaption>Das Werkzeug „Rechteck zeichnen“.</figcaption>
</figure>

Eine Ecke anklicken, dann die gegenüberliegende Ecke ziehen oder anklicken. Punkte rasten an Vertices, Kantenmittelpunkten und Kanten ein.

!!! tip "Tipp"
    Mit den Standardeinstellungen zeichnet das Werkzeug **Fenster**. Entfernen Sie die Haken bei *In lose Geometrie klonen* und *Automatische Randbedingung*,
    um echte Oberflächen zu zeichnen.

## Werkzeugeinstellungen

Werden in der Kopfzeile des Werkzeugs angezeigt.

Feste Breite, Feste Höhe
:   Diese Abmessung festlegen (0 = durch Ziehen festgelegt). Sind beide gesetzt, platziert ein Klick das Rechteck.

Einrastschritt
:   Rasterschritt bei gedrückter ++ctrl++-Taste.

In lose Geometrie klonen
:   Das Rechteck in die Sammlung `Zonal - Loose Geometry` verschieben: eine Zeichenhilfe, die nie exportiert wird.

Automatische Randbedingung
:   Das Rechteck auf die Oberfläche projizieren, auf der es liegt, und eine Teiloberfläche erstellen. Der Typ wird automatisch gewählt:
    *Tür*, wenn es die Unterkante einer Wand berührt, *Dachfenster* auf einem Dach.

## Letzte Operation anpassen

Breite, Höhe
:   Die Größe des soeben gezeichneten Rechtecks ändern.
