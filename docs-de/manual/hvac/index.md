# HLK-Anlagen

!!! reference "Referenz"

    Editor
    :   3D-Viewport und Node-Editor *Zonal HLK*

    Panel
    :   Seitenleiste ‣ Zonal ‣ HLK-Anlagen

<figure markdown="span">
  ![Das Panel HLK-Anlagen, bevor es eine Anlage gibt](../../img/panel-hvac.png){ width="440" }
  <figcaption>Das Panel HLK-Anlagen.</figcaption>
</figure>

Zeichnen Sie die Heizungs-, Kühl- und Lüftungsanlagen des Gebäudes als Nodes. Der Export schreibt sie in das
OpenStudio-Modell und verbindet sie mit den thermischen Zonen Ihrer Räume. Nach der Simulation zeigen die Nodes
Temperaturen, Volumenströme und Leistungen.

Neu hier? Der Arbeitsablauf [Eine HLK-Anlage](../../workflows/hvac-system.md) baut eine kleine Anlage von Anfang bis Ende.

## Konzepte

| Im Editor | Bedeutung |
| --- | --- |
| Node-Tree | Alle HLK-Anlagen des Gebäudes. Der Tree unter *Exportierte Anlage* wird geschrieben; andere Trees sind **Varianten**. |
| Node | Eine Komponente mit ihren OpenStudio-Werten, etwa ein Kessel, ein Heizregister oder ein Ventilator. |
| Loop-Node | Ein Luftkreis (*Air Loop*) oder ein Wasserkreis (*Plant Loop*). Die Ketten seiner beiden Seiten enden hier. |
| Verbindung | Die Richtung der Luft oder des Wassers. |
| Node *Thermal Zones* | Die Räume, die von Luftauslässen und Zonengeräten versorgt werden. |

Ein Luftauslass oder Zonengerät braucht nur **einen Node für alle seine Räume**. Der Export legt für jede Zone eine Kopie an.

## Bevor Sie beginnen

- Jeder Raum braucht eine thermische Zone; [Zone pro Raum](../modeling/spaces-groups.md#zone-per-space) setzt alle auf einmal.
- Jede Zone braucht einen Thermostat: einen Heiz- oder Kühlsollwert in den Eigenschaften der
  [Thermischen Zone](../properties/thermal-zone.md). Ohne ihn läuft die Anlage nie.
- Schalten Sie *Ideale Luftlasten* in Zonen aus, die eine Anlage bekommen.
- EnergyPlus legt die Anlagen mit [Auslegungstagen](check-export.md#design-days) aus.

## Optionen

Exportierte Anlage
:   Der Tree, der exportiert wird. *Neu* beginnt einen leeren.

Fertige Anlage
:   Eine [vollständige Anlage](editor.md#ready-made-systems) für ausgewählte Zonen hinzufügen.

HLK-Editor öffnen
:   Den Tree in einem Node-Editor unter der 3D-Ansicht zeigen.

Anlage prüfen
:   Die [Probleme](check-export.md#check-system) des Trees auflisten.

Ergebnisse
:   Wie oft EnergyPlus die [Ergebnisse der Anlagen](results.md) schreibt: *Nie*, *Stündlich*, *Täglich* oder *Monatlich*.

Auslegungstage
:   Die `.ddy`-Datei des Ortes.

Die Seitenleiste des Node-Editors (++n++, Tab **Zonal**) hat dasselbe Panel, zusätzlich mit *Nodes anordnen*.

## Abschnitte

- [Node-Editor](editor.md)
- [Komponenten](components.md)
- [Regelung und Betrieb](controls.md)
- [Prüfen, Export und Import](check-export.md)
- [Ergebnisse auf den Nodes](results.md)
