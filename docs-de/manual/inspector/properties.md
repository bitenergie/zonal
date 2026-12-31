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

*Auslegungstage* nimmt die `.ddy`-Datei des Ortes; eine gleichnamige neben der `.epw`-Datei wird von selbst gefunden.
Mit diesen Tagen legt EnergyPlus Heiz- und Kühlanlagen aus. Von den vielen in der Datei verwendet der Export Heizen 99,6 % und
Kühlen 0,4 %, außer *Alle Auslegungstage verwenden* ist an. Sie ersetzen die Auslegungstage der Vorlage.

## Wärmequelle

Ein Feld von *Construction*, für [Fußbodenheizungen und Heiz- und Kühldecken](../hvac/components.md#radiant-floors-and-ceilings).
*Wärmequelle nach Schicht* ist die Nummer der Schicht, hinter der die Rohre oder Drähte liegen, von außen gezählt. 0
bedeutet keine. Die Konstruktion braucht mindestens zwei Schichten, und die letzte kann nicht gewählt werden.

## Alle Felder { #all-fields }

Am Ende der Felder setzt *Alle Felder*, was OpenStudio kennt, Zonal aber nicht zeigt, zum Beispiel *View Factor to Ground*
einer Oberfläche. Die [HLK-Nodes](../hvac/editor.md#values) haben dieselbe Liste.

Feld hinzufügen
:   Nach dem Namen suchen. Ein Feld aus einer importierten Datei beginnt mit seinem Wert dort, jedes andere mit dem Standard.

Wert
:   Wie in einer `.osm`-Datei. Hat ein Feld feste Auswahlwerte oder verweist es auf ein anderes Objekt, schlägt das Textfeld
    Namen vor. Ein leerer Wert leert das Feld.

Tabelle einfügen
:   Nur für Tabellen wie die g-Funktionen einer Erdsonde: nimmt die Zahlen aus der Zwischenablage, etwa Spalten einer
    Tabellenkalkulation oder eine Liste aus Ironbug.

Feld entfernen (**X**)
:   Es gilt wieder der Wert der importierten Datei oder der Standard.

Diese Werte haben Vorrang vor allen anderen. Lehnt OpenStudio einen ab, nennt ihn eine Warnung beim Export, und der bisherige
Wert bleibt. Bei Typen, deren Felder Zonal vollständig zeigt, etwa Materialien, gibt es nichts hinzuzufügen.

!!! note "Hinweis"
    Noch nicht abgedeckt: Facility, ShadingControl, FrameAndDivider.
