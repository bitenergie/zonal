# Teiloberfläche

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Modus
    :   Object Mode

    Panel
    :   Seitenleiste ‣ Zonal ‣ Modellierung ‣ Teiloberfläche

<figure markdown="span">
  ![Der Abschnitt Teiloberfläche](../../img/panel-modeling-subsurface.png){ width="468" }
  <figcaption>Der Abschnitt Teiloberfläche.</figcaption>
</figure>

## Operatoren

In lose Geometrie verschieben
:   Die ausgewählten Objekte in die Sammlung `Zonal - Loose Geometry` verschieben.

Auswahl projizieren, Alle projizieren
:   Lose Flächen auf die koplanaren Oberflächen des Modells projizieren und in jedem berührten Raum Teiloberflächen
    (Fenster, Türen, ...) erstellen.

<figure markdown="span">
  ![Drei Rechtecke in der losen Geometrie, die auf der Wand liegen.](../../img/modeling/project-1.webp)
  <figcaption>Drei Rechtecke in der losen Geometrie, die auf der Wand liegen.</figcaption>
</figure>

<figure markdown="span">
  ![Nach Alle projizieren mit Erstellen auf Auto: zwei Fenster und eine Tür, wo das Rechteck den Boden berührt.](../../img/modeling/project-2.webp)
  <figcaption>Nach Alle projizieren mit Erstellen auf Auto: zwei Fenster und eine Tür, wo das Rechteck den Boden berührt.</figcaption>
</figure>

## Letzte Operation anpassen

Erstellen
:   Teiloberflächentyp, standardmäßig *Fixed Window*. *Auto* wählt *Door*, wenn die Fläche die Unterkante einer Wand berührt,
    *Skylight* auf einem Dach, sonst *Fixed Window*.

Ebenentoleranz
:   Maximaler Abstand zwischen der losen Fläche und der Oberfläche.

Frühere Projektionen ersetzen
:   Die zuvor aus derselben losen Fläche erzeugten Teiloberflächen entfernen.

## Versatz im Viewport und Z-Fighting { #viewport-offset-and-z-fighting }

Eine Teiloberfläche liegt in derselben Ebene wie ihre übergeordnete Oberfläche. Der Viewport kann nicht entscheiden, welche von zwei
koplanaren Flächen vorne liegt, deshalb flimmern sie beim Drehen der Ansicht oder zeigen ausgefranste Flecken. Das nennt man
**Z-Fighting**.

Dagegen fügt Zonal jeder Teiloberfläche einen **Displace**-Modifikator namens `Zonal Displace` hinzu (*Properties editor ‣
Modifiers*). Er verschiebt die angezeigte Fläche standardmäßig um 0,08 m entlang ihrer Normale. Ein Objekt, das keine Teiloberfläche
mehr ist, verliert den Modifikator.

- **Das Modell wird nicht verändert.** Der Modifikator ist abgeschaltet, während Zonal exportiert, die Teiloberfläche wird also auf
  ihrer übergeordneten Oberfläche geschrieben. Auch beim Rendern ist er deaktiviert.
- **Der Versatz wirkt nur zu einer Seite.** Die Fläche rückt in Richtung ihrer Normale, bei einer Außenwand nach außen. Vom Raum aus
  gesehen verdeckt die Wand sie.
- **Der Viewport zeigt die versetzte Lage.** Das Einrasten verwendet die angezeigte Geometrie, ein an einer Fensterecke
  eingerasteter Punkt liegt also um den Versatz neben der Wand.
- **Den Versatz ändern** Sie für ein einzelnes Objekt mit der **Strength** des Modifikators. Für künftig erzeugte Teiloberflächen
  stellen Sie in den Einstellungen den [**Teiloberflächen-Versatz**](../preferences.md#draw-tools) ein; vorhandene behalten
  ihren Wert.
- **Wenden Sie den Modifikator nicht an** (*Apply*). Das verschiebt die Vertices dauerhaft von der Wand weg, der Export sieht die
  Teiloberfläche dann dort, und Zonal fügt zusätzlich einen neuen Modifikator hinzu.
