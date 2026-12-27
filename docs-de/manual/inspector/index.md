# OpenStudio-Inspektor

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Panel
    :   Seitenleiste ‣ Zonal ‣ OpenStudio-Inspektor

OpenStudio-Objekte ansehen und bearbeiten. Wählen Sie hier ein Objekt aus und bearbeiten Sie es dann unter [Eigenschaften](properties.md).

## Auswahl

Hierarchie
:   Ein einklappbarer Baum Gebäude / Stockwerk / Raum / Oberfläche, mit Schaltflächen zum Aktualisieren und zum Auswählen der
    Objekte der markierten Zeile im Viewport.

Typ
:   Eine Auswahlliste für den Objekttyp (mit der Anzahl der Objekte) und eine für das Objekt.

<figure markdown="span">
  ![Der Inspektor mit der Typauswahl](../../img/panel-inspector-type.png){ width="320" }
  <figcaption>Auswahl nach Typ.</figcaption>
</figure>

## Schaltflächen

Objekte auswählen (Pfeil)
:   Alles im Viewport auswählen, was zum Objekt gehört: die Oberflächen eines Raums, einer Zone, eines Stockwerks, eines
    Raumtyps oder des ganzen Gebäudes, oder jene, die eine Konstruktion oder einen Zeitplan verwenden. ++shift++
    erweitert die Auswahl. Ausgeblendete Objekte werden nicht ausgewählt. Funktioniert im Objektmodus.

Für Objekte, die in der Szene gespeichert sind:

Hinzufügen (**+**)
:   Ein Objekt des gewählten Typs erstellen.

Entfernen (**-**)
:   Der Export überspringt das Objekt, auch wenn eine Vorlagendatei es enthält. Stellen Sie es in der
    [Bibliothek](../library/library.md) wieder her. Ein Raum oder Gebäude verliert nur seine Inspektorwerte.

Duplizieren und bearbeiten
:   Nur Zeitpläne, siehe [Zeitpläne](schedules.md).

## Abschnitte

- [Eigenschaften](properties.md)
- [Zeitpläne](schedules.md)
