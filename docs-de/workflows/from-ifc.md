# Aus IFC (Bonsai)

Verwenden Sie dies für BIM-Modelle. Die IFC-Skripte lesen die IFC-Daten und bauen Räume, Oberflächen, Fenster, Stockwerke und Konstruktionen auf.
Sie benötigen das Add-on **Bonsai** (es bringt `ifcopenshell` mit); Zonal liest das Projekt nur, es verändert es nie.

1. **Das Modell öffnen.** Die IFC in Bonsai laden (*File > Open IFC Project*), oder auf Bonsai verzichten und den Pfad einer
   `.ifc` / `.ifczip` in das Feld **IFC-Datei** des [Skript-Panels](../manual/scripts/index.md) (Kategorie **IFC**) eintippen. Lassen Sie das Feld leer, um das
   in Bonsai geöffnete Projekt zu verwenden.
2. **Prüfen, was die Datei bietet.** [**Check Report**](../manual/scripts/ifc.md#scripts) ausführen (Markdown oder CSV). Er zeigt Schema, Einheiten, Georeferenzierung,
   Qualität der Raumbegrenzungen und fehlende Materialien. Das entscheidet über Schritt 4.
3. **Konstruktionen.** Zuerst **Constructions** ausführen. Es wandelt die Materialschichtaufbauten in OpenStudio-Konstruktionen um
   und speichert sie als zusätzliche Vorlage, die der Export liest. Ohne sie haben die Oberflächen Konstruktionen ohne Schichten.
4. **Die Geometrie aufbauen.** Eines davon ausführen (jedes fügt eine neue Sammlung hinzu, führen Sie also nur eines aus):

    | Ihre Datei enthält | Ausführen |
    | --- | --- |
    | Raumbegrenzungen (2. Ebene ist am besten) | **Space Boundaries**: Oberflächen, Fenster, Türen, Angrenzungen, Erdkontakt |
    | `IfcSpace`-Objekte, keine Begrenzungen | **Spaces**, dann **Windows and Doors** |
    | Nur Wände, Decken, Dächer, Fenster | **Spaces from Building Elements**: findet Räume als umschlossene Luft |

   Tipp: Um zu steuern, wo die Oberfläche in der Wand liegt, ändern Sie die *Außen- / Innenposition* (Innenseite, Mitte, Kern-
   mitte, Außenseite). Eine Voreinstellung folgt SIA 380.
5. **Das Gebäude vervollständigen.** Nach **Spaces** **Storeys, Zones and Site** (Stockwerke, Thermische Zonen, Nordachse, Standort)
   und **Windows and Doors** ausführen. Optional **Shading** für Verschattungseinrichtungen und Nachbarn ausführen.
6. **Wenn Räume fehlen.** Die Meldungen lesen ([**Fehler und Warnungen anzeigen**](../manual/file.md#tools)). Bei *Spaces from Building Elements* eine
   kleinere Voxelgröße oder eine größere Lückentoleranz probieren; Undichtigkeiten werden als Linien gezeigt. Alternativ **Wall Centre Lines** ausführen und
   die Räume mit [**Räume aus Plan erstellen**](../manual/modeling/spaces-groups.md#create-spaces-from-diagram) aufbauen (siehe [Aus einer 2D-Zeichnung](from-2d-drawing.md)).
7. **Von Hand korrigieren.** Das Ergebnis wie jedes andere Modell bearbeiten: lose Geometrie, [**Lose Geometrie projizieren**](../manual/modeling/subsurface.md#operators) für Fenster, [**Zuordnen**](../manual/modeling/surface.md#surface-matching)
   nach dem Verschieben eines Raums. Mit den [Darstellungsmodi](../manual/rendering.md) Oberflächen mit falscher Randbedingung finden.
8. **Exportieren.** **.osm exportieren** wie gewohnt. Die Vorlage von *Constructions* wird automatisch hinzugefügt; fügen Sie eine Hauptvorlage für
   Zeitpläne und Lasten hinzu.

Details zu jedem IFC-Skript stehen unter [Skripte ‣ IFC](../manual/scripts/ifc.md).
