---
hide:
  - navigation
  - toc
---

<div class="zonal-hero" markdown>
<div class="zonal-hero__text" markdown>

<span class="zonal-badge">Beta &middot; im Test</span>

# Gebäude in Blender modellieren. In OpenStudio simulieren.

Mit Zonal erstellen Sie ein Gebäudeenergiemodell in Blender und exportieren es nach OpenStudio. Zeichnen oder
importieren Sie die Geometrie, weisen Sie Räume, Zonen, Konstruktionen und Zeitpläne zu, prüfen Sie das Modell visuell
und exportieren Sie es mit einem Klick für die Simulation mit OpenStudio / EnergyPlus. Bestehende OpenStudio-Modelle
lassen sich zur Bearbeitung zurück nach Blender importieren.

[Erste Schritte](get-started.md){ .md-button .md-button--primary }
[Referenzhandbuch](manual/index.md){ .md-button }

</div>
<div class="zonal-hero__img" markdown>
![Ein vierstöckiges Modell: die Geschosse heben sich ab, wechseln die Farbe und setzen sich wieder](img/hero.webp)
</div>
</div>

## Das bekommen Sie

<div class="grid cards" markdown>

-   :lucide-pencil-ruler:{ .lg .middle } **Oberflächen zeichnen**

    ---

    Werkzeuge zum Zeichnen von Oberflächen und Rechtecken mit Einrasten, automatischer Flächentrennung und loser Geometrie für Fenster.

-   :lucide-layers:{ .lg .middle } **Räume sind Sammlungen**

    ---

    Eine Sammlung ist ein Raum. Zonen, Gebäudestockwerke, Raumtypen und Konstruktionssätze stammen aus einer Vorlage und einer Namensbibliothek.

-   :lucide-link:{ .lg .middle } **Oberflächenzuordnung**

    ---

    Angrenzende Oberflächen verschiedener Räume werden automatisch zugeordnet und verknüpft; teilweise Überlappungen werden geteilt.

-   :lucide-search:{ .lg .middle } **Suchen und inspizieren**

    ---

    Oberflächen nach Typ, Ausrichtung, Konstruktion oder Randbedingung auswählen und jedes OpenStudio-Feld bearbeiten.

-   :lucide-chart-no-axes-combined:{ .lg .middle } **Ergebnisse anzeigen**

    ---

    EnergyPlus-Ergebnisse aus der `.sql`-Datei als Heatmaps und Wertbeschriftungen im Viewport animieren.

-   :lucide-file-output:{ .lg .middle } **Überallhin exportieren**

    ---

    Export nach `.osm`, gbXML, SDD und IDF; dieselben Formate lassen sich zurück nach Blender importieren.

</div>

## So funktioniert es

<div class="grid cards zonal-steps" markdown>

-   **In Blender modellieren**

    ---

    Jede Sammlung ist ein **Raum**, jede Fläche eine **Oberfläche**. Geometrie zeichnen, extrudieren oder importieren, mit den Werkzeugen, die Sie schon kennen.

-   **Mit OpenStudio beschreiben**

    ---

    Raumtypen, Zonen, Gebäudestockwerke und Konstruktionen aus einer Vorlage wählen oder jedes OpenStudio-Feld im Inspektor setzen.

-   **Visuell prüfen**

    ---

    Das Modell nach Oberflächentyp, Randbedingung, Zone oder Konstruktion einfärben und nach Auffälligkeiten suchen.

-   **Exportieren und simulieren**

    ---

    Ein Klick schreibt die `.osm`, die OpenStudio und EnergyPlus ausführen. Die Ergebnisse kommen als Heatmaps in den Viewport zurück.

</div>

## In Aktion

Ein komplettes Modell in 40 Sekunden: ein Raum, ein Fenster, ein zweiter Raum, Zuordnung und Export.
Neu in Blender? Die Seite [Erste Schritte](get-started.md) führt durch jeden Klick.

<div class="zonal-window">
<video class="zonal-video" autoplay loop muted playsinline controls preload="metadata" src="img/walkthrough.mp4"></video>
</div>

