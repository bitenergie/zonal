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
Objekte. Er beginnt bei 0 °C: Stellen Sie seinen *Wert* im [Inspektor](../inspector/schedules.md) ein. Die Schaltfläche **-** entfernt den Zeitplan von
der Zone.
