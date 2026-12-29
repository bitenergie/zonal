# Aus einem 3D-Modell

Verwenden Sie dies, wenn Ihnen jemand bereits Geometrie gegeben hat. Was Sie tun, hängt davon ab, wie viel von der
Modellstruktur die Datei enthält.

| Format | Was Sie bekommen | So holen Sie es herein |
| --- | --- | --- |
| **gbXML** | Räume, Oberflächen, Öffnungen, Zonen, Konstruktionen | Zonal [importiert es direkt](../manual/file.md#operators): *File > Import > gbXML importieren (.xml)* (oder der Pfeil neben **.osm importieren**) |
| **glTF** | Meshes; Zonal-Eigenschaften, wenn die Datei von OpenStudio oder Zonal stammt | *File > Import > OpenStudio glTF importieren (.glb/.gltf)* liest die Eigenschaften. Blenders eigener glTF-Importer liefert einfache Meshes |
| **OBJ, STL** | Einfache Dreiecks-Meshes, keine Struktur | Blenders *File > Import > Wavefront (.obj)* oder *STL (.stl)* |
| **GeoJSON** | 2D-Grundrisse (und oft ein Höhenattribut) | Braucht eine GIS-Importer-Erweiterung für Blender, oder wandeln Sie die Grundrisse zuerst in einem GIS-Programm in DXF / OBJ um |

## Dateien mit Struktur (gbXML, OpenStudio glTF)

### 1. Mit Zonal importieren

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/model-1.mp4"></video>

*File > Import > gbXML importieren (.xml)*. Jeder Raum wird zu einer Sammlung, jede Oberfläche und Öffnung zu einem
Mesh-Objekt.

### 2. Das Modell prüfen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/model-2.mp4"></video>

1. Die [Darstellungsmodi](../manual/rendering.md) (*Viewport-Shading > Zonal*) durchklicken: **Oberflächentyp**, **Randbedingung**, **Thermische Zone**.
2. [**Fehler und Warnungen anzeigen**](../manual/file.md#tools) öffnen (*Szene > Zonal > Werkzeuge*), um zu lesen, was der
   Übersetzer geändert hat.
3. Fehlerhaftes bearbeiten und **.osm exportieren** (oder zurück nach gbXML).

## Einfache Meshes (OBJ, STL, einfaches glTF, GeoJSON-Grundrisse)

### 3. Importieren und Einheiten prüfen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/model-3.mp4"></video>

1. *File > Import > Wavefront (.obj)* oder *STL (.stl)*. Diese Dateien enthalten keine Einheit: Skalieren Sie das Objekt
   (oder die *Scale* des Importers), sodass eine Blender-Einheit einem Meter entspricht.
2. Die Transformationen anwenden: das Objekt auswählen, ++ctrl+a++, **All Transforms**.

### 4. Räume erstellen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/model-4.mp4"></video>

Was zu tun ist, hängt davon ab, was das Mesh ist:

- **Geschlossene Volumen oder eine Gebäudehülle mit Innenwänden** (typisch für einen CAD- oder BIM-Export): auswählen und
  [**Räume aus Mesh erstellen**](../manual/modeling/spaces-groups.md#create-spaces-from-mesh) ausführen, wie im Video. Es
  findet die umschlossenen Volumen, teilt teilweise überlappende Wände und ordnet die gemeinsamen zu. Wenn sich Räume
  überlappen oder eine Trennwand in einer Wand endet, **Zuerst Flächen schneiden** anhaken.
- **Eine einzelne Außenhülle (ein Massenmodell)**: Das ist ein Raum. Das Objekt in eine nach dem Raum benannte Sammlung
  legen, dann [**Flächen trennen**](../manual/modeling/surface.md#separate-faces).
- **Grundrisse mit Höhe (GeoJSON, Lagepläne)**: die Grundrissflächen behalten, mit
  [**Abflachen**](../manual/mesh-tools/2d-tools.md#flatten) (Ebene *XY*) auf ein Z bringen und **Räume aus Plan erstellen**
  mit der Höhe aus der Datei verwenden.

### 5. Verschattungsobjekte

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-6.mp4"></video>

Gelände, Bäume und Nachbarn auswählen und [**Als Verschattungsfläche setzen**](../manual/modeling/shading.md#shading-surfaces)
verwenden (**Grundstück** oder **Gebäude**).

### 6. Fenster

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-5.mp4"></video>

Meshes kennzeichnen Fenster selten. Zeichnen Sie sie mit dem [Werkzeug „Rechteck zeichnen“](../manual/modeling/draw-rectangle.md),
projizieren Sie lose Rechtecke (**Alle projizieren**) oder verwenden Sie
[**Set Window to Wall Ratio**](../manual/scripts/alter-model.md#set-window-to-wall-ratio), wenn Sie nur einen Anteil brauchen.

### 7. Zuordnen, Attribute setzen, exportieren

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-7.mp4"></video>

[**Zuordnen**](../manual/modeling/surface.md#surface-matching) ausführen, Zone, Raumtyp und Konstruktionssatz im
[Inspektor](../manual/inspector/index.md) setzen und **.osm exportieren**.

## Arbeitsabläufe zum Bereinigen { #cleanup-workflows }

Importierte Geometrie hat oft Fehler. Wählen Sie den, den Sie sehen:

| Was falsch ist | Arbeitsablauf |
| --- | --- |
| Wände aus vielen Dreiecken | [Triangulierte Meshes](from-3d-model/triangulated-meshes.md) |
| Lücken zwischen Räumen, Wände, die nicht fluchten | [Lücken zwischen Räumen](from-3d-model/gaps-between-rooms.md) |
| Dächer oder Decken, die vor den Wänden enden | [Offene Dächer](from-3d-model/open-roofs.md) |
| Stützen, kleine Nischen, sich kreuzende Wände | [Stützen und kleine Details](from-3d-model/columns-and-details.md) |

Alle Befehle sind unter [Modellierung ‣ Bereinigen](../manual/modeling/cleanup.md) beschrieben.
