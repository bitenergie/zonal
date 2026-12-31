# Spickzettel HLK-Komponenten

Welche Komponenten in einer [HLK-Anlage](manual/hvac/index.md) zusammenpassen und welche einander brauchen. Was die einzelnen Komponenten tun: [Komponenten](manual/hvac/components.md). Die Namen der Nodes sind die von OpenStudio und bleiben englisch.

<div class="zonal-hvac" markdown>

| Kennzeichen | Bedeutung |
| --- | --- |
| **Luft**{ .zh .zh-air } | Nur in Luftkreisen (hellblaue Anschlüsse) |
| **Wasser**{ .zh .zh-water } | Nur in Wasserkreisen (dunkelblaue Anschlüsse) |
| **Luft + Wasser**{ .zh .zh-both } | Verbindet einen Luftkreis oder die Luft eines Geräts mit einem Wasserkreis |
| **Ohne Kreis**{ .zh .zh-none } | Arbeitet allein im Raum, mit Strom, Gas oder Kältemittel |

</div>

## Was jede Anlage braucht

<div class="zonal-tree" markdown>

- **Luftkreis (Air Loop)**{ .zt .zt-air }
    - **Muss**{ .zt .zt-must }
        - Supply: ein **Ventilator** oder ein Unitary System mit Ventilator
        - Supply: ein **Sollwertregler** am Ende, außer ein Unitary System folgt einem Thermostat
        - Demand: mindestens ein **Luftauslass**, verbunden mit *Thermal Zones*
    - **Kann**{ .zt .zt-can }
        - Supply: Outdoor Air System, Register, Verdunstungskühler, Befeuchter, Unitary System
        - Demand: Supply Plenum und Return Plenum
        - Controls: Night Cycle, Optimum Start, Night Ventilation, Verfügbarkeit nach Zeitplan oder Temperatur
- **Wasserkreis (Plant Loop)**{ .zt .zt-water }
    - **Muss**{ .zt .zt-must }
        - Eine **Pumpe**, meist am Anfang der Versorgungsseite
        - Supply: ein **Wärme- oder Kälteerzeuger**, etwa ein Kessel oder eine Kältemaschine
        - Supply: ein **Sollwertregler** am Ende
        - Demand: mindestens ein **Verbraucher**, etwa ein Wasserregister
    - **Kann**{ .zt .zt-can }
        - Parallele Zweige, zusammengeführt mit einem **Mixer**
        - Bypass Pipe
        - Controls: Betrieb nach Last oder Wetter, Verfügbarkeit nach Zeitplan oder Temperatur
- **Thermische Zone**{ .zt .zt-zone }
    - **Muss**{ .zt .zt-must } ein **Thermostat** haben, und *Ideal Air Loads* muss ausgeschaltet sein
    - **Kann**{ .zt .zt-can } Luft aus **einem** Luftkreis bekommen und zusätzlich andere Geräte im Raum haben, etwa Heizkörper

</div>

