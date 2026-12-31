# Arbeitsabläufe

Vier Wege, ein Gebäude nach Zonal zu bringen, je nachdem, womit Sie beginnen. Jeder Arbeitsablauf endet gleich:
das Modell mit den [Darstellungs](../manual/rendering.md)modi prüfen, die gemeinsamen Wände **zuordnen**, dann **.osm exportieren**
(siehe [Erste Schritte](../get-started.md), Schritte 8 bis 10).

| Sie beginnen mit | Kapitel |
| --- | --- |
| Nichts oder einem Bild (Skizze, Scan, Luftbild, Planbild) | [Von null oder aus einem Bild](from-zero-or-picture.md) |
| Einer 2D-Zeichnung (DXF, DWG) | [Aus einer 2D-Zeichnung](from-2d-drawing.md) |
| Einem 3D-Modell (gbXML, glTF, GeoJSON, OBJ, STL) | [Aus einem 3D-Modell](from-3d-model.md) |
| Einem in Bonsai geöffneten IFC-Projekt | [Aus IFC](from-ifc.md) |

Ist das Gebäude fertig, fügt [Eine HLK-Anlage](hvac-system.md) ihm eine Heizung hinzu, simuliert es und zeigt die Ergebnisse.

Importierte Geometrie muss oft repariert werden. Die Befehle unter **Bereinigen** zeigen die Unterseiten von
[Aus einem 3D-Modell](from-3d-model.md#cleanup-workflows).

Zu jeder Aufgabe gibt es ein kurzes Video (mit **englischer** Oberfläche). Unten links zeigt jedes Video die gedrückten
Tasten und Maustasten; ein farbiger Kreis um den Mauszeiger markiert einen Klick: gelb für die linke Taste, blau für
die rechte, grün für die mittlere.

!!! tip "Tipp"
    Zonal liest **eine einzige Sache**: Blender-Meshes. Ein Raum ist eine Sammlung, eine Oberfläche ist eine Mesh-Fläche mit einem *Oberflächentyp*.
    Alles, was Blender importieren kann, ist eine mögliche Quelle; die Arbeit besteht darin, seine Geometrie in Sammlungen von Oberflächen zu überführen.
    Meshes, die Sie nur nachzeichnen wollen, gehören in die Sammlung `Zonal - Loose Geometry` (wird nie exportiert).
