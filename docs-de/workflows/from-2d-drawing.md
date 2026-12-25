# Aus einer 2D-Zeichnung

Verwenden Sie dies für Grundrisse in CAD-Formaten. Die Zeichnung liefert Linien; Zonal braucht Flächen, die Arbeit besteht
also darin, die Linien zu Räumen zu schließen und diese zu extrudieren. Die Videos verwenden einen Plan, dessen Wände als
Doppellinien gezeichnet sind.

## 1. Eine DXF besorgen

Blender importiert **DXF**, nicht DWG. Wandeln Sie eine `.dwg` zuerst um (zum Beispiel mit dem kostenlosen ODA File
Converter oder *Speichern unter DXF* in Ihrem CAD-Programm). Reduzieren Sie die Zeichnung vor dem Speichern auf das
Nötige: nur Wände (oder Raumumrisse), ein Geschoss pro Datei oder pro Layer, keine Schraffuren, Texte oder Bemaßungen.
Verwenden Sie einheitlich Meter oder Millimeter.

## 2. Importieren

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/drawing-1.mp4"></video>

1. Blender hat keinen eingebauten DXF-Importer: Installieren Sie einen unter *Edit > Preferences > Get Extensions* (nach
   *DXF* suchen).
2. *File > Import > AutoCAD DXF*. Prüfen Sie die **Skalierung**, sodass eine Blender-Einheit einem Meter entspricht (eine
   bekannte Wand mit dem *Measure*-Werkzeug messen).
3. Die Linien kommen als **Kurve** an. Sie auswählen (++a++), ++f3++ drücken, `mesh` tippen und ++enter++ drücken
   (*Object > Convert > Mesh*).

## 3. Eine Linie pro Wand

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/drawing-2.mp4"></video>

1. ++tab++ für den Edit Mode drücken und alles auswählen. Enthält die Zeichnung verirrte Z-Werte, zuerst
   [**Abflachen**](../manual/mesh-tools/2d-tools.md#flatten) (Ebene *XY*) ausführen.
2. Unter [**Mesh-Werkzeuge > 2D-Werkzeuge**](../manual/mesh-tools/2d-tools.md) auf
   [**Mittelkante**](../manual/mesh-tools/2d-tools.md#center-edge) klicken.
3. ++f9++ drücken, **Max. Abstand** etwas über die dickste Wand setzen (hier `0.35`) und **Originale löschen** anhaken.

Jede Doppelliniewand ist nun eine Mittellinie, benachbarte Räume teilen sich also ihre Grenze.

## 4. Ecken schließen und Räume füllen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/drawing-3.mp4"></video>

1. Alles auswählen und auf **Offene Kanten verlängern** klicken: Die Innenwände reichen nun bis zu den Außenwänden.
2. An jeder Außenecke die zwei Kanten auswählen (Klick, dann ++shift++ Klick) und auf **L-Trimmen** klicken.
3. Alles auswählen und auf [**Flächen aus Kanten erstellen**](../manual/mesh-tools/2d-tools.md#make-faces-from-edges)
   klicken. ++3++ (Flächenauswahl) drücken und prüfen, dass kein Raum fehlt; eine Lücke im Umriss ist der übliche Grund.

Linien, die sich kreuzen, brauchen zuerst **Alle Kanten schneiden**.

## 5. Räume zu Raumkörpern extrudieren

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/drawing-4.mp4"></video>

1. Zurück im Object Mode den Plan auswählen und auf
   [**Räume aus Plan erstellen**](../manual/modeling/spaces-groups.md#create-spaces-from-diagram) klicken.
2. **Geschosshöhe** und **Anzahl Geschosse** festlegen, dann **OK**.

Löschen Sie vorher Flächen, die keine Räume sind (Treppen, Innenhöfe), oder geben Sie sie als *Verschattung* an. Sind die
Geschosse verschieden, wiederholen Sie die Schritte 2 bis 5 für jede Zeichnung und verschieben jedes Ergebnis auf seine
Höhe (++g++ ++z++).

## 6. Schneiden und zuordnen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/drawing-5.mp4"></video>

Unter *Modellierung > Oberfläche* den **Bereich** auf *Gesamtes Modell* stellen, dann auf
[**Schneiden**](../manual/modeling/surface.md#surface-matching) und **Zuordnen** klicken. Wände zwischen benachbarten
Räumen und Böden zwischen Geschossen erhalten die Randbedingung `Surface`.

## 7. Fenster

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/drawing-6.mp4"></video>

In der CAD-Datei gezeichnete Fenster lassen sich auf dieselbe Weise in Flächen umwandeln wie die Wände. Stellen Sie sie in
die Ebene ihrer Wand, wählen Sie sie aus, klicken Sie auf **In lose Geometrie verschieben** und dann auf
[**Alle projizieren**](../manual/modeling/subsurface.md#operators).

## 8. Attribute und Export

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/drawing-7.mp4"></video>

1. Oberflächen der Räume auswählen und auf
   [**Attribute für ausgewählte Räume setzen**](../manual/modeling/spaces-groups.md#set-attributes-for-selected-spaces)
   klicken: Raumtyp, Thermische Zone, Stockwerk.
2. Auf **[.osm exportieren](../manual/file.md)** klicken.

!!! warning "Warnung"
    Importierte Kurven (Bögen, Polylinien mit Ausbuchtungen) werden zu vielen kurzen Kanten. Vereinfachen Sie sie im
    CAD-Programm oder führen Sie **Mesh > Clean Up > Merge by Distance** aus (++m++ im Edit Mode), bevor Sie Flächen füllen.