EnergyPlus braucht außerdem [Auslegungstage](manual/hvac/check-export.md#design-days), um die Anlagen zu dimensionieren.

## Luft oder Wasser

● gehört hierhin · ○ kann auch hier sein

<div class="zonal-hvac zonal-hvac--places" markdown>

| Komponente | Medium | Air Loop: Supply | Außenluftstrom | Air Loop: Demand | Plant Loop: Supply | Plant Loop: Demand | Raum | In einem Gerät |
| --- | --- | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| Outdoor Air System | **Luft**{ .zh .zh-air } | ● | | | | | | |
| Fan: Constant Volume, Variable Volume, System Model | **Luft**{ .zh .zh-air } | ● | ○ | | | | | ○ |
| Fan, On Off | **Luft**{ .zh .zh-air } | | | | | | | ● |
| Register (Coils): Electric, Gas, DX | **Luft**{ .zh .zh-air } | ● | ○ | | | | | ○ |
| Register (Coils): Water, Water Source Heat Pump | **Luft + Wasser**{ .zh .zh-both } | ● | ○ | | | ● | | ○ |
| Heat Recovery | **Luft**{ .zh .zh-air } | | ● | | | | | ○ |
| Evaporative Cooler | **Luft**{ .zh .zh-air } | ● | ○ | | | | | |
| Humidifier | **Luft**{ .zh .zh-air } | ● | | | | | | |
| Unitary Systems | **Luft**{ .zh .zh-air } | ● | | | | | | |
| Luftauslässe (Air Terminals) | **Luft**{ .zh .zh-air } | | | ● | | | ● | |
| Chilled Beam | **Luft + Wasser**{ .zh .zh-both } | | | ● | | ● | ● | |
| Supply Plenum, Return Plenum | **Luft**{ .zh .zh-air } | | | ● | | | ● | |
| Pumpen, Bypass Pipe | **Wasser**{ .zh .zh-water } | | | | ● | ○ | | |
| Boiler, District Heating, District Cooling | **Wasser**{ .zh .zh-water } | | | | ● | | | |
| Kühltürme, Rückkühler, Ground Heat Exchanger | **Wasser**{ .zh .zh-water } | | | | ● | | | |
| Chiller, Heat Pump Plant Heating / Cooling, Water Heater | **Wasser**{ .zh .zh-water } | | | | ● | ○ | | |
| Heat Pump Water to Water, Heat Exchanger Water | **Wasser**{ .zh .zh-water } | | | | ● | ● | | |
| Water Use | **Wasser**{ .zh .zh-water } | | | | | ● | | |
| Baseboard (Water, Radiant Water), Cooling Panel, Radiant Surfaces (Variable, Constant Flow) | **Wasser**{ .zh .zh-water } | | | | | ● | ● | |
| Fan Coil, Water Source Heat Pump | **Luft + Wasser**{ .zh .zh-both } | | | | | ● | ● | |
| Packaged Terminal AC / Heat Pump, Unit Heater, Unit Ventilator | **Ohne Kreis**{ .zh .zh-none } | | | | | ○ | ● | |
| VRF Outdoor Unit | **Ohne Kreis**{ .zh .zh-none } | | | | | ○ | | |
| VRF Indoor Unit | **Ohne Kreis**{ .zh .zh-none } | | | | | | ● | |
| Baseboard (Electric, Radiant Electric), Radiant Surfaces Electric, Radiant Heater | **Ohne Kreis**{ .zh .zh-none } | | | | | | ● | |
| Energy Recovery Ventilator, Zone Ventilation, Exhaust Fan, Dehumidifier | **Ohne Kreis**{ .zh .zh-none } | | | | | | ● | |

</div>

Eine Komponente mit zwei ● muss an beiden Stellen verbunden sein. Ein Wasserregister zum Beispiel liegt im Luftstrom, und sein Wasserausgang führt zu *Demand* eines Wasserkreises. Ist es in ein Gerät eingebaut, bleibt nur der Wasserausgang zu verbinden. Mit einem Wasserregister brauchen auch Unitary Systems und Luftauslässe einen Wasserkreis.

## Air (Luft)

<div class="zonal-hvac" markdown>

| Komponente | Braucht | Kann kombiniert werden mit |
| --- | --- | --- |
| Outdoor Air System | | Heat Recovery, Ventilatoren und Register an *Outdoor Air* und *Relief Air* |
| Heat Recovery | **Beide** Eingänge *Outdoor Air* und *Relief Air* des Outdoor Air System; oder einen Energy Recovery Ventilator | |
| Fan, On Off | Ein Gerät, in das er eingebaut ist | |
| Coil: Water | Wasserkreis mit Heiz- oder Kaltwasser | |
| Coil: Water Source Heat Pump | Wasserkreis, der Wärme liefert und aufnimmt | Kessel und Kühlturm oder Erdwärmesonden in diesem Kreis |
| Coil: Electric, Gas, DX | | Jeder Ventilator |
| Humidifier | *Setpoint, Minimum Humidity* direkt dahinter; einen Hygrostat in einer Zone des Kreises | |
| Unitary System | Mindestens ein Register; eine Regelzone, wenn der Kreis mehrere Zonen versorgt | Ventilator, zweites Register, Zusatzheizung |
| Unitary Heat Pump | Eine Regelzone, wenn der Kreis mehrere Zonen versorgt | Zusatzheizung mit Gas statt Strom |
| Unitary VAV with Bypass | | Luftauslässe *VAV Heat and Cool* |

</div>

Unitary Systems funktionieren nicht in einem Luftkreis mit *Two Ducts*.

## Plant (Wasser)

<div class="zonal-hvac" markdown>

| Komponente | Loop Type | Braucht | Kann kombiniert werden mit |
| --- | --- | --- | --- |
| Boiler, District Heating | Heating | | Weiteren Wärmeerzeugern parallel |
| Water Heater | Heating | | Water Use; einem zweiten Kreis an *Demand Water*, der den Speicher heizt |
| Chiller, Electric | Cooling | | Kreis mit Kühlturm an *Demand Water*; ohne ihn luftgekühlt |
| District Cooling | Cooling | | Kältemaschinen parallel |
| Heat Pump: Plant Heating | Heating | | Quellenkreis an *Demand Water*; ohne ihn ist Luft die Quelle |
| Heat Pump: Plant Cooling | Cooling | | Kreis an *Demand Water*, der die Wärme aufnimmt; ohne ihn Luft |
| Heat Pump: Water to Water Heating | Heating | **Zweiten Kreis** an *Demand Water* | Erdwärmesonden in diesem Kreis |
| Heat Pump: Water to Water Cooling | Cooling | **Zweiten Kreis** an *Demand Water* | Erdwärmesonden in diesem Kreis |
| Heat Exchanger, Water | beliebig | **Zweiten Kreis** an *Demand Water* | |
| Cooling Tower, Fluid Cooler | Condenser | | Kältemaschine oder Wärmepumpe auf der Verbraucherseite |
| Ground Heat Exchanger | beliebig | | Wärmepumpen auf der Verbraucherseite. Bei parallelen Zweigen gehört der Sollwert hinter den *Mixer*. |
| Water Use | Heating | | Water Heater auf der Versorgungsseite |

</div>

Der Loop Type muss zu **einer** der Komponenten auf der Versorgungsseite passen. Ein Kreis für Wärmepumpen mit Kessel und Kühlturm kann beide Typen haben.

## Air Terminals (Luftauslässe)

Alle brauchen einen Luftkreis und *Thermal Zones*.

<div class="zonal-hvac" markdown>

| Luftauslass | Luftkreis | Braucht | Kann kombiniert werden mit |
| --- | --- | --- | --- |
| Constant Volume; VAV; VAV Heat and Cool | Ein Kanal | | Plenums |
| Constant Volume Reheat; VAV Reheat; VAV Heat and Cool Reheat | Ein Kanal | Ein Nachheizregister: Water (mit Heizwasserkreis), Electric oder Gas | Plenums |
| Parallel, Series Fan Powered | Ein Kanal | | Nachheizregister: Electric (Standard), Water oder Gas; Plenums |
| Chilled Beam | Ein Kanal | *Cooling Coil, Chilled Beam* an einem Kaltwasserkreis | Heizkörpern zum Heizen; Plenums |
| Dual Duct VAV, Constant Volume, Outdoor Air | *Two Ducts* | Einen Sollwert am Ende **jedes** Kanals; einen Ventilator vor der Teilung oder in jedem Kanal | Outdoor Air System vor der Teilung; Return Plenum |
| Supply Plenum | Ein Kanal | Eine eigene thermische Zone ohne Geräte | |
| Return Plenum | Ein oder zwei Kanäle | Eine eigene thermische Zone ohne Geräte | |

</div>

## Zones (Zonen)

Alle außer der VRF Outdoor Unit brauchen *Thermal Zones*. Keines braucht einen Luftkreis.

<div class="zonal-hvac" markdown>

| Gerät | Braucht | Kann kombiniert werden mit |
| --- | --- | --- |
| Baseboard: Water, Radiant Water | Sein eigenes *Heating Coil* an einem Heizwasserkreis | |
| Cooling Panel | *Cooling Coil, Panel* an einem Kaltwasserkreis | |
| Fan Coil, Four Pipe | *Cooling Coil, Water* an einem Kaltwasserkreis; ein Heizregister: Water (Heizwasserkreis) oder Electric | |
| Water Source Heat Pump | Heiz- **und** Kühlregister *Water Source Heat Pump*, beide an einem Wasserkreis | Zusatzheizung |
| Radiant Surfaces: Variable, Constant Flow | Eine Konstruktion mit [Wärmequelle](manual/inspector/properties.md#heat-source); ein Heiz- **oder** Kühlregister derselben Art an einem Wasserkreis | Beiden Registern |
| Radiant Surfaces, Electric | Eine Konstruktion mit Wärmequelle | |
| VRF Outdoor Unit | Mindestens eine VRF Indoor Unit (*Refrigerant*) | Wasserkreis; ohne ihn luftgekühlt |
| VRF Indoor Unit | Eine VRF Outdoor Unit (*Refrigerant*) | Zusatzheizung: Electric oder Gas |
| Radiant Heater, High Temperature | Einen Zeitplan für den Heizsollwert | |
| Dehumidifier | Einen Hygrostat in der Zone | |
| Packaged Terminal AC / Heat Pump, Unit Heater | | Wasserregister an einem Heizwasserkreis |
| Unit Ventilator | | Heiz- und Kühlregister |
| Energy Recovery Ventilator; Zone Ventilation; Exhaust Fan; Baseboard: Electric, Radiant Electric | | |

</div>

## Ventilatoren und Register in Geräten

**Fett** ist, was das Gerät bekommt, wenn Sie nichts verbinden. Mit * markierte Teile sind optional: Ohne Verbindung hat das Gerät keines.

<div class="zonal-hvac" markdown>

| Gerät | Ventilator | Heiz- oder Nachheizregister | Kühlregister | Zusatzheizung |
| --- | --- | --- | --- | --- |
| Unitary System | Constant Volume, Variable Volume, On Off, System Model \* | Water, Electric, Gas, DX, HP \* | Water, DX, DX Two Speed, HP \* | Water, Electric, Gas \* |
| Unitary Heat Pump | Constant Volume, **On Off** | **DX** | **DX** | **Electric**, Gas |
| Unitary VAV with Bypass | **Constant Volume**, On Off, System Model | Water, Electric, **Gas**, DX, VRF | **DX** | – |
| Air Terminal, VAV Reheat | – | **Water**, Electric, Gas | – | – |
| Air Terminal, Parallel Fan Powered | **Constant Volume**, System Model | Water, **Electric**, Gas | – | – |
| Air Terminal, Constant Volume Reheat | – | **Water**, Electric, Gas | – | – |
| Air Terminal, Series Fan Powered | **Constant Volume**, System Model | Water, **Electric**, Gas | – | – |
| Air Terminal, VAV Heat and Cool Reheat | – | **Water**, Electric, Gas | – | – |
| Fan Coil, Four Pipe | **On Off**, System Model | **Water**, Electric | **Water** | – |
| Packaged Terminal AC | Constant Volume, **On Off**, System Model | Water, **Electric**, Gas | **DX** | – |
| Packaged Terminal Heat Pump | Constant Volume, **On Off**, System Model | **DX** | **DX** | Water, **Electric**, Gas |
| Unit Heater | **Constant Volume**, Variable Volume, On Off, System Model | Water, **Electric**, Gas | – | – |
| Water Source Heat Pump | **On Off**, System Model | **HP** | **HP** | Water, **Electric**, Gas |
| VRF Indoor Unit | Constant Volume, **On Off**, System Model | **VRF** | **VRF** | Electric, Gas \* |
| Energy Recovery Ventilator | **On Off**, System Model | – | – | – |
| Unit Ventilator | **Constant Volume**, Variable Volume, On Off, System Model | Water, Electric, Gas \* | Water \* | – |

</div>

*HP* = *Water Source Heat Pump*, *DX* = *DX Single Speed*. Ein Standardteil mit Wasser müssen Sie trotzdem verbinden, denn es braucht einen Wasserkreis.

## Sollwerte und Betrieb

<div class="zonal-hvac" markdown>

| Node | Medium | Hinweis |
| --- | --- | --- |
| Setpoint: Scheduled, Outdoor Air Reset, Follow Outdoor Air, Follow Ground, Scheduled High and Low | **Luft**{ .zh .zh-air } oder **Wasser**{ .zh .zh-water } | *Scheduled High and Low* braucht beide Zeitpläne |
| Setpoint: Warmest Zone, Coldest Zone, Average Cooling, Average Heating | **Luft**{ .zh .zh-air } | Für Kreise mit mehreren Zonen |
| Setpoint: Single Zone Reheat, Cooling, Heating | **Luft**{ .zh .zh-air } | Folgt einer Regelzone des Kreises |
| Setpoint, Mixed Air | **Luft**{ .zh .zh-air } | Zwischen den Komponenten, nie am Ende. Braucht einen anderen Sollwert am Ende. |
| Setpoint: Minimum, Maximum Humidity | **Luft**{ .zh .zh-air } | Braucht einen Hygrostat in einer Zone des Kreises |
| Night Cycle, Optimum Start, Night Ventilation | **Luft**{ .zh .zh-air } | Nur ein Night Cycle pro Kreis |
| Availability: Scheduled, On, Off; Turn On / Off at High / Low Temperature | **Luft**{ .zh .zh-air } oder **Wasser**{ .zh .zh-water } | |
| Operation by Heating Load, Cooling Load | **Wasser**{ .zh .zh-water } | Je einer pro Kreis. Jede Komponente muss in einem Bereich stehen. |
| Operation by Outdoor Dry-Bulb, Wet-Bulb, Dewpoint, Humidity | **Wasser**{ .zh .zh-water } | Nur einer der vier pro Kreis. Jede Komponente muss in einem Bereich stehen. |

</div>

## Häufige Kombinationen

<div class="zonal-hvac" markdown>

| Anlage | In den Räumen | Luftkreis | Wasserkreise |
| --- | --- | --- | --- |
| Heizkörper | Baseboard, Water | | Heizwasser: Pumpe, Kessel |
| Fußbodenheizung | Radiant Surfaces, Variable Flow | | Heizwasser: Pumpe, Kessel oder Wärmepumpe |
| Lüftung mit Heizkörpern | Air Terminal, Constant Volume; Baseboard, Water | Outdoor Air System mit Heat Recovery, Heizregister, Ventilator | Heizwasser |
| VAV mit Nachheizung | Air Terminal, VAV Reheat | Outdoor Air System, Kühlregister, Fan Variable Volume | Heizwasser, Kaltwasser, Kühlwasser |
| Gebläsekonvektoren mit Frischluft | Fan Coil; Air Terminal, Constant Volume | Outdoor Air System mit Heat Recovery, Register, Ventilator | Heizwasser, Kaltwasser, Kühlwasser |
| VRF | VRF Indoor Unit | | Keine; VRF Outdoor Unit |
| Erdwärmepumpen | Water Source Heat Pump | | Ein Kreis: Pumpe, Ground Heat Exchanger |

</div>

[Fertige Anlage](manual/hvac/editor.md#ready-made-systems) fügt viele davon komplett ein. *Anlage prüfen* listet auf, [was fehlt](manual/hvac/check-export.md#check-system).
