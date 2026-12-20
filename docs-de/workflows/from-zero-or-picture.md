# Von null oder aus einem Bild

Verwenden Sie dies, wenn Sie kein digitales Modell haben: von Hand modellieren oder ein Bild nachzeichnen.

1. **Sauber starten.** *File > New > General*, den Standardwürfel löschen, den Tab **Zonal** (++n++) öffnen und in
   [**Vorlage & Bibliothek**](../manual/library/index.md) eine Vorlage laden (**Standard** genügt für den Anfang).
2. **Optional: ein Bild einfügen.** *Add > Image > Reference* (oder eine PNG- / JPG-Datei in den Viewport ziehen), dann in die
   Draufsicht wechseln (++numpad-7++). Das Bild so skalieren, dass eine bekannte Strecke stimmt: mit ++g++ verschieben, mit ++s++ skalieren oder
   die Größe im Tab *Item* eintippen. Sperren Sie es (Outliner > Auswählbarkeit), damit es beim Zeichnen nicht mit ausgewählt wird.
3. **Den Grundriss zeichnen.** Wählen Sie eines davon:
    - [**Formgeneratoren**](../manual/scripts/building-shapes.md) (*Skripte > Create Standard Building Shapes*), wenn die Form ein Rechteck, L, T, U, H oder
      ein Innenhof ist; sie erzeugen gestapelte Stockwerke mit Rand- und Kernzonen.
    - [**Mesh-Werkzeuge**](../manual/mesh-tools/index.md) (Mesh-Bearbeitungsmodus): die Wände als Kanten nachzeichnen, dann [**Alle Kanten schneiden**](../manual/mesh-tools/2d-tools.md#intersect-all-edges) und
      **Flächen aus Kanten erstellen**. **Kanten trimmen** und **Offene Kanten verlängern** schließen Lücken.
    - **Umriss und Messer-Werkzeug**: den Außenumriss als eine Fläche zeichnen (Add > Mesh > Plane oder eine geschlossene Schleife und ++f++), dann
      mit dem **Knife**-Werkzeug (++k++ im Edit Mode) in Räume schneiden. Entlang der Wandlinien klicken; bei eingeschaltetem *Snap* folgen die
      Schnitte Vertices und Kantenmittelpunkten. Mit ++enter++ bestätigen. Jeder Schnitt teilt die Fläche, die Räume teilen sich
      also ihre Kanten.
    - **Bild nachzeichnen**: mit dem Bild in der Draufsicht im Edit Mode die Wandecken anklicken, während das Einrasten
      aus ist (das Bild ist keine Geometrie), oder Blender nachzeichnen lassen: das Bild auswählen und *Object > Trace > Image to
      Grease Pencil* verwenden, dann das Ergebnis umwandeln (*Object > Convert > Mesh*) und mit den **Mesh-Werkzeugen** aufräumen. Das Nachzeichnen
      funktioniert bei sauberen Schwarz-auf-Weiß-Plänen; Fotos müssen von Hand nachgezeichnet werden.
    - **Extrudieren zum Cursor und lokale Skalierung**: im Edit Mode einen Vertex oder eine Kante auswählen und ++ctrl+rmb++ an jeder Ecke des
      Plans: jeder Klick extrudiert einen neuen Vertex und eine neue Kante zum Cursor, in der Ebene der Ansicht (die Draufsicht verwenden).
      Um eine Wand zu begradigen, die *Transform Orientation* auf **Local** stellen und die ausgewählten Vertices auf einer
      Achse auf null skalieren (++s++ ++x++ ++0++ ++enter++, oder ++y++ für die andere Richtung). Sie liegen dann auf einer gemeinsamen Linie entlang der
      Achsen des Objekts, die Wand ist also exakt gerade oder am Raster ausgerichtet. Dann die Schleife mit ++f++ schließen.
4. **Räume erstellen.** Die Planflächen auswählen und [**Räume aus Plan erstellen**](../manual/modeling/spaces-groups.md#create-spaces-from-diagram) (*Modellierung > Räume & Gruppen*) ausführen: eine
   Sammlung pro Raum und Geschoss, mit Boden, Dach und einer Wand pro Kante. **Geschosshöhe** und **Anzahl Geschosse** festlegen.
   Oder mit [**2D-Flächen extrudieren**](../manual/mesh-tools/3d-tools.md#extrude-2d-faces) und [**Flächen trennen**](../manual/modeling/surface.md#separate-faces) extrudieren, wenn Sie von Hand modellieren möchten.
5. **Fenster und Türen hinzufügen.** Mit dem [Werkzeug „Rechteck zeichnen“](../manual/modeling/draw-rectangle.md) Rechtecke auf die Wände zeichnen (die Standardwerte ergeben Fenster) oder
   lose Rechtecke zeichnen und [**Auswahl projizieren**](../manual/modeling/subsurface.md#operators) verwenden. Für ganze Fassaden dient [**Set Window to Wall Ratio**](../manual/scripts/alter-model.md#set-window-to-wall-ratio) aus dem Skript-Panel.
6. **Verschattung hinzufügen.** Nachbarn oder Bäume als Meshes modellieren und als **Grundstücks- / Gebäude**verschattung setzen (*[Modellierung > Verschattung](../manual/modeling/shading.md)*).
7. **Zuordnen und exportieren.** [**Zuordnen**](../manual/modeling/surface.md#surface-matching) ausführen, sobald alle Räume existieren, Thermische Zonen, Raumtypen und Konstruktionen im
   [Inspektor](../manual/inspector/index.md) zuweisen, dann **.osm exportieren**.

!!! note "Hinweis"
    Ein Bild ist nur eine Nachzeichenhilfe: es wird nie exportiert. Bei einem Foto oder einer Karte des Grundstücks modellieren Sie das Gebäude zuerst in einem
    lokalen Koordinatensystem und setzen die **Nordachse** im Inspektor (Gebäude).
