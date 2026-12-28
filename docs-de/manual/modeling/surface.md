# Oberfläche

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Modus
    :   Object Mode

    Panel
    :   Seitenleiste ‣ Zonal ‣ Modellierung ‣ Oberfläche

<figure markdown="span">
  ![Der Abschnitt Oberfläche](../../img/panel-modeling-surface.png){ width="415" }
  <figcaption>Der Abschnitt Oberfläche.</figcaption>
</figure>

## Oberflächenzuordnung

Bereich
:   *Auswahl* (Paare mit mindestens einer ausgewählten Oberfläche) oder *Gesamtes Modell*.

Zuordnen
:   Die Randbedingung `Surface` auf gegenüberliegenden Oberflächen **verschiedener** Räume setzen und sie miteinander verknüpfen.
    Teilweise überlappende Oberflächen werden geteilt, und der gemeinsame Teil wird zugeordnet.

Zuordnung aufheben
:   Die Zuordnung wieder entfernen.

Schneiden
:   Nur Oberflächen teilen, wo eine eine andere durchdringt oder überlappt.
    Mehrere Oberflächen schneiden gemeinsam: Die Wände eines Schachts schneiden seinen Umriss aus einem flachen
    oder geneigten Dach. Oberflächen mit Teiloberflächen werden nicht geschnitten, wo eine andere sie durchdringt.

### Letzte Operation anpassen

Toleranz
:   Abstand, innerhalb dessen Oberflächen als sich berührend gelten.

Konstruktionen zurücksetzen
:   Fest zugewiesene Konstruktionen von zugeordneten Oberflächen entfernen, damit sie wieder den Innenstandard ihres Raums verwenden.

<figure markdown="span">
  ![Vor Zuordnen: zwei versetzte Räume (Dächer ausgeblendet), nach Randbedingung eingefärbt. Grau bedeutet nicht gesetzt.](../../img/modeling/match-1.webp)
  <figcaption>Vor Zuordnen: zwei versetzte Räume (Dächer ausgeblendet), nach Randbedingung eingefärbt. Grau bedeutet nicht gesetzt.</figcaption>
</figure>

<figure markdown="span">
  ![Nach Zuordnen für das gesamte Modell: Die Wände sind geteilt, und der gemeinsame Teil hat die Randbedingung Surface (grün).](../../img/modeling/match-2.webp)
  <figcaption>Nach Zuordnen für das gesamte Modell: Die Wände sind geteilt, und der gemeinsame Teil hat die Randbedingung Surface (grün).</figcaption>
</figure>

<figure markdown="span">
  ![Vor Schneiden: Die ausgewählte Wand des Büros ist eine einzige Oberfläche.](../../img/modeling/intersect-1.webp)
  <figcaption>Vor Schneiden: Die ausgewählte Wand des Büros ist eine einzige Oberfläche.</figcaption>
</figure>

<figure markdown="span">
  ![Nach Schneiden: Die Wand ist dort geteilt, wo der andere Raum beginnt. Randbedingungen ändern sich nicht.](../../img/modeling/intersect-2.webp)
  <figcaption>Nach Schneiden: Die Wand ist dort geteilt, wo der andere Raum beginnt. Randbedingungen ändern sich nicht.</figcaption>
</figure>

## Flächen trennen

Jedes ausgewählte Mesh mit mehreren Flächen durch ein Objekt pro Fläche ersetzen (`name`, `name.001`, ...). Benutzerdefinierte Eigenschaften werden kopiert,
und ein fehlender Oberflächentyp wird aus der Neigung der Fläche gesetzt.

Oberflächentyp setzen
:   Den automatischen Oberflächentyp unter *Letzte Operation anpassen* ausschalten.

<figure markdown="span">
  ![Vor Flächen trennen: Der Quader ist ein einziges Objekt.](../../img/modeling/separate-faces-1.webp)
  <figcaption>Vor Flächen trennen: Der Quader ist ein einziges Objekt.</figcaption>
</figure>

<figure markdown="span">
  ![Nach Flächen trennen: Jede Fläche ist ein eigenes Objekt mit einem Oberflächentyp. Eine Wand ist ausgewählt.](../../img/modeling/separate-faces-2.webp)
  <figcaption>Nach Flächen trennen: Jede Fläche ist ein eigenes Objekt mit einem Oberflächentyp. Eine Wand ist ausgewählt.</figcaption>
</figure>
