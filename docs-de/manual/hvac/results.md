# Ergebnisse auf den Nodes

!!! reference "Referenz"

    Editor
    :   Node-Editor *Zonal HLK*

    Panel
    :   Seitenleiste ‣ Zonal ‣ Ergebnisse

<figure markdown="span">
  ![Der simulierte Heizkreis: Der Kessel liefert bis zu 5,18 kW und 5,74 MWh im Jahr.](../../img/hvac/results.webp)
  <figcaption>Der simulierte Heizkreis: Der Kessel liefert bis zu 5,18 kW und 5,74 MWh im Jahr.</figcaption>
</figure>

Laden Sie die `eplusout.sql` der Simulation, und die Nodes zeigen, was die Anlage getan hat. Der Dateidialog beginnt bei den
Ergebnissen des letzten Exports: im Ordner `run` neben der `.osm`, in einem Ordner mit ihrem Namen. Es ist dieselbe Datei wie im
Panel [Ergebnisse](../results/index.md) der 3D-Ansicht.

## Ausgabe

*Ergebnisse* im Panel **HLK-Anlagen** legt fest, wie oft EnergyPlus die Werte schreibt. Stellen Sie das **vor dem Export** ein.

| Häufigkeit | Verwendung |
| --- | --- |
| Stündlich | Zeigt, wie die Anlagen laufen. Etwa 0,2 MB je Größe und Jahr; große Dateien bei Gebäuden mit vielen Zonen. |
| Täglich, Monatlich | Mittelwerte, kleine Dateien |
| Nie | Keine Ergebnisse der Anlagen |

## Auf Nodes zeigen

Nichts
:   Keine Ergebnisse auf den Nodes.

Periode
:   Die ganze Simulation: der Bereich der Temperaturen, solange etwas strömt, die höchsten Leistungen und die Energie.

Einzelbild
:   Die Werte am aktuellen Frame, mit der Zeiteinteilung der [Animation](../results/animation.md). Spielen Sie die Zeitleiste
    ab, um die Anlage zusammen mit den eingefärbten Räumen zu beobachten.

## Aktiver Node

Unter den Schaltflächen stehen die Werte des aktiven Nodes, bei einer Kopie je Zone für jede Zone. *Auslegung durch EnergyPlus*
listet auf, was EnergyPlus für die Werte auf *Automatisch* berechnet hat.

## Wenn ein Node nichts zeigt

- Der Node oder eine Zone wurde nach dem Export umbenannt. Ergebnisse werden über den Namen gefunden: Exportieren und simulieren
  Sie erneut.
- *Ein anderer Node heißt genauso*: Geben Sie den Nodes verschiedene Bezeichnungen und simulieren Sie erneut.
- Die Komponente gibt selbst nichts aus, etwa ein Plenum oder *Zone Ventilation*.

Wenn Sie die Anlage ändern, zeigen die Nodes die Ergebnisse der **alten**, bis Sie erneut simulieren.
