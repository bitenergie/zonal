# Modellelemente ändern oder hinzufügen

!!! reference "Referenz"

    Panel
    :   Seitenleiste ‣ Zonal-Daten ‣ Skripte

    Ordner
    :   Alter or Add Model Elements

Das Modell bearbeiten: Zonen, Stockwerke, Fenster, Verschattung, Photovoltaik, Konstruktionen, Lasten.

Skriptnamen und ihre Variablen bleiben wie in der Oberfläche englisch.

Die Bilder zeigen die Skripte vor und nach dem Ausführen an einem kleinen Beispielmodell.

## Add New Thermal Zone For Spaces With No Thermal Zone

Für jeden Raum ohne Zone eine neue Thermische Zone erstellen.

<figure markdown="span">
  ![Drei Räume ohne Thermische Zone, nach Thermischer Zone gefärbt.](../../img/scripts/add-zones-1.webp)
  <figcaption>Drei Räume ohne Thermische Zone, nach Thermischer Zone gefärbt.</figcaption>
</figure>

<figure markdown="span">
  ![Jeder Raum hat eine eigene Zone.](../../img/scripts/add-zones-2.webp)
  <figcaption>Jeder Raum hat eine eigene Zone.</figcaption>
</figure>

## Add Overhangs by Projection Factor

Den ausgewählten Fenstern (Teiloberflächen, Oberflächen oder Räumen) einen Dachüberstand hinzufügen.

Variablen
:   Projection Factor (Fraction) (0.5)<br>
    Offset (Fraction) (0)<br>
    Remove Existing Space Shading Groups (aus)

Hinweis
:   Wirkt auf die **Auswahl**

<figure markdown="span">
  ![Zwei ausgewählte Fenster.](../../img/scripts/overhangs-1.webp)
  <figcaption>Zwei ausgewählte Fenster.</figcaption>
</figure>

<figure markdown="span">
  ![Ein Dachüberstand über jedem Fenster.](../../img/scripts/overhangs-2.webp)
  <figcaption>Ein Dachüberstand über jedem Fenster.</figcaption>
</figure>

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

<figure markdown="span">
  ![Drei Geschosse ohne Gebäudestockwerke, nach Stockwerk gefärbt.](../../img/scripts/building-stories-1.webp)
  <figcaption>Drei Geschosse ohne Gebäudestockwerke, nach Stockwerk gefärbt.</figcaption>
</figure>

<figure markdown="span">
  ![Ein Stockwerk je Geschosshöhe.](../../img/scripts/building-stories-2.webp)
  <figcaption>Ein Stockwerk je Geschosshöhe.</figcaption>
</figure>

## Change Shading Type

Die ausgewählten Verschattungsgruppen der obersten Ebene auf Grundstücks- oder Gebäudeverschattung setzen.

Variablen
:   Shading Type (Auswahl: Site, Building)

Hinweis
:   Wirkt auf die **Auswahl**

<figure markdown="span">
  ![Ein ausgewähltes Vordach als Gebäudeverschattung (siehe Legende).](../../img/scripts/shading-type-1.webp)
  <figcaption>Ein ausgewähltes Vordach als Gebäudeverschattung (siehe Legende).</figcaption>
</figure>

<figure markdown="span">
  ![Das Vordach ist eine Grundstücksverschattung.](../../img/scripts/shading-type-2.webp)
  <figcaption>Das Vordach ist eine Grundstücksverschattung.</figcaption>
</figure>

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

<figure markdown="span">
  ![Zwei von drei Räumen sind ausgewählt.](../../img/scripts/export-spaces-1.webp)
  <figcaption>Zwei von drei Räumen sind ausgewählt.</figcaption>
</figure>

<figure markdown="span">
  ![Die exportierte Datei, in eine leere Szene importiert.](../../img/scripts/export-spaces-2.webp)
  <figcaption>Die exportierte Datei, in eine leere Szene importiert.</figcaption>
</figure>

## Intersect Space Geometry

Die Oberflächen aller Räume, deren Umgrenzungsboxen sich überlappen, schneiden und zuordnen.

<figure markdown="span">
  ![Zwei Räume teilen ein Stück Wand, beide Seiten gelten als außen.](../../img/scripts/intersect-space-1.webp)
  <figcaption>Zwei Räume teilen ein Stück Wand, beide Seiten gelten als außen.</figcaption>
</figure>

<figure markdown="span">
  ![Das gemeinsame Stück ist abgetrennt und zugeordnet.](../../img/scripts/intersect-space-2.webp)
  <figcaption>Das gemeinsame Stück ist abgetrennt und zugeordnet.</figcaption>
</figure>

## Make Selected Surfaces Adiabatic and Assign a Construction

