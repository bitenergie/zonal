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

    Raumtypen, Zonen, Gebäudestockwerke und Konstruktionen aus einer Vorlage wählen oder jedes OpenStudio-Feld im Inspektor setzen. [HLK-Anlagen](manual/hvac/index.md) als Nodes zeichnen.

-   **Visuell prüfen**

    ---

    Das Modell nach Oberflächentyp, Randbedingung, Zone oder Konstruktion einfärben und nach Auffälligkeiten suchen.

-   **Exportieren und simulieren**

    ---

    Ein Klick schreibt die `.osm`, die OpenStudio und EnergyPlus ausführen. Die Ergebnisse kommen als Heatmaps in den Viewport zurück.

</div>

## In Aktion

Was Zonal mit echten Gebäudemodellen macht. Jedes Bild ist Blenders 3D-Viewport.
Neu in Blender? Die Seite [Erste Schritte](get-started.md) führt durch jeden Klick.

<div class="grid cards zonal-gallery" markdown>

-   ![Ein Bürogebäude: links die IFC-Bauteile, rechts das Energiemodell](img/showcase/feature-ifc.webp)

    **IFC-Import.** Links das BIM-Modell, rechts das daraus erzeugte Energiemodell: Räume, Fenster, Konstruktionen und Angrenzungen. [Arbeitsablauf](workflows/from-ifc.md)

-   ![Dieselben Räume vor und nach „Räume neu aufbauen“](img/showcase/feature-cleanup.webp)

    **Bereinigen.** Eine importierte gbXML-Datei vor (links) und nach (rechts) *Räume neu aufbauen*: Lücken geschlossen, Wände begradigt, gemeinsame Wände zugeordnet. [Bereinigen](manual/modeling/cleanup.md)

-   ![Räume mit Beleuchtungsstärkekarten, Tageslichtsteuerungen und Blendungssensoren](img/showcase/feature-daylighting.webp)

    **Tageslicht.** Beleuchtungsstärkekarte (cyan), Tageslichtsteuerung (gelb) und Blendungssensor (magenta), in allen ausgewählten Räumen auf einmal hinzugefügt. [Tageslicht](manual/modeling/daylighting.md)

-   ![Zonentemperaturen als Heatmap mit Wertbeschriftungen](img/showcase/feature-results.webp)

    **Ergebnisse.** Zonentemperaturen einer EnergyPlus-Simulation an einem Julinachmittag, als Heatmap mit Beschriftungen. Beim Abspielen der Zeitleiste ändern sie sich. [Ergebnisse](manual/results/index.md)

-   ![Ein offenes Geschoss, eingefärbt nach Randbedingung](img/showcase/feature-matching.webp)

    **Oberflächen zuordnen.** Grüne Wände und Böden sind dem Nachbarraum zugeordnet, blaue grenzen an die Außenluft. [Oberflächen zuordnen](manual/modeling/surface.md#surface-matching)

-   ![Ein Gebäude in vier Darstellungsmodi](img/showcase/feature-modes.webp)

    **Darstellungsmodi.** Ein Modell, von links nach rechts nach *Oberflächentyp*, *Randbedingung*, *Gebäudestockwerk* und *Thermischer Zone*. [Darstellung](manual/rendering.md)

</div>

## Beispiele

Zwei importierte Gebäude und vier, die mit den [Formgeneratoren](manual/scripts/building-shapes.md), Zuordnen, Fensterflächenanteil,
Überständen und Verschattung der Umgebung entstanden sind. Die Farben sind die [Darstellungsmodi](manual/rendering.md).

<div class="grid cards zonal-gallery" markdown>

-   ![Viergeschossiges Bürogebäude mit gewölbtem Dach](img/showcase/institute.webp)

    **Institutsgebäude aus IFC**, 82 Räume auf 5 Ebenen mit 206 Fenstern, erzeugt mit dem Skript *Space Boundaries* und *Räume neu aufbauen*. Modell: AC20-Institute-Var-2, KIT.

-   ![Großes Bürogebäude ohne Dach](img/showcase/headquarters.webp)

    **Firmensitz aus gbXML**, eine gbXML-Beispieldatei nach *Räume neu aufbauen*, Dächer ausgeblendet.

-   ![Innenhofgebäude, eingefärbt nach Oberflächentyp](img/showcase/courtyard.webp)

    **Innenhof**, 4 Geschosse mit Überständen, eingefärbt nach *Oberflächentyp*.

-   ![U-förmiges Gebäude zwischen zwei Nachbarblöcken](img/showcase/u-shape.webp)

    **U-Form mit Nachbarn**, 4 Geschosse, Fensterüberstände und Verschattung der Umgebung, eingefärbt nach *Randbedingung*.

-   ![H-förmiges Gebäude, eingefärbt nach Thermischer Zone](img/showcase/h-shape.webp)

    **H-Form**, 3 Geschosse, eingefärbt nach *Thermischer Zone*: Rand- und Kernzonen werden je Geschoss erzeugt.

-   ![Zwölfgeschossiges Hochhaus zwischen Nachbarblöcken](img/showcase/tower.webp)

    **Hochhaus im Kontext**, 12 Geschosse, 45 % Fensterflächenanteil, Verschattung durch Nachbargebäude.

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
