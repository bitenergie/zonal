# IFC

!!! reference "Referenz"

    Panel
    :   Seitenleiste ‣ Zonal-Daten ‣ Skripte

    Ordner
    :   IFC

Skripte, die aus IFC Energiemodelldaten aufbauen. Sie gehören nicht zum SketchUp-Plug-in; die Verarbeitung der Raumbegrenzungen
folgt [BIMxBEM](https://github.com/CyrilWaechter/BIMxBEM).

!!! note "Hinweis"
    Die IFC-Skripte verwenden `ifcopenshell`, das Zonal nicht mitliefert: Installieren und aktivieren Sie das Add-on **Bonsai**.
    Sie lesen die IFC-Daten nur; die Datei und das Bonsai-Projekt werden nie verändert.

## Quelle

Alle IFC-Skripte teilen sich das Feld **IFC-Datei** unter der Skriptauswahl: eine `.ifc`- oder `.ifczip`-Datei auf dem Datenträger
(`.ifcXML` kann nicht gelesen werden). Lassen Sie es leer, um das in **Bonsai** geöffnete Projekt zu lesen.

IFC2X3, IFC4 und IFC4.3 werden unterstützt. Ein Grundstück, das mehr als 1 km vom Ursprung entfernt liegt (Landeskoordinaten), wird
zurück an den Ursprung verschoben und gemeldet.

## Welches Geometrieskript?

| Ihre Datei enthält | Verwenden |
| --- | --- |
| Raumbegrenzungen (am besten 2. Ebene) | **Space Boundaries** |
| `IfcSpace`-Objekte, keine Begrenzungen | **Spaces** |
| Nur Wände, Decken, Dächer, Fenster, ... | **Spaces from Building Elements** |

Führen Sie zuerst **Check Report** aus, um zu sehen, was zutrifft. Jedes der drei fügt der Szene eine neue Sammlung hinzu, führen Sie also nur eines aus.

## Typische Reihenfolge

1. **Check Report**
2. **Constructions** (speichert eine Vorlagendatei, die der Export liest)
3. Ein Geometrieskript
4. Nur nach **Spaces**: **Storeys, Zones and Site** und **Windows and Doors** (die anderen beiden Geometrieskripte
   erstellen Fenster und Türen bereits)
5. **OSM exportieren** wie gewohnt

Ohne die Constructions-Datei (oder eine andere Vorlage, die sie liefert) verweisen die Oberflächen auf Konstruktionen ohne
Schichten, und Türen mit einer solchen Konstruktion werden von EnergyPlus als Glastüren übersetzt. **Spaces** weist keine
Konstruktionen zu: Laden Sie eine Vorlage mit einem Standard-Konstruktionssatz.

## Skripte

| Skript | Was es tut | Wichtigste Variablen |
| --- | --- | --- |
| **Check Report** | Einen Markdown- oder CSV-Bericht schreiben: Schema, Einheiten, Georeferenzierung, Qualität der Raumbegrenzungen, fehlende Materialien und U-Werte. | Berichtsdatei |
| **Materials** | IFC-Materialien in OpenStudio-Materialien umwandeln, als Datei gespeichert. Der Export übernimmt nur Materialien, die eine Konstruktion verwendet, führen Sie dafür **Constructions** aus. | keine |
| **Constructions** | Schichtaufbauten und andere Materialdefinitionen in Konstruktionen umwandeln (plus *Reversed*-Varianten), Fenster nach U-Wert und eine Luftwand. Als **zusätzliche** Vorlage gespeichert; Ihre Hauptvorlage bleibt erhalten. | keine |
| **Space Boundaries** | Oberflächen aus den Raumbegrenzungen: Fenster und Türen, Angrenzungen, Erdkontakt, Vorhangfassaden, zusammengeführte geteilte Flächen. Eine abgehängte Decke wird über den Hohlraum hinweg mit der darüberliegenden Decke gepaart (beide Seiten erhalten die Konstruktion der Decke). Eine Innenbegrenzung ohne Gegenstück wird adiabat, wenn dahinter ein anderer Raum liegt, sonst außen. | Position der äußeren Oberflächen (Standard: Außenseite), der Innenwände (Standard: Mitte) und der Innendecken (Standard: Oberseite): Innenseite, Mitte, Kernmitte oder Außenseite |
| **Spaces** | Ein Raum pro `IfcSpace`-Volumenkörper mit zugeordneten Oberflächen. | Innenseiten / Wandmitte; maximale Wand- und Deckenlücke |
| **Spaces from Building Elements** | Räume als die von den Bauteilen umschlossene Luft finden. Undichtigkeiten und nicht aufgelöste Räume werden gemeldet und als Linien gezeigt. Bauteile an der Außenluft werden aufgelistet, und Wände, deren Eigenschaft IsExternal widerspricht, werden gemeldet. | Wandmitte / Innenflächen; Voxelgröße; Lückentoleranz; Suchbreite für Undichtigkeiten; minimales Raumvolumen und minimale Raumbreite; Einrastabstand für Ebenen; detaillierte Bauteile als Box; max. Voxel (Speichergrenze des Gitters, etwa 40 MB pro Million Voxel) |
| **Wall Centre Lines** | 2D-Planlinien der Wände je Stockwerk, an Ecken verbunden. Im Freien endende Linien werden geradlinig bis zur nächsten Linie verlängert (*Extend Open Ends up to*, 0 = aus), wodurch große offene Flächen geteilt werden. *Dissolve Parallel Lines within* vereinigt parallele, nahe beieinanderliegende Linien und entfernt so die dünnen Streifen, die bei schichtweise als einzelne Wände gezeichneten Wänden übrig bleiben (standardmäßig aus, probieren Sie 0.5 m). Stockwerke auf nahezu gleicher Höhe werden als ein Plan gezeichnet (*Group Storeys within*, 0 = aus). Raumflächen überlappen sich nicht: Ein Raumblock innerhalb eines anderen Raums wird durch zwei Linien mit seiner Umgebung verbunden. Mit *Create Room Faces* können die Räume in **Räume aus Plan erstellen** übernommen werden. | Außen: Innenseite, Mitte, Kernmitte, Außenseite, IFC-Achse. Innen: Mitte, Kernmitte, IFC-Achse, eine oder beide Seiten |
| **Storeys, Zones and Site** | Gebäudestockwerke, Thermische Zonen aus `IfcZone` / `IfcSpatialZone`, Nordachse und Standort für das Szenenmodell. | Was importiert wird |
| **Windows and Doors** | IFC-Fenster und -Türen zu den Oberflächen des Szenenmodells hinzufügen. | Fenster, Türen, nicht gefüllte Öffnungen, Fenstertyp, lose Geometrie |
| **Shading** | Verschattungsflächen aus Verschattungseinrichtungen, *Shade*-Begrenzungen und optional Proxys oder Nachbargeometrie. | Quellen; größte Fläche oder alle Flächen |

Mit *Loose Geometry* (standardmäßig ein) fügt **Windows and Doors** zusätzlich den gesamten Umriss jeder Öffnung, platziert oder
nicht, als `<Name> Loose` der Sammlung *Zonal - Loose Geometry* hinzu (wird nie exportiert). Bearbeiten Sie diese und verwenden Sie **Lose Geometrie projizieren**,
um Öffnungen von Hand festzulegen; entfernen Sie vorher die vom Skript erstellte Teiloberfläche, sonst entsteht sie doppelt.

*Kernmitte* ist die Mitte der tragenden Schicht (nach Schichtkategorie oder Priorität, sonst die dickste Schicht, die weder
Dämmung noch hinterlüftet ist).

## Beispiele

Die Bilder zeigen die Skripte vor und nach dem Ausführen an einem Bürogebäude mit 82 Räumen auf 5 Ebenen
(`AC20-Institute-Var-2.ifc` vom KIT, Institut für Automation und angewandte Informatik). Es hat keine
Verschattungseinrichtungen, daher verwendet *Shading* ein kleines Haus.

### Space Boundaries

<figure markdown="span">
  ![Die IFC-Wände, -Decken, -Fenster und -Türen.](../../img/scripts/ifc-boundaries-1.webp)
  <figcaption>Die IFC-Wände, -Decken, -Fenster und -Türen.</figcaption>
</figure>

<figure markdown="span">
  ![Oberflächen, Fenster und Türen aus den Raumbegrenzungen.](../../img/scripts/ifc-boundaries-2.webp)
  <figcaption>Oberflächen, Fenster und Türen aus den Raumbegrenzungen.</figcaption>
</figure>

### Spaces

<figure markdown="span">
  ![Die IFC-Bauteile.](../../img/scripts/ifc-spaces-1.webp)
  <figcaption>Die IFC-Bauteile.</figcaption>
</figure>

<figure markdown="span">
  ![Ein Raum pro IfcSpace, die oberen Geschosse ausgeblendet.](../../img/scripts/ifc-spaces-2.webp)
  <figcaption>Ein Raum pro <code>IfcSpace</code>, die oberen Geschosse ausgeblendet.</figcaption>
</figure>

### Spaces from Building Elements

<figure markdown="span">
  ![Die IFC-Bauteile.](../../img/scripts/ifc-elements-1.webp)
  <figcaption>Die IFC-Bauteile.</figcaption>
</figure>

<figure markdown="span">
  ![Die zwischen den Bauteilen gefundenen Räume mit Fenstern und Türen, die oberen Geschosse ausgeblendet.](../../img/scripts/ifc-elements-2.webp)
  <figcaption>Die zwischen den Bauteilen gefundenen Räume mit Fenstern und Türen, die oberen Geschosse ausgeblendet.</figcaption>
</figure>

### Wall Centre Lines

<figure markdown="span">
  ![Die IFC-Bauteile des Erdgeschosses von oben.](../../img/scripts/ifc-centre-lines-1.webp)
  <figcaption>Die IFC-Bauteile des Erdgeschosses von oben.</figcaption>
</figure>

<figure markdown="span">
  ![Die Planlinien der Erdgeschosswände (ausgewählt).](../../img/scripts/ifc-centre-lines-2.webp)
  <figcaption>Die Planlinien der Erdgeschosswände (ausgewählt).</figcaption>
</figure>

### Storeys, Zones and Site

<figure markdown="span">
  ![Räume ohne Gebäudestockwerk, nach Stockwerk gefärbt.](../../img/scripts/ifc-storeys-1.webp)
  <figcaption>Räume ohne Gebäudestockwerk, nach Stockwerk gefärbt.</figcaption>
</figure>

<figure markdown="span">
  ![Die Räume gehören zu den IFC-Geschossen.](../../img/scripts/ifc-storeys-2.webp)
  <figcaption>Die Räume gehören zu den IFC-Geschossen.</figcaption>
</figure>

### Windows and Doors

<figure markdown="span">
  ![Das mit Spaces erzeugte Modell.](../../img/scripts/ifc-windows-1.webp)
  <figcaption>Das mit <strong>Spaces</strong> erzeugte Modell.</figcaption>
</figure>

<figure markdown="span">
  ![Fenster und Türen sind hinzugefügt.](../../img/scripts/ifc-windows-2.webp)
  <figcaption>Fenster und Türen sind hinzugefügt.</figcaption>
</figure>

### Shading

<figure markdown="span">
  ![Das mit Spaces erzeugte Modell aus einer IFC-Datei mit Vordach.](../../img/scripts/ifc-shading-1.webp)
  <figcaption>Das mit <strong>Spaces</strong> erzeugte Modell aus einer IFC-Datei mit Vordach.</figcaption>
</figure>

<figure markdown="span">
  ![Das Vordach ist als Verschattungsfläche hinzugefügt.](../../img/scripts/ifc-shading-2.webp)
  <figcaption>Das Vordach ist als Verschattungsfläche hinzugefügt.</figcaption>
</figure>

## Das Ergebnis prüfen

IFC-Dateien unterscheiden sich stark in ihrer Qualität. Lesen Sie die Skriptmeldungen (*Warnungen anzeigen*): Sie nennen die Elemente, die
übersprungen, geraten oder durch Standardwerte ersetzt wurden. Viele Dateien enthalten keine thermischen Materialdaten, die U-Werte stammen dann aus den
genannten Standardwerten. Wo Wände unterschiedlicher Dicke aufeinandertreffen, können verschobene Begrenzungspositionen kleine Stufen hinterlassen. Bei
Dateien mit unvollständigen Begrenzungen oder Wänden können Räume offen, zusammengelegt oder nicht vorhanden sein.
