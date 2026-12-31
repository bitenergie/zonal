# Referenzhandbuch

Jedes Panel, Werkzeug und jede Option, die Zonal zu Blender hinzufügt. Neu in Blender? Beginnen Sie mit [Erste Schritte](../get-started.md).

Die meisten Panels befinden sich in der **Seitenleiste** (++n++) des 3D-Viewports, in den Tabs **Zonal** und **Zonal-Daten**.
Welcher Tab welches Panel zeigt, legen Sie in den [Einstellungen](preferences.md#sidebar-panels) fest; unten stehen die Standardorte.

<figure markdown="span">
  ![Ein vierstöckiges L-förmiges Gebäude im 3D-Viewport](../img/view-model.png)
  <figcaption>Das Demomodell dieses Handbuchs: ein vierstöckiges Gebäude mit einem Nachbarblock als Verschattung durch die Umgebung.</figcaption>
</figure>

## Konzepte

| OpenStudio | Blender |
| --- | --- |
| Space (Raum) | Eine **Sammlung** (ihr Name ist der Standardraumname) |
| Surface, Sub Surface, Shading Surface (Oberfläche, Teiloberfläche, Verschattungsfläche) | Ein **Mesh-Objekt** mit einer Fläche und einem **Oberflächentyp** |
| Eigenschaften einer Oberfläche | Zonal-Eigenschaften des Objekts (`Object.zonal`); angrenzende und übergeordnete Oberflächen sind Verknüpfungen zu Objekten und folgen daher Umbenennungen |
| Raumtyp, Thermische Zone, Gebäudestockwerk, Gebäudeeinheit, Konstruktionssatz | Einmal pro **Raum** gespeichert (an seiner Sammlung), nie pro Oberfläche |
| Benannte Objekte (Zonen, Stockwerke, Konstruktionen, ...) | Die [Namensbibliothek](library/library.md) und der Speicher des [Inspektors](inspector/index.md) |
| Luftkreise, Wasserkreise, Zonengeräte | Nodes in einem **Node-Tree** [*Zonal HLK*](hvac/index.md) |
| Zeichenhilfen | Meshes in der Sammlung `Zonal - Loose Geometry` (werden nie exportiert) |
| Verbundene Kopien des Modells (ältere Versionen) | Meshes in den Sammlungen `Zonal - Joined …` (werden nie exportiert) |

## Inhalt

| Abschnitt | Wo in Blender |
| --- | --- |
| [Import / Export](file.md) | Eigenschaften-Editor ‣ Szene ‣ Zonal |
| [Modellierung](modeling/index.md) | Seitenleiste ‣ Zonal ‣ Modellierung |
| [Mesh-Werkzeuge](mesh-tools/index.md) | Seitenleiste ‣ Zonal ‣ Mesh-Werkzeuge (Edit Mode) |
| [Eigenschaften](properties/index.md) | Seitenleiste ‣ Zonal ‣ Eigenschaften |
| [Vorlage & Bibliothek](library/index.md) | Seitenleiste ‣ Zonal-Daten ‣ Vorlage & Bibliothek |
| [Oberflächensuche](search/index.md) | Seitenleiste ‣ Zonal-Daten ‣ Oberflächensuche |
| [OpenStudio-Inspektor](inspector/index.md) | Seitenleiste ‣ Zonal ‣ OpenStudio-Inspektor |
| [HLK-Anlagen](hvac/index.md) | Seitenleiste ‣ Zonal ‣ HLK-Anlagen, Node-Editor *Zonal HLK* |
| [Darstellung](rendering.md) | Viewport-Shading-Popover ‣ Zonal |
| [Ergebnisse](results/index.md) | Seitenleiste ‣ Zonal-Daten ‣ Ergebnisse |
| [Skripte](scripts/index.md) | Seitenleiste ‣ Zonal-Daten ‣ Skripte |
| [Einstellungen](preferences.md) | Edit ‣ Preferences ‣ Add-ons ‣ Zonal |