Die Randbedingung der ausgewählten Oberflächen auf Adiabatic setzen und optional eine Konstruktion zuweisen.

Variablen
:   Pick a Construction For Selected Surfaces (Optional) (Auswahl: &lt;none&gt;)

Hinweis
:   Wirkt auf die **Auswahl**

<figure markdown="span">
  ![Zwei ausgewählte Außenwände, nach Randbedingung gefärbt.](../../img/scripts/adiabatic-1.webp)
  <figcaption>Zwei ausgewählte Außenwände, nach Randbedingung gefärbt.</figcaption>
</figure>

<figure markdown="span">
  ![Beide Wände sind adiabat.](../../img/scripts/adiabatic-2.webp)
  <figcaption>Beide Wände sind adiabat.</figcaption>
</figure>

## Merge Spaces From External File

Die Räume einer anderen .osm ins Modell kopieren; Räume mit demselben Namen werden ersetzt.

Variablen
:   Select OSM File to Import Spaces From (Datei)

<figure markdown="span">
  ![Ein Modell mit einem Raum.](../../img/scripts/merge-spaces-1.webp)
  <figcaption>Ein Modell mit einem Raum.</figcaption>
</figure>

<figure markdown="span">
  ![Die beiden Räume der Datei sind hinzugefügt.](../../img/scripts/merge-spaces-2.webp)
  <figcaption>Die beiden Räume der Datei sind hinzugefügt.</figcaption>
</figure>

## Move Selected Surfaces to New Space

Einen Raum erstellen und die ausgewählten Oberflächen (mit ihren Teiloberflächen) hineinverschieben.

Hinweis
:   Wirkt auf die **Auswahl**

<figure markdown="span">
  ![Ein Raum in einer Thermischen Zone; die Oberflächen der rechten Hälfte sind ausgewählt.](../../img/scripts/new-space-1.webp)
  <figcaption>Ein Raum in einer Thermischen Zone; die Oberflächen der rechten Hälfte sind ausgewählt.</figcaption>
</figure>

<figure markdown="span">
  ![Die ausgewählten Oberflächen bilden einen neuen Raum, noch ohne Thermische Zone.](../../img/scripts/new-space-2.webp)
  <figcaption>Die ausgewählten Oberflächen bilden einen neuen Raum, noch ohne Thermische Zone.</figcaption>
</figure>

## Remove Hard Assigned Constructions

Die Konstruktion jeder Oberfläche und Teiloberfläche zurücksetzen, sodass die Standard-Konstruktionssätze gelten.

Hinweis
:   Fragt nach einer **Bestätigung**

<figure markdown="span">
  ![Zwei Wände mit fest zugewiesenen Konstruktionen, nach Konstruktion gefärbt.](../../img/scripts/hard-constructions-1.webp)
  <figcaption>Zwei Wände mit fest zugewiesenen Konstruktionen, nach Konstruktion gefärbt.</figcaption>
</figure>

<figure markdown="span">
  ![Beide Wände verwenden wieder die Standardkonstruktionen.](../../img/scripts/hard-constructions-2.webp)
  <figcaption>Beide Wände verwenden wieder die Standardkonstruktionen.</figcaption>
</figure>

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

<figure markdown="span">
  ![Zonen mit den Namen Zone 1 bis Zone 3 (siehe Legende).](../../img/scripts/rename-zones-1.webp)
  <figcaption>Zonen mit den Namen <code>Zone 1</code> bis <code>Zone 3</code> (siehe Legende).</figcaption>
</figure>

<figure markdown="span">
  ![Jede Zone heißt nach ihrem Raum.](../../img/scripts/rename-zones-2.webp)
  <figcaption>Jede Zone heißt nach ihrem Raum.</figcaption>
</figure>

## Set Interior Partition Height Above Floor

Die Oberkante jeder Innentrennwand auf die angegebene Höhe verschieben.

Variablen
:   Height (m) (1.7)

<figure markdown="span">
  ![Eine niedrige Innentrennwand.](../../img/scripts/partition-height-1.webp)
  <figcaption>Eine niedrige Innentrennwand.</figcaption>
</figure>

<figure markdown="span">
  ![Die Trennwand ist 2.2 m hoch.](../../img/scripts/partition-height-2.webp)
  <figcaption>Die Trennwand ist 2.2 m hoch.</figcaption>
</figure>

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

<figure markdown="span">
  ![Zwei ausgewählte Außenwände.](../../img/scripts/window-ratio-1.webp)
  <figcaption>Zwei ausgewählte Außenwände.</figcaption>
</figure>

<figure markdown="span">
  ![Ein Fensterband in jeder Wand.](../../img/scripts/window-ratio-2.webp)
  <figcaption>Ein Fensterband in jeder Wand.</figcaption>
</figure>
