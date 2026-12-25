# Bereinigen

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Modus
    :   Object Mode und Edit Mode

    Panel
    :   Seitenleiste ‣ Zonal ‣ Modellierung ‣ Bereinigen, im Edit Mode Seitenleiste ‣ Zonal ‣ Mesh-Werkzeuge ‣ Bereinigen

Vier Befehle, die Geometrie reparieren und vereinfachen, zum Beispiel bevor Sie
[Oberflächen zuordnen](surface.md#surface-matching).

- Im **Object Mode** wirken sie auf ganze Räume: Wählen Sie eine beliebige Oberfläche eines Raums, und Boden, Wände
  und Dach werden gemeinsam bereinigt. Ausgewählte Meshes mit mehreren Flächen, die noch keine Oberflächen sind, etwa
  ein Grundriss, werden direkt bereinigt.
- Im **Edit Mode** wirken sie auf die ausgewählten Flächen, ohne Auswahl auf alle Flächen.

Der *Raumumriss* ist der Umriss des Bodens. In einem flachen Grundriss ist jede Fläche ein Raum.

## Löcher entfernen

Entfernt Löcher in einem Raum, die kleiner als eine bestimmte Fläche sind, samt den Wänden darin. Damit entfernen Sie
Stützen- und Schachtaussparungen.

Flächenschwellwert
:   Die Höchstfläche eines Lochs, unterhalb derer es entfernt wird.

## Koplanare Flächen verbinden

Verbindet koplanare Wände, Böden und Dächer und entfernt kollineare Vertices aus dem Raumumriss. Oberflächen mit
unterschiedlichem Oberflächentyp, unterschiedlicher Randbedingung oder Konstruktion werden nicht verbunden.

Winkeltoleranz
:   Flächen, die sich in einem kleineren Winkel treffen, gelten als koplanar.

## Selbstüberschneidungen entfernen

Teilt einen Raumumriss dort, wo er sich selbst kreuzt, und behält nur den flächengrößten Teil. Die Wände folgen.

## Kurze Segmente entfernen

Entfernt Segmente des Raumumrisses, die kürzer als eine bestimmte Länge sind, etwa die Aussparung um eine Stütze.

- Eine U-förmige Aussparung oder Ausbuchtung, die nicht tiefer als die Segmentlänge ist, wird auf die Wände daneben
  projiziert, unabhängig von ihrer Breite. Ein Schlitz, der schmaler als die Segmentlänge ist, wird geschlossen.
- Eine Stufe zwischen zwei parallelen Wänden verschwindet, indem die innere Wand auf die Linie der äußeren rückt.
- Sonst werden die Nachbarwände verlängert, bis sie sich in einer Ecke treffen.

Ein Umriss mit weniger als drei längeren Segmenten bleibt unverändert.

Segmentlänge
:   Die Höchstlänge eines Segments, unterhalb derer es entfernt wird.

Koplanare Wände behalten
:   Koplanare Wände im Ergebnis getrennt lassen. Sonst werden sie wie mit *Koplanare Flächen verbinden* verbunden.

## Was mit den Oberflächen geschieht

Eine Oberfläche, die erhalten bleibt, behält Namen und Einstellungen. Geänderte oder entfernte Oberflächen sind nicht
mehr zugeordnet: Führen Sie [**Zuordnen**](surface.md#surface-matching) erneut aus. Fenster und Türen wandern zu der
Oberfläche, die sie jetzt enthält. Passen sie auf keine Oberfläche mehr, werden sie in die Sammlung für
[lose Geometrie](subsurface.md) verschoben.

Jeder Befehl hat außerdem eine *Toleranz* in *Adjust Last Operation*: Vertices, die näher beieinander liegen, gelten
als derselbe Punkt.
