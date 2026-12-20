# Teiloberfläche

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Modus
    :   Object Mode

    Panel
    :   Seitenleiste ‣ Zonal ‣ Modellierung ‣ Teiloberfläche

<figure markdown="span">
  ![Der Abschnitt Teiloberfläche](../../img/panel-modeling-subsurface.png){ width="468" }
  <figcaption>Der Abschnitt Teiloberfläche.</figcaption>
</figure>

## Operatoren

In lose Geometrie verschieben
:   Die ausgewählten Objekte in die Sammlung `Zonal - Loose Geometry` verschieben.

Auswahl projizieren, Alle projizieren
:   Lose Flächen auf die koplanaren Oberflächen des Modells projizieren und in jedem berührten Raum Teiloberflächen
    (Fenster, Türen, ...) erstellen.

## Letzte Operation anpassen

Erstellen
:   Teiloberflächentyp, standardmäßig *Fixed Window*. *Auto* wählt *Door*, wenn die Fläche die Unterkante einer Wand berührt,
    *Skylight* auf einem Dach, sonst *Fixed Window*.

Ebenentoleranz
:   Maximaler Abstand zwischen der losen Fläche und der Oberfläche.

Frühere Projektionen ersetzen
:   Die zuvor aus derselben losen Fläche erzeugten Teiloberflächen entfernen.
