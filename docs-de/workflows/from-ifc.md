# Aus IFC (Bonsai)

Verwenden Sie dies für BIM-Modelle. Die IFC-Skripte lesen die IFC-Daten und bauen Räume, Oberflächen, Fenster, Stockwerke
und Konstruktionen auf. Sie benötigen das Add-on **Bonsai** (es bringt `ifcopenshell` mit); Zonal liest das Projekt nur, es
verändert es nie. Die Videos verwenden ein Bürogebäude mit 82 Räumen
(`AC20-Institute-Var-2.ifc`, KIT).

## 1. Die Datei wählen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/ifc-1.mp4"></video>

1. Im [Skript-Panel](../manual/scripts/index.md) die Kategorie auf **IFC** stellen.
2. Den Pfad einer `.ifc` / `.ifczip` in **IFC-Datei** eintippen. Oder das Modell in Bonsai laden (*File > Open IFC Project*)
   und das Feld leer lassen.

## 2. Prüfen, was die Datei bietet

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/ifc-2.mp4"></video>

[**Check Report**](../manual/scripts/ifc.md#scripts) ausführen (Markdown oder CSV). Er zeigt Schema, Einheiten,
Georeferenzierung, Qualität der Raumbegrenzungen und fehlende Materialien. Das entscheidet über Schritt 4.

## 3. Konstruktionen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/ifc-3.mp4"></video>

Zuerst **Constructions** ausführen. Es wandelt die Materialschichtaufbauten in OpenStudio-Konstruktionen um und speichert
sie als zusätzliche Vorlage, die der Export liest. Ohne sie haben die Oberflächen Konstruktionen ohne Schichten.

## 4. Die Geometrie aufbauen

**Eines** davon ausführen (jedes fügt eine neue Sammlung hinzu):

| Ihre Datei enthält | Ausführen |
| --- | --- |
| Raumbegrenzungen (2. Ebene ist am besten) | **Space Boundaries**: Oberflächen, Fenster, Türen, Angrenzungen, Erdkontakt |
| `IfcSpace`-Objekte, keine Begrenzungen | **Spaces**, dann Schritt 5 |
| Nur Wände, Decken, Dächer, Fenster | **Spaces from Building Elements**: findet Räume als umschlossene Luft |

### Space Boundaries

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/ifc-4.mp4"></video>

Um zu steuern, wo die Oberfläche in der Wand liegt, ändern Sie unter **Variablen** die Positionen
(Innenseite, Mitte, Kernmitte, Außenseite; bei Decken auch Oberseite). Standardmäßig liegen äußere Oberflächen an der
Außenseite, Innenwände in der Mitte und Innendecken an der Oberseite.

### Spaces from Building Elements

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/ifc-6.mp4"></video>

Dieses Skript hat viele Variablen: die Seitenleiste nach unten scrollen, um **Ausführen** zu erreichen. Es durchsucht
das ganze Gebäude, was hier etwa 40 Sekunden dauert; das Video überspringt die Wartezeit.

## 5. Das Gebäude vervollständigen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/ifc-5.mp4"></video>

Nach **Spaces** **Storeys, Zones and Site** (Stockwerke, Thermische Zonen, Nordachse, Standort) und **Windows and Doors**
ausführen. Optional **Shading** für Verschattungseinrichtungen und Nachbarn ausführen.

## 6. Wenn Räume fehlen

Die Meldungen lesen ([**Fehler und Warnungen anzeigen**](../manual/file.md#tools)). Bei *Spaces from Building Elements* eine
kleinere Voxelgröße oder eine größere Lückentoleranz probieren; Undichtigkeiten werden als Linien gezeigt. Alternativ
**Wall Centre Lines** ausführen und die Räume mit
[**Räume aus Plan erstellen**](../manual/modeling/spaces-groups.md#create-spaces-from-diagram) aufbauen (siehe
[Aus einer 2D-Zeichnung](from-2d-drawing.md)).

## 7. Von Hand korrigieren

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/drawing-5.mp4"></video>

Das Ergebnis wie jedes andere Modell bearbeiten: lose Geometrie,
[**Lose Geometrie projizieren**](../manual/modeling/subsurface.md#operators) für Fenster,
[**Zuordnen**](../manual/modeling/surface.md#surface-matching) nach dem Verschieben eines Raums. Mit den
[Darstellungsmodi](../manual/rendering.md) Oberflächen mit falscher Randbedingung finden.

## 8. Exportieren

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/zero-7.mp4"></video>

**.osm exportieren** wie gewohnt. Solange Bonsai aktiv ist, *File > Export > OpenStudio-Modell (.osm)* verwenden. Die Vorlage
von *Constructions* wird automatisch hinzugefügt; fügen Sie eine Hauptvorlage für Zeitpläne und Lasten hinzu.

Details zu jedem IFC-Skript stehen unter [Skripte ‣ IFC](../manual/scripts/ifc.md).
