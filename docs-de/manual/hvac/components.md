# Komponenten

!!! reference "Referenz"

    Editor
    :   Node-Editor *Zonal HLK*

    Menü
    :   Add (++shift+a++)

Die Nodes des Menüs *Add*, nach Untermenüs. Ihre Namen sind die von OpenStudio und bleiben englisch. *Controls* und *Operation*
haben [eine eigene Seite](controls.md). Welche Komponenten zusammenpassen: [Spickzettel HLK-Komponenten](../../cheat-sheet-hvac.md).

## Loops

| Node | Verwendung |
| --- | --- |
| Air Loop | Zentrale Lüftungsanlage. *Two Ducts* fügt eine zweite Versorgungsseite für Zweikanal-Luftauslässe hinzu. |
| Plant Loop | Heizwasser, Kaltwasser, Kühlwasser oder Trinkwarmwasser. *Loop Type* und *Exit Temperature* sind seine Auslegungswerte. |
| Mixer | Führt [parallele Zweige](editor.md#parallel-branches) zusammen |

## Air (Luft)

Komponenten eines Luftkreises und Teile von Geräten.

| Nodes | Verwendung |
| --- | --- |
| Outdoor Air System | Außenluft für den Luftkreis, mit Regelung der freien Kühlung (Economizer). Wärmerückgewinnung und Register für die Außenluft führen zu seinen Eingängen *Outdoor Air* und *Relief Air*. |
| Fan: Constant Volume, Variable Volume, On Off, System Model | Ventilatoren. Jeder Luftkreis braucht einen. *On Off* ist für taktende Geräte. |
| Heating Coil: Water, Electric, Gas, DX Single Speed, Water Source Heat Pump | Heizregister |
| Cooling Coil: Water, DX Single Speed, DX Two Speed, Water Source Heat Pump | Kühlregister |
| Heat Recovery | Wärmerückgewinnung zwischen Außenluft und Fortluft |
| Evaporative Cooler: Direct, Indirect | Verdunstungskühler |
| Humidifier: Electric, Gas | Befeuchter. Braucht direkt dahinter *Setpoint, Minimum Humidity* und einen Hygrostat in einer Zone. |
| Unitary System, Unitary Heat Pump, Unitary VAV with Bypass | Ventilator und Register in einem Gerät, das dem Thermostat seiner Regelzone folgt |

## Plant (Wasser)

| Nodes | Verwendung |
| --- | --- |
| Pump: Constant Speed, Variable Speed | Jeder Wasserkreis braucht eine Pumpe |
| Pumps in Parallel: Constant Speed, Variable Speed | Mehrere gleiche Pumpen als ein Node |
| Boiler, Water Heater | Kessel; *Water Heater* hat einen Speicher |
| Chiller, Electric | Kältemaschine. *Demand Water* führt zum Kreis des Kühlturms; ohne diese Verbindung ist sie luftgekühlt. |
| Cooling Tower: Single, Two, Variable Speed; Fluid Cooler: Dry, Evaporative | Kühltürme und Rückkühler, geben Wärme ins Freie ab |
| Heat Pump: Plant Heating, Plant Cooling | Mit Luft als Quelle oder mit Wasser, wenn *Demand Water* verbunden ist |
| Heat Pump: Water to Water Heating, Cooling | Zwischen zwei Wasserkreisen |
| Heat Exchanger, Water | Zwischen zwei Wasserkreisen |
| Ground Heat Exchanger, Vertical | Erdwärmesonden |
| District Heating, District Cooling | Fernwärme, Fernkälte |
| Water Use | Zapfstellen und Duschen, auf der Verbraucherseite eines Trinkwarmwasserkreises |
| Bypass Pipe | Ein Zweig ohne Gerät |

## Air Terminals (Luftauslässe)

Sie bringen die Luft eines Luftkreises in die Räume. Verbinden Sie ihren Ausgang *Air* mit *Demand* und die Räume mit *Zones*.

| Nodes | Verwendung |
| --- | --- |
| Air Terminal: Constant Volume, Constant Volume Reheat | Immer derselbe Luftstrom |
| Air Terminal: VAV, VAV Reheat, VAV Heat and Cool, VAV Heat and Cool Reheat | Der Luftstrom folgt der Last |
| Air Terminal: Parallel Fan Powered, Series Fan Powered | Mit eigenem Ventilator |
| Chilled Beam | Kühlbalken mit einem Kühlregister für Wasser |
| Air Terminal: Dual Duct VAV, Constant Volume, Outdoor Air | Für einen Luftkreis mit *Two Ducts* |
| Supply Plenum, Return Plenum | Ein Hohlraum über der Decke oder unter dem Boden, durch den die Luft strömt. Er ist eine eigene thermische Zone. |

## Zones (Zonen)

Geräte in den Räumen. Die meisten arbeiten ohne Luftkreis.

| Nodes | Verwendung |
| --- | --- |
| Thermal Zones | [Die Räume](editor.md#thermal-zones) |
| Fan Coil, Four Pipe | Gebläsekonvektor mit Heiz- und Kühlregister für Wasser |
| Baseboard: Water, Electric, Radiant Water, Radiant Electric | Heizkörper. Die mit Wasser haben einen eigenen Node *Heating Coil*. |
| Unit Heater; Radiant Heater, High Temperature | Lufterhitzer und Dunkelstrahler für Hallen |
| Packaged Terminal AC, Packaged Terminal Heat Pump | Kompakte Geräte in der Außenwand |
| Water Source Heat Pump | An einem Wasserkreis |
| VRF Outdoor Unit, VRF Indoor Unit | Die Verbindung *Refrigerant* führt vom Außengerät zu allen seinen Innengeräten |
| Radiant Surfaces: Variable Flow, Constant Flow, Electric | [Beheizte und gekühlte Böden und Decken](#radiant-floors-and-ceilings) |
| Cooling Panel | Kühldeckenelement mit eigenem Node für das Kühlregister |
| Energy Recovery Ventilator, Unit Ventilator | Außenluft für einzelne Räume, mit oder ohne Wärmerückgewinnung |
| Zone Ventilation, Exhaust Fan, Dehumidifier | Lüftung einer Zone, Abluftventilator, Entfeuchter |

## Heiz- und Kühlflächen

Die Rohre oder Drähte sind Teil der Konstruktion. Stellen Sie im [Inspektor](../inspector/properties.md#heat-source)
*Wärmequelle nach Schicht* für die Konstruktion des Bodens oder der Decke ein. Ist es eine Konstruktion der Vorlage, werden
alle Böden beheizt, die sie verwenden.

Wählen Sie auf dem Node *Radiant Surfaces* Böden, Decken, beides oder alle Oberflächen der Zonen. Räume ohne eine solche
Konstruktion werden mit einer Warnung ausgelassen. Leere Sollwerte folgen dem Thermostat der Zone.
