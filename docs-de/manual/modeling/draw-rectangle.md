# Rechteck zeichnen

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Modus
    :   Object Mode

    Werkzeug
    :   Werkzeugleiste ‣ Rechteck zeichnen

<figure markdown="span">
  ![Erste Ecke angeklickt: Das Rechteck folgt der Maus auf der Wand.](../../img/modeling/draw-rectangle-1.webp)
  <figcaption>Erste Ecke angeklickt: Das Rechteck folgt der Maus auf der Wand.</figcaption>
</figure>

<figure markdown="span">
  ![Zweiter Klick: Mit angehakter Automatischer Randbedingung wird aus dem Rechteck ein Fenster.](../../img/modeling/draw-rectangle-2.webp)
  <figcaption>Zweiter Klick: Mit angehakter Automatischer Randbedingung wird aus dem Rechteck ein Fenster.</figcaption>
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
