# Modellelemente ändern oder hinzufügen

!!! reference "Referenz"

    Panel
    :   Seitenleiste ‣ Zonal ‣ Skripte

    Ordner
    :   Alter or Add Model Elements

Das Modell bearbeiten: Zonen, Stockwerke, Fenster, Verschattung, Photovoltaik, Konstruktionen, Lasten.

Skriptnamen und ihre Variablen bleiben wie in der Oberfläche englisch.

## Add New Thermal Zone For Spaces With No Thermal Zone

Für jeden Raum ohne Zone eine neue Thermische Zone erstellen.

## Add Overhangs by Projection Factor

Den ausgewählten Fenstern (Teiloberflächen, Oberflächen oder Räumen) einen Dachüberstand hinzufügen.

Variablen
:   Projection Factor (Fraction) (0.5)<br>
    Offset (Fraction) (0)<br>
    Remove Existing Space Shading Groups (aus)

Hinweis
:   Wirkt auf die **Auswahl**

## Add Photovoltaics

Den ausgewählten Oberflächen und Verschattungsflächen einfache Photovoltaikgeneratoren hinzufügen.

Variablen
:   Choose Electric Load Center Distribution (Auswahl: *New Electric Load Center Distribution*)<br>
    Fraction of Surface Area with Active Solar Cells (1)<br>
    Fixed Cell Efficiency (0.2)

Hinweis
:   Wirkt auf die **Auswahl**

## Add Shading Controls

Verschattungssteuerungen aus einem Verschattungsmaterial und / oder einer Konstruktion für schaltbare Verglasung erstellen.

Variablen
:   Shading material (Auswahl: *None*, *New Blind*, *New DaylightRedirectionDevice*, *New Shade*)<br>
    Switchable construction (Auswahl: *None*)

## Assign Building Stories

Jedem Raum ohne Stockwerk das Stockwerk zuweisen, das zu seiner tiefsten Z-Koordinate passt.

## Change Shading Type

Die ausgewählten Verschattungsgruppen der obersten Ebene auf Grundstücks- oder Gebäudeverschattung setzen.

Variablen
:   Shading Type (Auswahl: Site, Building)

Hinweis
:   Wirkt auf die **Auswahl**

## Cleanup Origins

Den Ursprung der ausgewählten Räume (und ihrer Verschattungs- / Trennwandgruppen) auf das Minimum ihrer Umgrenzungsbox verschieben.

Hinweis
:   Wirkt auf die **Auswahl**

## Export Selected Spaces to a new External Model

Die ausgewählten Räume in eine neue .osm-Datei kopieren.

Variablen
:   Save Export Spaces As (Datei)

Hinweis
:   Wirkt auf die **Auswahl**, Modell unverändert

## Intersect Space Geometry

Die Oberflächen aller Räume, deren Umgrenzungsboxen sich überlappen, schneiden und zuordnen.

## Make Selected Surfaces Adiabatic and Assign a Construction

Die Randbedingung der ausgewählten Oberflächen auf Adiabatic setzen und optional eine Konstruktion zuweisen.

Variablen
:   Pick a Construction For Selected Surfaces (Optional) (Auswahl: &lt;none&gt;)

Hinweis
:   Wirkt auf die **Auswahl**

## Merge Spaces From External File

Die Räume einer anderen .osm ins Modell kopieren; Räume mit demselben Namen werden ersetzt.

Variablen
:   Select OSM File to Import Spaces From (Datei)

## Move Selected Surfaces to New Space

Einen Raum erstellen und die ausgewählten Oberflächen (mit ihren Teiloberflächen) hineinverschieben.

Hinweis
:   Wirkt auf die **Auswahl**

## Remove Hard Assigned Constructions

Die Konstruktion jeder Oberfläche und Teiloberfläche zurücksetzen, sodass die Standard-Konstruktionssätze gelten.

Hinweis
:   Fragt nach einer **Bestätigung**

## Remove Loads Directly Assigned to Spaces

Internal Mass, Personen, Beleuchtung, Geräte, Infiltration und Außenluft entfernen, die Räumen direkt zugewiesen sind.

Hinweis
:   Fragt nach einer **Bestätigung**

## Remove Orphan Photovoltaics

Photovoltaik ohne Oberfläche oder Verteilung entfernen, dazu leere Verteilungen und Wechselrichter.

## Remove Orphan SubSurfaces

Teiloberflächen ohne übergeordnete Oberfläche entfernen.

Hinweis
:   Fragt nach einer **Bestätigung**

## Remove Photovoltaics

Die Photovoltaik der ausgewählten Oberflächen entfernen, optional mit leeren Verteilungen und Wechselrichtern.

Variablen
:   Remove Empty Electric Load Center Distribution And Orphaned Inverters? (Auswahl: Yes, No)

Hinweis
:   Wirkt auf die **Auswahl**

## Remove Unused ThermalZones

Thermische Zonen ohne Räume oder Ausstattung entfernen.

Hinweis
:   Fragt nach einer **Bestätigung**

## Rename Thermal Zones Based On Space Names

Jede Thermische Zone nach ihrem ersten Raum (alphabetisch) benennen, bei mehreren zusätzlich mit ' - Plus'.

## Set Interior Partition Height Above Floor

Die Oberkante jeder Innentrennwand auf die angegebene Höhe verschieben.

Variablen
:   Height (m) (1.7)

## Set Shading Controls

Den ausgewählten Teiloberflächen eine Verschattungssteuerung zuweisen (oder sie entfernen).

Variablen
:   Set Shading Controls (Auswahl: &lt;No Shading Control&gt;)

Hinweis
:   Wirkt auf die **Auswahl**

## Set Window Property Frame and Divider

Den ausgewählten Teiloberflächen einen Fensterrahmen und eine Sprosse zuweisen (oder sie entfernen).

Variablen
:   Window Property Frame and Divider (Auswahl: &lt;None&gt;)

Hinweis
:   Wirkt auf die **Auswahl**

## Set Window to Wall Ratio

Den ausgewählten Außenwänden ein Fensterband hinzufügen.

Variablen
:   Window to Wall Ratio (Fraction) (0.4)<br>
    Offset (meters) (0.76)<br>
    Application Type (Auswahl: Above Floor, Below Ceiling)

Hinweis
:   Wirkt auf die **Auswahl**
