# Thermische Zone

!!! reference "Referenz"

    Panel
    :   Seitenleiste ‣ Zonal ‣ Eigenschaften ‣ Thermische Zone

HLK-Einstellungen der Zone, zu der der Raum des Objekts gehört. Setzen Sie zuerst eine [Thermische Zone](space.md). Die Werte gehören
zur Zone, alle ihre Räume teilen sie also.

Ideale Luftlasten
:   Der Zone ein Ideal-Air-Loads-System geben. Ausschalten, wenn die Zone eine echte [HLK-Anlage](../hvac/index.md) bekommt.

Heizsollwert-Zeitplan, Kühlsollwert-Zeitplan
:   Thermostat-Zeitpläne. HLK-Anlagen laufen nur in Zonen, die einen haben.

Befeuchtungssollwert-Zeitplan, Entfeuchtungssollwert-Zeitplan
:   Hygrostat-Zeitpläne.

Die Schaltfläche **+** erstellt einen konstanten Zeitplan und verwendet ihn als Sollwert, für die Zonen aller ausgewählten
Objekte. Er beginnt mit 20 °C zum Heizen, 26 °C zum Kühlen, 30 % zum Befeuchten und 60 % zum Entfeuchten; seinen *Wert*
ändern Sie im [Inspektor](../inspector/schedules.md). Die Schaltfläche **-** entfernt den Zeitplan von
der Zone.
