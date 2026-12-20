# Aus einem 3D-Modell

Verwenden Sie dies, wenn Ihnen jemand bereits Geometrie gegeben hat. Was Sie tun, hängt davon ab, wie viel von der Modellstruktur die Datei
enthält.

| Format | Was Sie bekommen | So holen Sie es herein |
| --- | --- | --- |
| **gbXML** | Räume, Oberflächen, Öffnungen, Zonen, Konstruktionen | Zonal [importiert es direkt](../manual/file.md#operators): *File > Import > gbXML importieren (.xml)* (oder der Pfeil neben **.osm importieren**) |
| **glTF** | Meshes; Zonal-Eigenschaften, wenn die Datei von OpenStudio oder Zonal stammt | *File > Import > OpenStudio glTF importieren (.glb/.gltf)* liest die Eigenschaften. Blenders eigener glTF-Importer liefert einfache Meshes |
| **OBJ, STL** | Einfache Dreiecks-Meshes, keine Struktur | Blenders *File > Import > Wavefront (.obj)* oder *STL (.stl)* |
| **GeoJSON** | 2D-Grundrisse (und oft ein Höhenattribut) | Braucht eine GIS-Importer-Erweiterung für Blender, oder wandeln Sie die Grundrisse zuerst in einem GIS-Programm in DXF / OBJ um |

## Dateien mit Struktur (gbXML, OpenStudio glTF)

1. Mit dem Zonal-Operator importieren. Jeder Raum wird zu einer Sammlung, jede Oberfläche und Öffnung zu einem Mesh-Objekt.
2. [**Fehler und Warnungen anzeigen**](../manual/file.md#tools) öffnen (*Szene > Zonal > Werkzeuge*), um zu lesen, was der Übersetzer geändert hat.
3. Mit den [Darstellungsmodi](../manual/rendering.md) prüfen, Fehlerhaftes bearbeiten und **.osm exportieren** (oder zurück nach gbXML).

## Einfache Meshes (OBJ, STL, einfaches glTF, GeoJSON-Grundrisse)

1. **Importieren und Einheiten prüfen.** OBJ und STL enthalten keine Einheit: Skalieren Sie das Objekt (oder die *Scale* des Importers), sodass eine Blender-
   Einheit einem Meter entspricht. Skalierung und Rotation anwenden (*Object > Apply > All Transforms*, ++ctrl+a++).
2. **Wissen, was das Mesh ist.**
    - **Geschlossene Volumen oder eine Gebäudehülle mit Innenwänden** (typisch für einen CAD- oder BIM-Export): auswählen und
      [**Räume aus Mesh erstellen**](../manual/modeling/spaces-groups.md#create-spaces-from-mesh) ausführen. Es findet die umschlossenen Volumen, eine Sammlung pro Zelle, mit einer Oberfläche pro Fläche,
      teilt teilweise überlappende Wände und ordnet die gemeinsamen zu. Wenn sich Räume überlappen oder eine Trennwand in einer Wand endet,
      **Zuerst Flächen schneiden** anhaken.
    - **Eine einzelne Außenhülle (ein Massenmodell)**: Das ist ein Raum. Das Objekt in eine nach dem Raum benannte Sammlung legen,
      dann [**Flächen trennen**](../manual/modeling/surface.md#separate-faces), damit jede Fläche zu einer Oberfläche mit einem Typ aus ihrer Richtung wird.
    - **Grundrisse mit Höhe (GeoJSON, Lagepläne)**: die Grundrissflächen behalten, mit [**Auf XY
      abflachen**](../manual/mesh-tools/2d-tools.md#flatten-to-xy) auf ein Z bringen und **Räume aus Plan erstellen** mit der Höhe (und den Geschossen) aus den Attributen der Datei verwenden. Die
      Grundrisse *benachbarter* Gebäude setzen Sie besser als **Grundstücks**verschattung.
    - **Gelände, Bäume, Nachbarn**: die Objekte auswählen und [**Als Verschattungsfläche setzen**](../manual/modeling/shading.md#shading-surfaces) verwenden (Grundstück oder Gebäude).
3. **Das Mesh bereinigen.** Triangulierte Exporte teilen eine Wand in viele Dreiecke. Zonal fasst koplanare Dreiecke beim Export wieder zu
   einer Fläche zusammen, aber viele winzige Flächen sind langsam zu prüfen: Im Edit Mode verringern **Mesh > Clean Up > Merge by Distance**
   und **Dissolve Limited** (++ctrl+x++ > *Limited Dissolve*) ihre Zahl.
4. **Fenster.** Meshes kennzeichnen Fenster selten. Zeichnen Sie sie mit dem [Werkzeug „Rechteck zeichnen“](../manual/modeling/draw-rectangle.md) oder projizieren Sie lose Rechtecke
   (**Alle projizieren**). [**Set Window to Wall Ratio**](../manual/scripts/alter-model.md#set-window-to-wall-ratio) fügt ein Band hinzu, wenn Sie nur einen Anteil brauchen.
5. **Zuordnen, Attribute setzen, exportieren.** [**Zuordnen**](../manual/modeling/surface.md#surface-matching) ausführen, Zone, Raumtyp und Konstruktionssatz im [Inspektor](../manual/inspector/index.md) setzen und
   **.osm exportieren**.
