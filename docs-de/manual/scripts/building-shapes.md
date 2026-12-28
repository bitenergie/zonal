# Standard-Gebäudeformen erstellen

!!! reference "Referenz"

    Panel
    :   Seitenleiste ‣ Zonal-Daten ‣ Skripte

    Ordner
    :   Create Standard Building Shapes

Erzeugen einen gestapelten Grundriss (Stockwerke, Räume, optional Rand-/Kernzonierung). Sie laufen auf einem leeren Modell, und das Ergebnis wird der Szene als neue Sammlung **hinzugefügt**.

Die Skriptnamen bleiben wie in der Oberfläche englisch.

Alle Formgeneratoren haben außerdem diese Variablen: **Anzahl Geschosse** (1), **Geschosshöhe (m)** (3.8),
**Höhe des Zwischenraums (m)** (1) und **Tiefe der Randzone (m)** (4.57). Bei einer Randzonentiefe von 0 wird das Geschoss
in wenige einfache Zonen geteilt; bei einer Tiefe über 0 erhält jedes Geschoss Randzonen plus Kernzonen. Jedes Geschoss wird zu einem
Gebäudestockwerk (`Story 1`, `Story 2`, ...), und die Räume heißen `Story 1 West Perimeter Space`, `Story 1 Core Space` usw.

Die Bilder zeigen jede Form mit den Standardwerten im Darstellungsmodus [**Oberflächentyp**](../rendering.md).

## Set Courtyard Floor Plan

Gebäude um einen zentralen Innenhof, mit optionaler Rand-/Kernzonierung, in Stockwerken gestapelt.

Variablen
:   Gebäudelänge (m) (50)<br>
    Gebäudebreite (m) (30)<br>
    Länge des Innenhofs (m) (15)<br>
    Breite des Innenhofs (m) (5)

<figure markdown="span">
  ![Innenhof-Grundriss mit den Standardwerten, nach Oberflächentyp eingefärbt](../../img/shapes/courtyard.webp){ width="600" }
  <figcaption>Grundriss mit Innenhof.</figcaption>
</figure>

## Set H-Shape Floor Plan

H-förmiges Gebäude mit optionaler Rand-/Kernzonierung, in Stockwerken gestapelt.

Variablen
:   Gebäudelänge (m) (40)<br>
    Linke Breite (m) (40)<br>
    Mittlere Breite (m) (10)<br>
    Rechte Breite (m) (40)<br>
    Länge linkes Ende (m) (15)<br>
    Länge rechtes Ende (m) (15)<br>
    Versatz oberes linkes Ende (m) (15)<br>
    Versatz oberes rechtes Ende (m) (15)

<figure markdown="span">
  ![H-förmiger Grundriss mit den Standardwerten, nach Oberflächentyp eingefärbt](../../img/shapes/h-shape.webp){ width="600" }
  <figcaption>H-förmiger Grundriss.</figcaption>
</figure>

## Set L-Shape Floor Plan

L-förmiges Gebäude mit optionaler Rand-/Kernzonierung, in Stockwerken gestapelt.

Variablen
:   Gebäudelänge (m) (40)<br>
    Gebäudebreite (m) (40)<br>
    Breite unteres Ende (m) (20)<br>
    Länge oberes Ende (m) (20)

<figure markdown="span">
  ![L-förmiger Grundriss mit den Standardwerten, nach Oberflächentyp eingefärbt](../../img/shapes/l-shape.webp){ width="600" }
  <figcaption>L-förmiger Grundriss.</figcaption>
</figure>

## Set Rectangular Floor Plan

Rechteckiges Gebäude mit optionaler Rand-/Kernzonierung, in Stockwerken gestapelt.

Variablen
:   Gebäudelänge (m) (40)<br>
    Gebäudebreite (m) (20)

<figure markdown="span">
  ![Rechteckiger Grundriss mit den Standardwerten, nach Oberflächentyp eingefärbt](../../img/shapes/rectangle.webp){ width="600" }
  <figcaption>Rechteckiger Grundriss.</figcaption>
</figure>

## Set T-Shape Floor Plan

T-förmiges Gebäude mit optionaler Rand-/Kernzonierung, in Stockwerken gestapelt.

Variablen
:   Gebäudelänge (m) (40)<br>
    Gebäudebreite (m) (40)<br>
    Breite oberes Ende (m) (20)<br>
    Länge unteres Ende (m) (20)<br>
    Versatz linkes Ende (m) (10)

<figure markdown="span">
  ![T-förmiger Grundriss mit den Standardwerten, nach Oberflächentyp eingefärbt](../../img/shapes/t-shape.webp){ width="600" }
  <figcaption>T-förmiger Grundriss.</figcaption>
</figure>

## Set U-Shape Floor Plan

U-förmiges Gebäude mit optionaler Rand-/Kernzonierung, in Stockwerken gestapelt.

Variablen
:   Gebäudelänge (m) (40)<br>
    Linke Breite (m) (40)<br>
    Rechte Breite (m) (40)<br>
    Länge linkes Ende (m) (15)<br>
    Länge rechtes Ende (m) (15)<br>
    Versatz linkes Ende (m) (25)

<figure markdown="span">
  ![U-förmiger Grundriss mit den Standardwerten, nach Oberflächentyp eingefärbt](../../img/shapes/u-shape.webp){ width="600" }
  <figcaption>U-förmiger Grundriss.</figcaption>
</figure>
