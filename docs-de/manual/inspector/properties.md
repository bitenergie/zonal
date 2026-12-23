# Eigenschaften

!!! reference "Referenz"

    Panel
    :   Seitenleiste ‣ Zonal ‣ OpenStudio-Inspektor ‣ Eigenschaften

<figure markdown="span">
  ![Der Inspektor mit einer Oberfläche](../../img/panel-inspector-surface.png){ width="320" }
  <figcaption>Die Felder einer Oberfläche.</figcaption>
</figure>

Die Felder des gewählten Objekts.

## Objekttypen

| Gruppe | Typen | Gespeichert in |
| --- | --- | --- |
| Geometrie | Surface, SubSurface, ShadingSurface, InteriorPartitionSurface | Den Zonal-Eigenschaften des Objekts |
| Geometrie | Building, Space | Szene; Space an seiner Sammlung |
| Tageslicht | Daylighting:Control, IlluminanceMap, Glare:Sensor | Eigenschaften des Empty |
| Simulation | WeatherFile | Szene |
| HLK | ThermalZone | Szene |
| Ressourcen | BuildingStory, BuildingUnit, SpaceType, Standard-Konstruktions- / Zeitplansätze, Standardkonstruktionen für (Teil-)Oberflächen | Szene |
| Konstruktionen | Construction, opake und masselose Materialien, Luftschicht, einfache Verglasung, Beschattung | Szene |
| Zeitpläne | Schedule | Szene |

In der Szene gespeicherte Objekte werden beim Export in die `.osm` geschrieben, und ihre Werte haben Vorrang vor den Eigenschaften einzelner Oberflächen.
Standardwerte werden nicht exportiert.

## Nordachse

Ein Feld von *Gebäude*. Mit **+ Nordachse** fügen Sie es hinzu (benutzerdefinierte Szeneneigenschaft `northAxis`).

## Wetterdatei

Eine `.epw`-Datei wählen: ihre Standortdaten füllen die Felder. Ein Feld, das von der Datei abweicht, erhält eine Schaltfläche zum Zurücksetzen.

!!! note "Hinweis"
    Noch nicht abgedeckt: Facility, ShadingControl, FrameAndDivider.
