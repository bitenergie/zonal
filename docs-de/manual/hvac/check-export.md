# Prüfen, Export und Import

!!! reference "Referenz"

    Panel
    :   Seitenleiste ‣ Zonal ‣ HLK-Anlagen

## Anlage prüfen

Listet auf, was OpenStudio oder EnergyPlus nicht annehmen würde oder was stillschweigend ohne Wirkung bliebe. Klicken Sie auf
eine Zeile, um ihre Nodes auszuwählen. Die Nodes tragen dieselben Meldungen. Nach der ersten Prüfung folgt die Liste jeder
Änderung.

<figure markdown="span">
  ![Ohne Pumpe und Sollwert zeigt der Loop zwei Fehler; die Heizkörper haben noch keine Zonen.](../../img/hvac/check.webp)
  <figcaption>Ohne Pumpe und Sollwert zeigt der Loop zwei Fehler; die Heizkörper haben noch keine Zonen.</figcaption>
</figure>

| Meldung | Was zu tun ist |
| --- | --- |
| *hat keine Pumpe*, *hat keinen Ventilator* | Fügen Sie der Versorgungsseite eine Pumpe oder einen Ventilator hinzu. |
| *hat keinen Sollwertregler am Ende der Versorgungsseite* | Fügen Sie einen [Sollwert](controls.md#setpoints) als letzten Node vor dem Loop hinzu. |
| *setzen Sie ihn hinter den Mixer* | Ein Sollwert steht in parallelen Zweigen direkt hinter einer Erdsonde. EnergyPlus leitet das Wasser dann an ihr vorbei und kann abbrechen. Setzen Sie den Sollwert ans Ende, vor den Loop. |
| *versorgt keine thermische Zone* | Verbinden Sie einen Node *Thermal Zones* und füllen Sie ihn. |
| *kein Thermostat in …* | Geben Sie der Zone einen Heiz- oder Kühlsollwert. |
| *läuft nie ohne Hygrostat in …* | Geben Sie der Zone einen Sollwert für die Entfeuchtung. |
| *mit einem Ventilator mit konstantem Volumenstrom müssen die Werte von … über 0 … sein* | EnergyPlus bricht ab, wenn ein solcher Ventilator ausschalten soll. Verwenden Sie *Fan, On Off* oder einen anderen Zeitplan. Auch Auslegungstage und der Standardtag des Zeitplans zählen. |
| *… liegt unter …* | Eine hohe und eine niedrige Temperatur einer Flächenheizung sind vertauscht. Prüfen Sie ihre Zeitpläne. |
| *versorgt die Regelzone … nicht* | Wählen Sie eine Zone, die der Luftkreis versorgt. Ein Sollwert folgt sonst der ersten Zone des Kreises. |
| *doppelt versorgt* | Die Zone bekommt ihre Luft aus zwei Luftkreisen. Entfernen Sie sie aus einem Node. |
| *mit nichts verknüpft* | Der Node wird nicht exportiert. Verbinden oder löschen Sie ihn. |
| *unbekannte thermische Zone* | Die Zone wurde umbenannt oder gelöscht. Übernehmen Sie die Räume neu. |
| *Es gibt keine Auslegungstage* | Siehe [Auslegungstage](#design-days). |

[Modell prüfen](../modeling/cleanup.md#check-model) enthält diese Probleme.

## Auslegungstage

EnergyPlus berechnet jeden Wert auf *Automatisch* mit den heißesten und kältesten Tagen des Ortes. Wählen Sie die `.ddy`-Datei,
die zur Wetterdatei gehört. Hat sie denselben Namen und liegt neben der `.epw`, genügt es, die
[Wetterdatei](../inspector/properties.md#weather-file) zu wählen.

## Export

Die Anlagen stehen in der exportierten `.osm` und `.idf`. gbXML und SDD enthalten nur, was die Übersetzer von OpenStudio
unterstützen. Teile, die sich nicht bauen lassen, werden mit einer Warnung in
[*Fehler und Warnungen anzeigen*](../file.md#tools) ausgelassen.

Die Objekte im Modell heißen wie die Nodes. Geräte, die es je Zone einmal gibt, tragen zusätzlich den Namen ihrer Zone.

## Import

**HLK importieren**, eine Option des `.osm`-Imports, zeichnet die Kreise, Zonengeräte, Sollwerte und Kennlinien der Datei als
Nodes. Hat die Szene schon eine exportierte Anlage, wird die importierte als Variante hinzugefügt.

- Komponenten, die der Editor nicht kennt, bekommen keinen Node. Die Warnungen listen sie auf.
- Mit [Unbekannte Werte behalten](../file.md#keep-unknown-values), standardmäßig an, setzt der Export diese Komponenten wieder an
  ihren Platz, ebenso die Zeitpläne und alle Felder, die die Nodes nicht zeigen, etwa die g-Funktionen einer Erdsonde.

!!! warning "Warnung"
    Eine Komponente ohne Node wird wieder neben der Komponente angeschlossen, die ihr Nachbar war, oder an ihren Kreis oder ihre
    Zone. Löschen Sie diese, wird die Komponente ausgelassen, und eine Warnung beim Export nennt sie.

    Die erhaltenen g-Funktionen gehören zum Sondenfeld der Datei. Ändern Sie Anzahl, Länge, Radius oder
    Tiefe der Bohrlöcher, erinnert eine Warnung beim Export daran: Fügen Sie neue unter
    [Alle Felder](../inspector/properties.md#all-fields) ein.

## Nicht abgedeckt

| Thema | Nicht verfügbar |
| --- | --- |
| Luftkreise | Hybride Lüftung; Unitary Systems mit mehreren Stufen oder variabler Drehzahl; Unitary Systems in Zweikanal-Kreisen |
| Zonen | Luftdurchströmte Decken; VRF-Geräte in einem Luftkreis; einzelne Oberflächen für Heiz- und Kühlflächen wählen (nur Böden, Decken, beides oder alle) |
| Wasserkreise | Betrieb nach Temperaturdifferenz; Wärmerückgewinnungskreise von Kältemaschinen |
| Werte | Kennfeldtabellen (`Table:Lookup`) |