## Beispiele

Jedes der folgenden Gebäude wurde in Blender mit Zonal erstellt: Standard-Grundrissskripte für die Form, dann
Oberflächen zuordnen, Fensterflächenanteil, Dachüberstände und Verschattung durch die Umgebung. Die Farben zeigen die Darstellungsmodi.

<div class="grid cards zonal-gallery" markdown>

-   ![Innenhofgebäude, eingefärbt nach Oberflächentyp](img/showcase/courtyard.webp)

    **Innenhof**, 3 Geschosse, eingefärbt nach *Oberflächentyp* (Dach, Wand, Fenster).

-   ![U-förmiges Gebäude mit Überständen und einem Nachbarblock](img/showcase/u-shape.webp)

    **U-Form mit Nachbar**, 4 Geschosse, Fensterüberstände, Verschattungsblock der Umgebung, eingefärbt nach *Randbedingung*.

-   ![H-förmiges Gebäude, eingefärbt nach Thermischer Zone](img/showcase/h-shape.webp)

    **H-Form**, 3 Geschosse, eingefärbt nach *Thermischer Zone*: Rand- und Kernzonen werden je Geschoss erzeugt.

-   ![Zwölfgeschossiges Hochhaus zwischen zwei Nachbarblöcken](img/showcase/tower.webp)

    **Hochhaus im Kontext**, 12 Geschosse, 45 % Fensterflächenanteil, Verschattung durch Nachbargebäude.

-   ![T-förmiges Gebäude mit Überständen](img/showcase/t-shape.webp)

    **T-Form**, 3 Geschosse mit Überständen nach Projektionsfaktor.

-   ![L-förmiges Gebäude, eingefärbt nach Randbedingung](img/view-render-boundary.png)

    **L-Form**, 4 Geschosse, das im gesamten [Referenzhandbuch](manual/index.md) verwendete Modell.

</div>

## Formate

| Format | Dateityp | Export | Import |
| --- | --- | :---: | :---: |
| OpenStudio Model | `.osm` | :lucide-check: | :lucide-check: |
| gbXML | `.xml` | :lucide-check: | :lucide-check: |
| EnergyPlus Input Data File (IDF) | `.idf` | :lucide-check: | :lucide-check: |
| Standard Data Dictionary (SDD) | `.xml` | :lucide-check: | Nur SDD-Ergebnisdateien |
| glTF (binär oder getrennte Dateien) | `.glb`, `.gltf` | :lucide-check: | :lucide-check: |
| EnergyPlus-Ergebnisse (SQLite), als Heatmaps und Wertbeschriftungen im Viewport angezeigt | `.sql` | | :lucide-check: |

Importierte Modelle werden als Blender-Räume (Sammlungen) und Oberflächen (Mesh-Objekte) neu aufgebaut.
Vorlagen im `.osm`- oder `.idf`-Format liefern Raumtypen, Konstruktionssätze und Zeitpläne als Standardwerte für ein neues Modell.

## Wie es weitergeht

<div class="grid cards" markdown>

-   :lucide-rocket:{ .lg .middle } **[Erste Schritte](get-started.md)**

    ---

    Zehn bebilderte Schritte, mit Übersetzungstabellen von SketchUp nach Blender für Blender-Einsteiger.

-   :lucide-book-open:{ .lg .middle } **[Referenzhandbuch](manual/index.md)**

    ---

    Eine Seite für jedes Panel, Werkzeug und jede Option.

-   :lucide-keyboard:{ .lg .middle } **[Spickzettel](cheat-sheet.md)**

    ---

    Tastenkürzel und die Gewohnheiten, die sich von SketchUp unterscheiden, auf einer Seite.

-   :lucide-scroll-text:{ .lg .middle } **[Benutzerskripte](manual/scripts/index.md)**

    ---

    39 fertige Skripte: Gebäudeformen, Fensteranteile, Überstände, Berichte und der Vorlagenassistent.

</div>
