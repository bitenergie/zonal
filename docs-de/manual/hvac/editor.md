# Node-Editor

!!! reference "Referenz"

    Editor
    :   Node-Editor *Zonal HLK*

    Panel
    :   Seitenleiste ‣ Zonal und Seitenleiste ‣ Node

**HLK-Editor öffnen** teilt die 3D-Ansicht und zeigt den Tree in der unteren Hälfte. ++ctrl+space++ vergrößert den Editor
unter dem Mauszeiger auf das ganze Fenster und wieder zurück.

## Kreise und Ketten

<figure markdown="span">
  ![Ein Heizkreis: Pumpe, Kessel und Sollwert führen zu Supply, das Heizregister der Heizkörper führt zu Demand.](../../img/hvac/heating-loop.webp)
  <figcaption>Ein Heizkreis: Pumpe, Kessel und Sollwert führen zu Supply, das Heizregister der Heizkörper führt zu Demand.</figcaption>
</figure>

Ein Kreis hat zwei Seiten, und jede ist eine offene Kette, die **im Loop-Node endet**. Den Rückweg verbinden Sie nie.

Supply (Versorgungsseite)
:   Was Luft oder Wasser erwärmt oder kühlt: Pumpe oder Ventilator, Kessel, Register. Die Verbindungen von Node zu Node
    zeigen die Strömungsrichtung. Ein Sollwertregler ist meist der letzte Node vor dem Loop.

Demand (Verbraucherseite)
:   Was sie verbraucht. Im Wasserkreis sind das Register, im Luftkreis die Luftauslässe. Verbinden Sie jeden mit *Demand*.

