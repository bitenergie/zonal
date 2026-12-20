# 3D

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Modus
    :   Edit Mode

    Panel
    :   Seitenleiste ‣ Zonal ‣ Mesh-Werkzeuge ‣ 3D

## 2D-Flächen extrudieren

Jede ausgewählte Fläche nach oben extrudieren: eine Wand pro Kante (gemeinsam zwischen Nachbarflächen), die ursprüngliche Fläche bleibt als
Boden. Ohne ausgewählte Flächen werden die ausgewählten Kanten zu Wänden.

Höhe
:   Wandhöhe.

Dachfläche
:   Eine Fläche oben behalten.

![Flache Bodenflächen, vor und nach dem Extrudieren zu Wänden mit einer Dachfläche oben](../../img/reference/mesh_extrude-2d-faces.png)

## Schneiden

Den Bearbeitungsmodus verlassen und [Schneiden](../modeling/surface.md#surface-matching) auf die ausgewählten Objekte anwenden.

## Dachersteller

Über jeder ausgewählten horizontalen Fläche ein Walmdach erstellen. Flächen mit gemeinsamen Kanten erhalten ein Dach über ihrem vereinigten Umriss,
und ein Grundriss innerhalb eines anderen ist ein Loch.

Größe
:   *Neigung* (Dachwinkel) oder *Höhe* (First über der Traufe).

Dachüberstand
:   Die Traufe nach außen verschieben.

Grundfläche entfernen
:   Die Grundrissfläche löschen.

![Ein flacher Grundriss und das darüber erstellte Walmdach](../../img/reference/mesh_roof-builder.png)
