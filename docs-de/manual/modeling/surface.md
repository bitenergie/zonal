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

### Letzte Operation anpassen

Toleranz
:   Abstand, innerhalb dessen Oberflächen als sich berührend gelten.

Konstruktionen zurücksetzen
:   Fest zugewiesene Konstruktionen von zugeordneten Oberflächen entfernen, damit sie wieder den Innenstandard ihres Raums verwenden.

## Flächen trennen

Jedes ausgewählte Mesh mit mehreren Flächen durch ein Objekt pro Fläche ersetzen (`name`, `name.001`, ...). Benutzerdefinierte Eigenschaften werden kopiert,
und ein fehlender Oberflächentyp wird aus der Neigung der Fläche gesetzt.

Oberflächentyp setzen
:   Den automatischen Oberflächentyp unter *Letzte Operation anpassen* ausschalten.
