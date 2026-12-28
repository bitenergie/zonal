# Von null oder aus einem Bild

Verwenden Sie dies, wenn Sie kein digitales Modell haben: von Hand modellieren oder ein Bild nachzeichnen. Die Videos
zeichnen einen kleinen Plan mit drei Räumen nach, 10 x 7 m.

## 1. Sauber starten

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-1.mp4"></video>

1. Beginnen Sie mit *File > New > General*.
2. Mit dem Mauszeiger über dem Viewport ++a++ (alles auswählen), ++x++ und ++enter++ drücken, um Würfel, Licht und Kamera zu löschen.
3. ++n++ drücken, den Tab **Zonal-Daten** öffnen und in [**Vorlage & Bibliothek**](../manual/library/index.md) auf **Standard** klicken.

## 2. Ein Bild einfügen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-2.mp4"></video>

1. In die Draufsicht wechseln (++numpad-7++).
2. ++shift+a++ drücken und *Image > Reference* wählen (oder `reference` tippen und ++enter++ drücken), dann die PNG- oder
   JPG-Datei auswählen. Sie können die Datei auch in den Viewport ziehen.
3. Auf die wahre Größe skalieren: ++s++ drücken, den Faktor tippen, ++enter++. Das Bild im Video ist 12 m breit und kommt
   mit 5 m Breite herein, der Faktor ist also 2.4.
4. Optional: im Outliner nicht auswählbar machen, damit es beim Zeichnen nicht mit ausgewählt wird.

Dieser Schritt ist optional. Ohne Bild zeichnen Sie den Plan nach Maßen.

## 3. Den Grundriss zeichnen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-3.mp4"></video>

1. ++shift+a++ drücken und eine **Plane** hinzufügen.
2. Auf den Umriss skalieren: ++s++ ++x++ `5` ++enter++, dann ++s++ ++y++ `3.5` ++enter++ (eine Ebene von 2 x 2 m wird 10 x 7 m).
3. ++tab++ für den Edit Mode drücken und ++alt+z++ (X-Ray), um das Bild durch die Fläche zu sehen.
4. Die Räume mit dem **Knife** schneiden: ++k++, an beiden Enden einer Wand klicken, ++enter++. Jeder Schnitt teilt die
   Fläche, benachbarte Räume teilen sich also ihre Kanten.

Andere Wege, den Plan zu zeichnen:

- [**Formgeneratoren**](../manual/scripts/building-shapes.md) (*Skripte > Create Standard Building Shapes*), wenn die Form
  ein Rechteck, L, T, U, H oder ein Innenhof ist; sie erzeugen gestapelte Stockwerke mit Rand- und Kernzonen.
- [**Mesh-Werkzeuge**](../manual/mesh-tools/index.md) (Edit Mode): die Wände als Kanten nachzeichnen, dann
  [**Alle Kanten schneiden**](../manual/mesh-tools/2d-tools.md#intersect-all-edges) und **Flächen aus Kanten erstellen**.
  **Kanten trimmen** und **Offene Kanten verlängern** schließen Lücken.
- **Extrudieren zum Cursor**: einen Vertex auswählen und ++ctrl+rmb++ an jeder Ecke des Plans. Um eine Wand zu begradigen,
  die *Transform Orientation* auf **Local** stellen und die ausgewählten Vertices auf einer Achse auf null skalieren
  (++s++ ++x++ ++0++ ++enter++). Die Schleife mit ++f++ schließen.
- **Bild nachzeichnen**: *Object > Trace > Image to Grease Pencil*, dann *Object > Convert > Mesh* und mit den
  **Mesh-Werkzeugen** aufräumen. Das funktioniert bei sauberen Schwarz-auf-Weiß-Plänen; Fotos müssen von Hand
  nachgezeichnet werden.

## 4. Räume erstellen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-4.mp4"></video>

1. Im Object Mode den Plan auswählen.
2. Auf [**Räume aus Plan erstellen**](../manual/modeling/spaces-groups.md#create-spaces-from-diagram) klicken
   (*Modellierung > Räume & Gruppen*), **Geschosshöhe** und **Anzahl Geschosse** festlegen und **OK** drücken.

Jeder Raum wird pro Geschoss zu einer Sammlung, mit Boden, Dach und einer Wand pro Kante. Wenn Sie von Hand modellieren
möchten, verwenden Sie [**2D-Flächen extrudieren**](../manual/mesh-tools/3d-tools.md#extrude-2d-faces) und
[**Flächen trennen**](../manual/modeling/surface.md#separate-faces).

## 5. Fenster und Türen hinzufügen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-5.mp4"></video>

1. Die Schaltfläche **Add Cube** in der Werkzeugleiste gedrückt halten und
   [**Rechteck zeichnen**](../manual/modeling/draw-rectangle.md) wählen.
2. Eine Ecke auf der Wand anklicken, dann die gegenüberliegende. Ein Rechteck, das bis zum Boden reicht, wird eine Tür.
3. Bei einer Tür zuerst die obere Ecke anklicken: Der erste Klick entscheidet, auf welcher Oberfläche das Rechteck liegt.

Sie können auch lose Rechtecke zeichnen und [**Auswahl projizieren**](../manual/modeling/subsurface.md#operators)
verwenden, oder [**Set Window to Wall Ratio**](../manual/scripts/alter-model.md#set-window-to-wall-ratio) für ganze Fassaden.

## 6. Verschattung hinzufügen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-6.mp4"></video>

1. Nachbarn oder Bäume als Meshes modellieren. Im Video: ++shift+a++ **Cube**, dann mit ++s++ skalieren und mit ++g++ verschieben.
2. Bei ausgewähltem Objekt unter [*Modellierung > Verschattung*](../manual/modeling/shading.md) auf **Grundstück** oder
   **Gebäude** klicken.

## 7. Zuordnen und exportieren

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-7.mp4"></video>

1. Unter *Modellierung > Oberfläche* den **Bereich** auf *Gesamtes Modell* stellen und auf
   [**Zuordnen**](../manual/modeling/surface.md#surface-matching) klicken.
2. Mit dem [Darstellungsmodus](../manual/rendering.md) **Randbedingung** (*Viewport-Shading > Zonal*) prüfen.
3. Thermische Zonen, Raumtypen und Konstruktionen im [Inspektor](../manual/inspector/index.md) zuweisen.
4. Auf **.osm exportieren** klicken (*Properties-Editor > Scene > Zonal*).

!!! note "Hinweis"
    Ein Bild ist nur eine Nachzeichenhilfe: es wird nie exportiert. Bei einem Foto oder einer Karte des Grundstücks
    modellieren Sie das Gebäude zuerst in einem lokalen Koordinatensystem und setzen die **Nordachse** im Inspektor (Gebäude).
