# Vorlage & Bibliothek

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Panel
    :   Seitenleiste ‣ Zonal-Daten ‣ Vorlage & Bibliothek

<figure markdown="span">
  ![Das Panel Vorlage & Bibliothek](../../img/panel-library.png){ width="320" }
  <figcaption>Vorlagen und die Namensbibliothek.</figcaption>
</figure>

## Vorlage

Standard
:   Die mitgelieferte `MinimalTemplate.osm` als Hauptvorlage setzen.

.osm hinzufügen…
:   Raumtypen, Konstruktionssätze, Konstruktionen und Zeitpläne weiterer `.osm`- oder `.idf`-Dateien hinzufügen.

Jede Datei wird mit einem **X** zum Entfernen aufgelistet. Ein Klick auf den Namen öffnet ihren Ordner.

Aus Importen behalten
:   Importierte `.osm`- und `.idf`-Dateien, deren Konstruktionen, Zeitpläne und Raumtypen wie die einer Vorlage bereitstehen.
    Siehe [Unbekannte Werte behalten](../file.md#keep-unknown-values).

## Wann eine Vorlage gelesen wird

1. **Beim Auswählen der Datei** erscheinen ihre Namen in der Bibliothek und in den Auswahllisten, und der Inspektor zeigt ihre Werte.
2. **Beim Export** (`.osm`, gbXML, IDF, SDD) **oder beim Ausführen eines Skripts auf der Szene** wird die Datei erneut gelesen (eine geänderte
   `.idf` wird erneut übersetzt) und ihre Objekte werden ins Modell kopiert. Ihre Räume, Zonen und Stockwerke werden entfernt.

Die Blender-Szene wird nicht verändert. Der glTF-Export verwendet keine Vorlagen.

## Abschnitte

- [Bibliothek](library.md)
- [Zusätzliche Objekte](extra-objects.md)
