# Tageslicht

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Modus
    :   Object Mode

    Panel
    :   Seitenleiste ‣ Zonal ‣ Modellierung ‣ Tageslicht

Tageslichtsteuerungen, Beleuchtungsstärkekarten und Blendungssensoren sind *Empties*. Ein Objekt gehört zu dem Raum,
in dessen Sammlung es liegt: Verschieben Sie es in eine andere Sammlung, um es in einen anderen Raum zu verschieben.

## Erstellen

Auf den Namen eines Objekts klicken, dann auf eine Oberfläche. Das Objekt wird 30 Zoll (0,762 m) von dieser Oberfläche
entfernt in ihrem Raum platziert. ++esc++ oder die rechte Maustaste bricht ab.

**+**
:   Fügt das Objekt 30 Zoll über dem Boden jedes Raums mit einer ausgewählten Oberfläche hinzu. Eine
    Beleuchtungsstärkekarte bedeckt den Boden.

<figure markdown="span">
  ![Der Boden eines Raums ist ausgewählt (Dach ausgeblendet).](../../img/modeling/daylighting-1.webp)
  <figcaption>Der Boden eines Raums ist ausgewählt (Dach ausgeblendet).</figcaption>
</figure>

<figure markdown="span">
  ![Nach den +-Schaltflächen: eine Beleuchtungsstärkekarte, eine Tageslichtsteuerung und ein Blendungssensor (zur Seite verschoben).](../../img/modeling/daylighting-2.webp)
  <figcaption>Nach den +-Schaltflächen: eine Beleuchtungsstärkekarte, eine Tageslichtsteuerung und ein Blendungssensor (zur Seite verschoben).</figcaption>
</figure>

## Die Objekte

Tageslichtsteuerung
:   Ein Lichtsensor. Der Pfeil zeigt die für die Blendung verwendete Blickrichtung (lokale +Y-Achse): Drehen Sie das
    Objekt, um sie zu ändern. Gelb: primäre Steuerung der Zone, orange: sekundäre, grau: nicht zugewiesen.

Beleuchtungsstärkekarte
:   Ein Raster von Datenpunkten. Das Objekt liegt in einer Ecke; seine Skalierung in X und Y sind die Längen der Karte
    (++s++ ändert die Größe).

Blendungssensor
:   Ein Sensor für Radiance ohne Verknüpfung zu einer Thermischen Zone. Der Pfeil ist seine Blickrichtung.

Die Werte werden im [OpenStudio-Inspektor](../inspector/properties.md) bearbeitet. Die Darstellung folgt dem Schalter
*Overlays anzeigen* des Viewports.

## Thermische Zonen

Eine Thermische Zone verwendet eine primäre und eine sekundäre Tageslichtsteuerung, jede für einen Anteil ihrer
Beleuchtung, sowie eine Beleuchtungsstärkekarte. Eine neue Steuerung oder Karte belegt einen freien Platz der Zone
ihres Raums. Verknüpfungen und Anteile ändern Sie im Inspektor unter *ThermalZone*.

!!! note "Hinweis"
    EnergyPlus dimmt nur vorhandene Leuchten: Die Räume brauchen ein Beleuchtungsobjekt, das die meisten Raumtypen der
    Vorlagendateien enthalten. Eine Steuerung oder Karte, die keine Zone verwendet, bleibt wirkungslos.

## Einschränkungen

- Radiance ignoriert sekundäre Tageslichtsteuerungen und ihren Anteil.
- Die EnergyPlus-Übersetzung von OpenStudio verwirft die Drehung einer Beleuchtungsstärkekarte um die Hochachse.
- Die Objekte werden aus `.osm` importiert und dorthin exportiert; glTF überträgt sie nicht.
