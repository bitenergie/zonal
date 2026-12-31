# Regelung und Betrieb

!!! reference "Referenz"

    Editor
    :   Node-Editor *Zonal HLK*

    Menü
    :   Add ‣ Controls und Add ‣ Operation

## Sollwerte

Ein Sollwertregler (Menü *Controls*) gibt vor, wie warm Luft oder Wasser an seiner Stelle in der Kette sein soll. Jeder
Luftkreis und jeder Wasserkreis braucht einen am Ende der Versorgungsseite, direkt vor dem Loop-Node. Stellen Sie den Node auf
*Luft* oder *Wasser*.

| Node | Der Sollwert folgt |
| --- | --- |
| Setpoint, Scheduled | Einem Zeitplan. **Ohne Zeitplan** ist er die Auslegungstemperatur des Kreises. |
| Setpoint, Outdoor Air Reset | Der Außentemperatur zwischen zwei Punkten. Die übliche Heizkurve. |
| Setpoint, Follow Outdoor Air, Follow Ground | Der Außenluft oder dem Erdreich |
| Setpoint, Warmest Zone, Coldest Zone | Der Zone mit der höchsten Kühl- oder Heizlast |
| Setpoint, Average Cooling, Average Heating | Der mittleren Last der Zonen |
| Setpoint, Single Zone Reheat, Single Zone Cooling, Single Zone Heating | Einer Regelzone |
| Setpoint, Mixed Air | Dem Sollwert am Ende des Kreises, abzüglich der Wärme des Ventilators. Gehört zwischen die Komponenten. |
| Setpoint, Minimum Humidity, Maximum Humidity | Den Hygrostaten der Zonen |
| Setpoint, Scheduled High and Low | Zwei Zeitplänen, für Kreise, die heizen und kühlen |

<figure markdown="span">
  ![Setpoint, Outdoor Air Reset: Je wärmer es draußen ist, desto kälter wird das Wasser.](../../img/hvac/reset.webp)
  <figcaption>Setpoint, Outdoor Air Reset: Je wärmer es draußen ist, desto kälter wird das Wasser.</figcaption>
</figure>

*Setpoint, Outdoor Air Reset* zeigt seinen Sollwert über der Außentemperatur. Das Diagramm folgt jeder Änderung der beiden
Punkte. Unter dem ersten und über dem zweiten Punkt bleibt der Sollwert gleich.

## Betrieb

Nodes des Menüs *Operation* werden mit dem Eingang **Controls** eines Loops verbunden. Ohne sie läuft ein Wasserkreis, sobald es
eine Last gibt, und ein Luftkreis immer.

Wann der Kreis läuft:

| Node | Wirkung |
| --- | --- |
| Night Cycle | Luftkreis: startet nachts den Ventilator, wenn eine Zone ihre Sollwerte verlässt |
| Optimum Start | Luftkreis: startet morgens gerade früh genug |
| Night Ventilation | Luftkreis: kühlt das Gebäude mit Nachtluft |
| Availability, Scheduled, Scheduled On, Scheduled Off | Ein und aus nach einem Zeitplan |
| Turn On / Turn Off at High / Low Temperature | Ein und aus nach einer Temperatur im Kreis oder im Freien |

Welche Geräte eines Wasserkreises laufen:

<figure markdown="span">
  ![Bis 5000 W läuft nur der erste Kessel, darüber laufen beide.](../../img/hvac/operation.webp)
  <figcaption>Bis 5000 W läuft nur der erste Kessel, darüber laufen beide.</figcaption>
</figure>

*Operation by Heating Load*, *Cooling Load*, *Outdoor Dry-Bulb*, *Wet-Bulb*, *Dewpoint* oder *Humidity* teilen die Last oder das
Wetter in Bereiche.

Bereich hinzufügen
:   Einen Bereich über dem letzten hinzufügen. *Bis* ist seine Obergrenze; in einem leeren Bereich läuft nichts.

Anlage hinzufügen
:   Ein Gerät der Versorgungsseite wählen. Das erste in der Liste hat Vorrang.

!!! warning "Warnung"
    Sobald ein Kreis einen solchen Node hat, laufen Geräte, die in keinem Bereich stehen, nie. *Anlage prüfen* meldet das.
