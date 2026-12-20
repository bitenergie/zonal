# Aus einer 2D-Zeichnung

Verwenden Sie dies für Grundrisse in CAD-Formaten. Die Zeichnung liefert Linien; Zonal braucht Flächen, die Arbeit besteht also darin, die
Linien zu Räumen zu schließen und diese zu extrudieren.

1. **Eine DXF besorgen.** Blender importiert **DXF**, nicht DWG. Wandeln Sie eine `.dwg` zuerst um (zum Beispiel mit dem kostenlosen ODA File Converter
   oder *Speichern unter DXF* in Ihrem CAD-Programm). Reduzieren Sie die Zeichnung vor dem Speichern auf das Nötige: nur Wände (oder Raumumrisse),
   ein Geschoss pro Datei oder pro Layer, keine Schraffuren, Texte oder Bemaßungen. Verwenden Sie einheitlich Meter oder Millimeter.
2. **Importieren.** Blender 5 hat keinen eingebauten DXF-Importer: Installieren Sie einen unter *Edit > Preferences > Get Extensions* (nach
   *DXF* suchen), dann *File > Import > AutoCAD DXF* verwenden. Prüfen Sie die **Skalierungs**option, sodass eine Blender-Einheit einem Meter entspricht
   (eine bekannte Wand mit dem *Measure*-Werkzeug messen). Jedes Geschoss auf seine eigene Höhe setzen, mit ++g++ ++z++.
3. **Die Linien bereinigen.** Das importierte Objekt auswählen und den Edit Mode öffnen (++tab++). Unter [**Mesh-Werkzeuge > 2D-Werkzeuge**](../manual/mesh-tools/2d-tools.md):
    - [**Auf XY abflachen**](../manual/mesh-tools/2d-tools.md#flatten-to-xy) setzt alle Vertices auf eine Höhe (CAD-Zeichnungen enthalten oft verirrte Z-Werte).
    - **Alle Kanten schneiden** teilt Linien an Kreuzungen; **Kanten trimmen** und **Offene Kanten verlängern** korrigieren Ecken, die
      nicht zusammentreffen. [**Mittelkante**](../manual/mesh-tools/2d-tools.md#center-edge) führt die zwei Linien einer Doppelliniewand zu einer Mittellinie zusammen. Das funktioniert für
      die Außenwände und auch für die Grenzen zwischen Räumen im Gebäude: Innenwände, die als zwei
      Linien gezeichnet sind, werden zu einer gemeinsamen Grenze, und benachbarte Räume überlappen sich nicht mehr.
    - [**Flächen aus Kanten erstellen**](../manual/mesh-tools/2d-tools.md#make-faces-from-edges) füllt jede geschlossene Zelle mit einer Fläche. Prüfen Sie, dass kein Raum fehlt; eine Lücke im Umriss
      ist der übliche Grund.
4. **Räume zu Raumkörpern extrudieren.** Die Raumflächen auswählen und [**Räume aus Plan erstellen**](../manual/modeling/spaces-groups.md#create-spaces-from-diagram) ausführen (Geschosshöhe, Anzahl
   Geschosse). Jeder Raum wird zu einem Raum mit Wänden, Boden und Dach. Löschen Sie vorher Flächen, die keine Räume sind (Treppen,
   Innenhöfe), oder geben Sie sie als *Verschattung* an.
5. **Mehrere Geschosse.** Pro Geschoss wiederholen oder ein Geschoss kopieren (++shift+d++) und nach oben verschieben. **Räume aus
   Plan erstellen** mit *Anzahl Geschosse* nur für identische Geschosse verwenden.
6. **Schneiden und zuordnen.** [**Schneiden**](../manual/modeling/surface.md#surface-matching) und **Zuordnen** über das *Gesamte Modell* ausführen, damit Wände zwischen benachbarten
   Räumen (und Böden zwischen Geschossen) die Randbedingung `Surface` erhalten.
7. **Fenster.** Als Linien oder Blöcke in der CAD-Datei gezeichnete Fenster lassen sich auf dieselbe Weise in Flächen umwandeln, in die
   *Zonal - Loose Geometry* verschieben und dann mit [**Alle projizieren**](../manual/modeling/subsurface.md#operators) auf die Wände projizieren.
8. **Eigenschaften und Export.** Thermische Zonen, Raumtypen und Stockwerke setzen ([**Attribute für ausgewählte Räume setzen**](../manual/modeling/spaces-groups.md#set-attributes-for-selected-spaces)), dann
   **[.osm exportieren](../manual/file.md)**.

!!! warning "Warnung"
    Importierte Kurven (Bögen, Polylinien mit Ausbuchtungen) werden zu vielen kurzen Kanten. Vereinfachen Sie sie im CAD-Programm oder
    führen Sie **Mesh > Clean Up > Merge by Distance** aus (++m++ im Edit Mode), bevor Sie Flächen füllen.