Controls
:   Nodes aus dem Menü [*Operation*](controls.md#operation). Optional.

<figure markdown="span">
  ![Ein Luftkreis: Außenluft, Kühlregister, Ventilator und Sollwert führen zu Supply, der Luftauslass der Räume führt zu Demand.](../../img/hvac/air-loop.webp)
  <figcaption>Ein Luftkreis: Außenluft, Kühlregister, Ventilator und Sollwert führen zu Supply, der Luftauslass der Räume führt zu Demand.</figcaption>
</figure>

Manche Komponenten gehören zu zwei Kreisen. Eine Kältemaschine hat *Supply Water* für das Kaltwasser und *Demand Water* für
den Kühlturm: Das erste liegt in der Versorgungskette des einen Kreises, das zweite führt zu *Demand* des anderen.

## Nodes hinzufügen und verbinden

++shift+a++
:   Das Menü *Add* öffnen. Tippen Sie einen Teil des Namens, um alle Komponenten zu durchsuchen, zum Beispiel `boiler`.

Stecker-Schaltfläche
:   Neben einem leeren Eingang. Sie fügt den Node hinzu, der dort üblicherweise hingehört, und verbindet ihn.

Von Socket zu Socket ziehen
:   Zwei Nodes verbinden. Sockets verschiedener Farben passen nicht zusammen; eine falsche Verbindung wird rot und nicht
    exportiert.

| Socket | Führt |
| --- | --- |
| Hellblau | Luft |
| Dunkelblau | Wasser |
| Grün | Thermische Zonen |
| Grau | Ein Bauteil, etwa das Heizregister eines Heizkörpers |
| Orange | Regelung eines Kreises |
| Violett | Kältemittel eines VRF-Systems |
| Gelb | Ein Zeitplan |

Ein rotes *Fehlt* auf einem Node nennt die Eingänge, die er braucht.
Stummgeschaltete Nodes (++m++) werden nicht exportiert. In einer Kette werden dann die Nodes davor und dahinter direkt
verbunden.

**Nodes anordnen** legt jede Kette in eine Reihe, die an ihrem Loop endet, die Versorgung über den Verbrauchern.

## Parallele Zweige

<figure markdown="span">
  ![Zwei Kessel nebeneinander, vor dem Sollwert durch einen Mixer zusammengeführt.](../../img/hvac/parallel.webp)
  <figcaption>Zwei Kessel nebeneinander, vor dem Sollwert durch einen Mixer zusammengeführt.</figcaption>
</figure>

Verbinden Sie einen Ausgang mit mehreren Nodes, um den Strom aufzuteilen. Folgt nach den Zweigen noch etwas, etwa ein
Sollwert, führen Sie sie mit dem Node **Mixer** (Menü *Loops*) zusammen. Folgt direkt der Loop, verbinden Sie alle Zweige mit
*Supply*. Jede Seite kann sich einmal teilen und wieder zusammenführen.

## Eingebaute Teile

Manche Register, Ventilatoren und Wärmetauscher können im Luftstrom liegen oder in einem anderen Gerät. Der Schalter auf dem
Node legt das fest:

Im Strom
:   Eine Komponente eines Luftkreises oder der Außenluft.

Eingebaut
:   Teil eines Luftauslasses, eines Zonengeräts oder eines Unitary System. Der Ausgang *Part* führt zu diesem Gerät.

Ein Register mit Wasser hat außerdem einen Wasserausgang: Verbinden Sie ihn mit *Demand* des Wasserkreises. Ein leerer Eingang
für ein Teil bekommt das Standardteil von OpenStudio.

## Thermische Zonen

Der Node **Thermal Zones** (Menü *Zones*) listet die Zonen auf und zeigt ihre Anzahl und Grundfläche.

Auswahl übernehmen
:   Die Zonen der Auswahl in der 3D-Ansicht nehmen, ganze Räume oder einzelne Oberflächen. ++shift++ und Klick fügt sie zur
    Liste hinzu.

Pfeil-Schaltfläche
:   Die Räume des Nodes in der 3D-Ansicht auswählen.

Menü-Schaltfläche
:   Die Liste mit den Zonen eines Gebäudestockwerks füllen oder mit *Alle Zonen ohne Anlage*.

Die Liste selbst steht in der Seitenleiste (++n++, Tab **Node**), dort können Sie auch Namen eintippen: eine Zone
anklicken und ihren Namen unter der Liste ändern. Ein Raum ohne thermische Zone steht unter dem Namen seines Raums.

Eine Zone kann ihre Luft aus einem Luftkreis bekommen und zusätzlich andere Geräte haben, etwa Heizkörper.

## Werte

Die wichtigsten Werte stehen auf dem Node, alle anderen in der Seitenleiste (++n++, Tab **Node**). Die Namen sind die von
OpenStudio und bleiben deshalb in jeder Sprache englisch.

Automatisch
:   EnergyPlus berechnet den Wert. Klicken Sie darauf, um einen eigenen einzugeben.

Zurücksetzen-Schaltfläche
:   Neben einem Wert, den Sie geändert haben: zurück zum Standard.

Alle Felder
:   Am Ende der Seitenleiste: [Felder, die Zonal nicht zeigt](../inspector/properties.md#all-fields), etwa die g-Funktionen
    einer Erdsonde.

## Zeitpläne

Zeitpläne kommen aus dem [Inspektor](../inspector/schedules.md) und den [Vorlagen](../library/index.md). Tippen Sie den Namen
in das Feld einer Komponente, oder verwenden Sie den Node **Zeitplan** (Menü *Add*): Verbinden Sie seinen Ausgang mit den
gelben Eingängen aller Komponenten, die sich den Zeitplan teilen.

Plus-Schaltfläche
:   Einen neuen Zeitplan anlegen. Er beginnt mit 1, oder mit 20 °C, wenn die verbundene Komponente eine Temperatur braucht.

Kopieren-Schaltfläche
:   Eine bearbeitbare Kopie anlegen, zum Beispiel vom Zeitplan einer Vorlage.

Die Regeln und der Kalender stehen in der Seitenleiste (++n++, Tab **Node**), wie im Inspektor. Es ist derselbe Zeitplan: Eine
Änderung gilt überall, wo er verwendet wird, auch in thermischen Zonen.

Nur die wichtigsten Zeitplanfelder haben einen Eingang auf dem Node. Die Stecker-Schaltfläche neben den anderen Feldern, in
der Seitenleiste, fügt einen Eingang hinzu und verbindet ihn. Sie nimmt den Zeitplan-Node mit demselben Zeitplan, bei einem
leeren Feld den ausgewählten, sonst einen neuen. Dieselbe Schaltfläche trennt ein verbundenes Feld, das seinen Zeitplan behält.

## Kennlinien

Kennlinien geben an, wie sich Leistung und Wirkungsgrad mit Temperatur und Last ändern. Ein leeres Kennlinienfeld verwendet
die Standard-Kennlinie der Komponente. Die Schaltfläche neben dem Feld legt eine Kopie an, die Sie im Panel **Kennlinien**
(Seitenleiste, Tab **Node**) bearbeiten können.

Die Kennlinien gehören zum Tree und werden über ihren Namen geteilt: Eine Änderung gilt für jede Komponente, die die Kennlinie
verwendet. *Verwendet von* zeigt, wie viele das sind.

![Panel Kennlinien mit dem Diagramm einer Kältemaschinen-Kennlinie](../../img/hvac/curve.webp)

Das Diagramm zeigt die Kennlinie zwischen ihren Minimal- und Maximalwerten und folgt jeder Änderung. Eine Kennlinie mit
mehreren Eingangsgrößen ist über der ersten aufgetragen, mit je einer Linie für den kleinsten, mittleren und größten Wert der
zweiten. Weitere Eingangsgrößen bleiben in der Mitte ihres Bereichs; die Werte stehen unter dem Diagramm. Liegt ein Minimum
nicht unter seinem Maximum, gibt es kein Diagramm.

## Fertige Anlagen

**Fertige Anlage** fügt eine vollständige Anlage hinzu: 1 bis 10 sind die Anlagentypen aus ASHRAE 90.1 Anhang G, 11 bis 14
verbinden Geräte in den Räumen mit einem Luftkreis für die Außenluft. Wählen Sie die Anlage und die Zonen: die ausgewählten Räume, die eines Stockwerks oder alle, die noch keine Anlage haben. Danach lässt sich alles
ändern.

| Nr. | Anlage | Inhalt |
| --- | --- | --- |
| 1 | Raumklimagerät | Geräte in den Zonen mit Direktverdampfer, Heizwasser aus einem Kessel |
| 2 | Raumgerät mit Wärmepumpe | Geräte in den Zonen mit Wärmepumpe und elektrischer Heizung |
| 3 | Dachgerät mit Klimatisierung | Ein Luftkreis je Zone, Direktverdampfer und Gasheizung |
| 4 | Dachgerät mit Wärmepumpe | Ein Luftkreis je Zone, Wärmepumpe und elektrische Heizung |
| 5 | Dachgerät, VAV mit Nachheizung | Direktverdampfer, Luftauslässe mit Heizwasser aus einem Kessel |
| 6 | Dachgerät, VAV mit Ventilatorboxen | Direktverdampfer, Luftauslässe mit Ventilator und elektrischer Nachheizung |
| 7 | VAV mit Nachheizung | Kältemaschine mit Kühlturm, Luftauslässe mit Heizwasser aus einem Kessel |
| 8 | VAV mit Ventilatorboxen | Kältemaschine mit Kühlturm, Luftauslässe mit Ventilator und elektrischer Nachheizung |
| 9 | Luftheizung, Gas | Ein Luftkreis je Zone, Gasheizung, keine Kühlung |
| 10 | Luftheizung, elektrisch | Ein Luftkreis je Zone, elektrische Heizung, keine Kühlung |
| 11 | Gebläsekonvektoren mit Außenluftanlage | Gebläsekonvektoren, Kältemaschine mit Kühlturm, Kessel |
| 12 | Kühlbalken mit Außenluftanlage | Aktive Kühlbalken, Heizkörper, Kältemaschine mit Kühlturm, Kessel |
| 13 | VRF mit Außenluftanlage | Innengeräte mit einem gemeinsamen Außengerät, elektrische Zusatzheizung |
| 14 | Erdwärmepumpen mit Außenluftanlage | Wärmepumpen an einem Kreis mit Erdsondenfeld, elektrische Zusatzheizung |

In den Anlagen 5 und 7 öffnen die Auslässe weiter, wenn ein Raum mehr Wärme braucht (*Damper Heating Action* `Reverse`). Bei
OpenStudio selbst und bei einem Auslass, den Sie selbst hinzufügen, steht `Normal`: Er heizt nur mit dem kleinsten Luftstrom, und
Räume können kalt bleiben.

In den Anlagen 11 bis 14 hat der Luftkreis eine Wärmerückgewinnung und ist für die Außenluft ausgelegt, die die Räume brauchen.
Er bläst Luft mit 18 °C ein, bei Kühlbalken mit 14 °C. Die Geräte in den Räumen heizen und kühlen nur.

!!! warning "Das Erdsondenfeld von Anlage 14 auslegen"

    EnergyPlus legt es nicht aus. Der Node *Ground Heat Exchanger, Vertical* beginnt mit 120 Bohrungen von 76,2 m und 0,03 m³/s.
    Geben Sie Anzahl, Länge und Auslegungsvolumenstrom für Ihr Gebäude ein, dazu die Werte des Erdreichs.
