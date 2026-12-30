# Einstellungen

!!! reference "Referenz"

    Editor
    :   Preferences

    Menü
    :   Edit ‣ Preferences ‣ Add-ons ‣ Zonal

<figure markdown="span">
  ![Die Zonal-Einstellungen im Tab Add-ons](../img/panel-settings.png){ width="700" }
  <figcaption>Die Zonal-Einstellungen unter Add-ons.</figcaption>
</figure>

## Allgemein

OpenStudio-Installation
:   Nur nötig, wenn die Erweiterung ohne das mitgelieferte Wheel installiert wurde: ein OpenStudio-Ordner (mit
    `Python/openstudio.py` und `bin/`), dessen Python-Version zu der von Blender passt.

OpenStudio Application
:   Die ausführbare `OpenStudioApp`-Datei, die [In OpenStudioApplication öffnen](file.md#tools) verwendet. Die
    OpenStudio-CLI daneben führt die [Maßnahmen](scripts/measures.md) aus.

Einheitensystem
:   *SI* oder *IP* als Anzeigeeinheiten der aktuellen Szene. Exportierte Modelle sind immer in SI.

Warnungen nach Export / Import anzeigen
:   Die ersten Übersetzungswarnungen in der Statusleiste melden.

In der Statusleiste angezeigte Warnungen
:   Wie viele Warnungen dort gemeldet werden.

Nach dem Speichern Export anbieten
:   Nach jedem Speichern den Dialog [Modell exportieren?](file.md#export-after-saving) öffnen. Standardmäßig aus.

Neue Thermische Zone für jeden neuen Raum
:   Jeder Raum erhält eine gleichnamige Thermische Zone: Standard von *Räume aus Plan erstellen*, beim Export angewendet auf
    Räume ohne Zone.

Weit entfernte Importe zentrieren
:   Ein importiertes Modell zum Ursprung verschieben, wenn sein Mittelpunkt im Grundriss mehr als 1000 m entfernt ist, da
    Blender weit vom Ursprung an Genauigkeit verliert. Höhen bleiben erhalten, der Versatz wird als Warnung gemeldet.
    Ausschalten, um die Koordinaten der Datei zu behalten, etwa beim Import mehrerer Dateien eines Standorts.

Darstellungsmodus automatisch aktualisieren
:   Den Viewport nach jeder Änderung neu einfärben, solange ein [Darstellungsmodus](rendering.md) aktiv ist. Bei sehr großen Szenen ausschalten.

OpenStudio-Skripte deaktivieren
:   Das Panel [Skripte](scripts/index.md) deaktivieren.

## Panels der Seitenleiste { #sidebar-panels }

Zwei Listen, eine pro Tab der Seitenleiste: **Zonal** und **Zonal-Daten**. Schalten Sie die Panels ein, die ein Tab zeigen
soll; ein Panel kann in beiden Tabs oder in keinem stehen, und ein Tab ohne Panels verschwindet.

| Tab | Panels im Standard |
| --- | --- |
| Zonal | Eigenschaften, Mesh-Werkzeuge, Modellierung, OpenStudio-Inspektor, HLK-Anlagen |
| Zonal-Daten | Vorlage & Bibliothek, Oberflächensuche, Ergebnisse, Skripte (mit Maßnahmen) |

*Darstellung* steht in keinem Tab, da die [Darstellungsmodi](rendering.md) auch im Viewport-Shading-Popover sind.

## Maßnahmen

Maßnahmenordner
:   Zusätzlicher Ordner mit [Maßnahmen](scripts/measures.md#finding-measures).

Vor Maßnahmen sichern
:   Eine Kopie der `.blend` speichern, bevor eine Maßnahme die aktive Datei ändert, siehe [Sicherungen](scripts/measures.md#backups).

Aufzubewahrende Sicherungen
:   Ältere Sicherungen derselben `.blend` werden gelöscht.

## Zeichenwerkzeuge

Einrastradius
:   Pixelabstand, innerhalb dessen der Cursor an einem Vertex, Mittelpunkt oder einer Kante einrastet.

Kantenbudget fürs Einrasten
:   Maximale Anzahl der zum Einrasten zwischengespeicherten Szenenkanten.

Teiloberflächen-Versatz
:   Nur im Viewport wirksamer Versatz von Teiloberflächen entlang ihrer Normale, gegen Z-Fighting.

## Geometriereparatur beim Export

Toleranz außerhalb der Ebene
:   Vertices, die weiter als dieser Wert von der Ausgleichsebene entfernt sind, werden darauf projiziert.

Warnabstand außerhalb der Ebene
:   Das Projizieren eines Vertex um mehr als diesen Wert wird als Warnung gemeldet.

Ebenenabstand von Teiloberflächen
:   Eine Teiloberfläche innerhalb dieses Abstands zur Ebene ihrer Basisoberfläche gehört weiterhin zu ihr.

Parallelitätsgrenze für Teiloberflächen
:   Minimaler |cos| zwischen den Normalen von Teiloberfläche und Basisoberfläche bei der großzügigen Suche der übergeordneten Oberfläche.
