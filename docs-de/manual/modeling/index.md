# Modellierung

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Modus
    :   Object Mode

    Panel
    :   Seitenleiste ‣ Zonal ‣ Modellierung

    Pie-Menü
    :   ++ctrl+shift+o++

<figure markdown="span">
  ![Das Panel Modellierung mit seinen Unterpanels](../../img/panel-modeling.png){ width="320" }
  <figcaption>Das Panel Modellierung.</figcaption>
</figure>

Das Panel selbst enthält das [Info-Werkzeug](info-tool.md). Die anderen Werkzeuge befinden sich in seinen Abschnitten.

- [Rechteck zeichnen](draw-rectangle.md)
- [Info-Werkzeug](info-tool.md)
- [Oberfläche](surface.md)
- [Bereinigen](cleanup.md)
- [Teiloberfläche](subsurface.md)
- [Räume & Gruppen](spaces-groups.md)
- [Verschattung](shading.md)

## Pie-Menü

++ctrl+shift+o++ öffnet Rechteck zeichnen, Flächen trennen, Auswahl zuordnen, Info-Werkzeug, Attribute setzen, Nach Oberflächentyp einfärben
und Farbe aus.

## Wahl des Geometriewerkzeugs { #choosing-a-geometry-tool }

OpenStudio-Geometrie lässt sich mit verschiedenen Werkzeugen erstellen. Die folgenden Hinweise, einschließlich der
Spalten FloorspaceJS und SketchUp-Plug-in in der Matrix, sind an die [Funktionsübersicht der OpenStudio
Coalition](https://openstudiocoalition.org/about/features/) angelehnt und um Zonal erweitert.

- **FloorspaceJS**, der Geometrieeditor in der OpenStudio Application, ist in der Regel schneller, wenn einfache
  Geometrie genügt und keine 3D-Zeichnungsdateien oder Geometrie aus anderen Modellen gebraucht werden. Es erzeugt
  einfachere Elemente, die schneller simulieren.
- **Das SketchUp-Plug-in** kann nötig sein für kompliziertere 3D-Formen oder für Zeichnungs- und Modelldateien von
  Drittanbietern.
- **Zonal** deckt in Blender dasselbe Feld ab wie das SketchUp-Plug-in: freies 3D-Modellieren, die Importer von
  OpenStudio und Blender sowie IFC über [Skripte](../scripts/ifc.md). Einfache Gebäude entstehen auch schnell, durch
  [Extrudieren eines Grundrisses](spaces-groups.md) oder mit den
  [Formgeneratoren](../scripts/building-shapes.md).

In FloorspaceJS erstellte Geometrie kann als `.osm`-Datei nach SketchUp oder Zonal übernommen werden, FloorspaceJS
erkennt jedoch keine Geometrie aus anderen Quellen. Manchmal ist es deshalb sinnvoll, mit einfachen Formen in
FloorspaceJS zu beginnen und für spätere, detailliertere Darstellungen zu SketchUp oder Zonal zu wechseln.

### Matrix der Geometriewerkzeuge { #building-geometry-tool-matrix }

| Funktion | FloorspaceJS | SketchUp-Plug-in | Zonal |
| --- | :---: | :---: | :---: |
| 2D-Grundrisse nachzeichnen | X | X | X |
| Thermische Zonen, Raumtypen, Konstruktionssätze zuweisen | X | X | X |
| Fenster und Türen hinzufügen | X | X | X |
| Tageslichtsteuerungen hinzufügen | X | X | X |
| Verschattung von Gebäude und Fenstern | X | X | X |
| Reibungsloser Wechsel zwischen OpenStudio Application und Geometrieeditor | X | + | + |
| Standard-Gebäudeformen (Rechteck, L, T, U, H, Innenhof) |  | X | X |
| Oberflächen verschneiden und zuordnen | X | X | X |
| Komplexe 3D-Formen zeichnen |  | X | X |
| IDF, gbXML, OSM, SDD importieren |  | X | X¹ |
| IFC importieren |  |  | X² |
| CAD-Dateien von Drittanbietern nutzen |  | X | X³ |
| Detaillierte Elemente zur Tageslichtanalyse hinzufügen |  | X | X⁴ |
| Plug-in-spezifische OpenStudio Measures |  | X | ⁵ |

\+ Sie können zwischen der OpenStudio Application und dem Werkzeug hin- und herwechseln, erzeugen dabei aber leichter
Modellfehler, wenn Sie nicht sorgfältig sind. Bei Zonal baut [.osm exportieren](../file.md) ein neues Modell
aus Szene, Vorlagen, Inspektor und Node-Editor auf. [HLK-Anlagen](../hvac/check-export.md#import) liest der Import zurück, außer
Komponenten, die der Editor nicht kennt. Raumlasten und andere Objekte, die Sie in der OpenStudio Application ergänzt haben,
liest er nicht zurück, und sie können im nächsten Export fehlen.

1. SDD: nur SDD-Ergebnisdateien, siehe [Import / Export](../file.md).
2. Mit den [IFC-Skripten](../scripts/ifc.md), die das Add-on Bonsai benötigen.
3. Über die Importer von Blender, etwa DXF (eine Erweiterung), OBJ und STL: siehe
   [Aus einer 2D-Zeichnung](../../workflows/from-2d-drawing.md) und [Aus einem 3D-Modell](../../workflows/from-3d-model.md).
4. [Beleuchtungsstärkekarten und Blendungssensoren](daylighting.md).
5. Zonal führt keine Measures aus. Die *Benutzerskripte* des SketchUp-Plug-ins sind in das
   [Skripte-Panel](../scripts/index.md) portiert.
