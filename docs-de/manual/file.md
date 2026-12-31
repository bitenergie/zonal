# Import / Export

!!! reference "Referenz"

    Editor
    :   Eigenschaften-Editor ‣ Szene

    Panel
    :   Zonal

    Menü
    :   File ‣ Import und File ‣ Export

<figure markdown="span">
  ![Das Zonal-Panel in den Szeneneigenschaften](../img/panel-file.png){ width="450" }
  <figcaption>Das Zonal-Panel der Szeneneigenschaften.</figcaption>
</figure>

## Operatoren

.osm exportieren
:   Liest die ausgewertete Szene direkt (keine glTF-Zwischendatei), erstellt das Modell mit der OpenStudio-API und
    schreibt eine `.osm`. Die [HLK-Anlagen](hvac/index.md) des Node-Editors sind enthalten.

.osm importieren
:   Liest eine `.osm` zurück: eine Sammlung pro Raum, ein Mesh-Objekt pro Oberfläche, Teiloberfläche und Verschattungsfläche.
    Mit *HLK importieren*, standardmäßig an, werden die Anlagen der Datei zu Nodes: siehe [HLK-Anlagen](hvac/check-export.md#import).
    Wofür Zonal keine Felder hat, bleibt [erhalten](#keep-unknown-values).

Der Pfeil neben jeder Schaltfläche öffnet ein Menü mit den anderen Formaten. Alle werden über das OpenStudio-Modell konvertiert.

| Format | Export | Import |
| --- | --- | --- |
| OpenStudio-Modell (`.osm`) | ja | ja |
| gbXML (`.xml`) | ja | ja |
| EnergyPlus (`.idf`) | ja | ja |
| SDD (`.xml`) | ja | nur SDD-Ergebnisdateien |
| OpenStudio glTF (`.glb`, `.gltf`) | ja | ja |

### Unbekannte Werte behalten { #keep-unknown-values }

Eine `.osm` oder `.idf` enthält mehr, als Zonal zeigen kann: Lasten, Simulationseinstellungen, Auslegungstage,
Ausgabevariablen, Programme des Energiemanagements, Photovoltaik, seltene Komponenten, einzelne Felder wie die g-Funktionen
einer Erdsonde. Mit *Unbekannte Werte behalten*, standardmäßig an, speichert der Import das Modell in der `.blend`, und jeder
Export setzt diese Dinge wieder ein.

- **Was Sie in Zonal ändern, hat Vorrang.** Ein Wert der Datei wird nur dort verwendet, wo die Szene noch dasselbe sagt wie direkt
  nach dem Import.
- Was zu einem gelöschten Raum oder einer gelöschten Komponente gehört, wird ausgelassen. Eine Warnung beim Export listet es auf.
- Konstruktionen, Zeitpläne und Raumtypen der Datei erscheinen in der [Bibliothek](library/index.md), ohne dass Sie die Datei als
  Vorlage hinzufügen. Hat eine Vorlage ein Objekt mit demselben Namen, gilt das der Vorlage; eine Warnung beim Import nennt die Namen.
- Simulationseinstellungen, Standort und Auslegungstage der Datei ersetzen die einer Vorlage. Bei mehreren importierten Dateien
  gelten die der ersten.
- Die Originaldatei wird nie verändert und nach dem Import nicht mehr gebraucht.

Die Dateien stehen in *Vorlage & Bibliothek* unter *Aus Importen behalten*. Das **X** entfernt eine: Ihre Räume und HLK-Anlagen
bleiben, alles andere wird nicht mehr exportiert.

!!! note "Hinweis"
    Ohne *HLK importieren* bleiben auch die Anlagen einer `.osm` nicht erhalten.

#### EnergyPlus-Dateien { #keep-unknown-idf }

OpenStudio kann nicht jedes Objekt einer `.idf` lesen, darunter alle HLK-Anlagen. Zonal behält diese Objekte als Text. Sie kommen
beim Export als `.idf` zurück; die anderen Formate haben keinen Platz dafür, und eine Warnung nennt die Anzahl der ausgelassenen.

- Die HLK-Anlagen erscheinen nicht im Node-Editor. Sie kommen nur als Ganzes zurück: nicht, wenn Sie in Zonal Anlagen oder
  ideale Luftlasten hinzufügen, und nicht, wenn eine versorgte Zone fehlt. Eine Warnung nennt den Grund. Dasselbe gilt für
  Programme des Energiemanagements (EMS) und in Python.
- Ein Sollwert-Zeitplan, den Sie in Zonal für eine Zone wählen, ersetzt den der Datei.
- Die Datei muss die EnergyPlus-Version haben, die Zonal exportiert. Sonst nennt eine Warnung diese Version; ältere Dateien
  wandelt der *IDFVersionUpdater* von EnergyPlus um.
- OpenStudio fasst mehrere Räume einer Zone zusammen. Was sich auf einen einzelnen davon bezieht, wird ausgelassen, und damit
  auch die HLK-Anlagen.

### gbXML: derselbe Raum auf beiden Seiten { #gbxml-same-room }

Revit schreibt manche Oberflächen, oft vom Typ *Air*, mit demselben Raum auf beiden Seiten. Wo eine solche Oberfläche den
Raum abschließt, etwa als sein einziges Dach, wird sie als *Adiabatic* importiert, ohne ihre Öffnungen; innerhalb eines
Raums wird sie weggelassen. Liegt direkt dahinter, bis 45 cm entfernt, ein anderer Raum, werden die beiden Oberflächen
stattdessen zugeordnet und geteilt, wo sie sich nur zum Teil überdecken. Die andere Oberfläche muss in der Datei eine
Außenfläche ohne Öffnungen sein. *Fehler und Warnungen anzeigen* nennt die Anzahl,
[Modell prüfen](modeling/cleanup.md#check-model) listet die Oberflächen mit *Mit importierter gbXML vergleichen* auf. Für ein echtes Dach oder eine Außenwand
*Outdoors* einstellen.

### gbXML: Erdreich und Außenluft { #gbxml-ground }

Der Import setzt *Ground* und *Outdoors* nach dem Typ der Oberfläche in der Datei: Bodenplatten, unterirdische Böden und
unterirdische Wände liegen am Erdreich; aufgeständerte und frei liegende Böden, Dächer und Außenwände liegen an der
Außenluft. Die Angabe *exposedToSun* in der Datei kann dem widersprechen oder fehlen. Unterirdische Wände mit Fenstern
oder Türen bleiben an der Außenluft, da EnergyPlus am Erdreich keine zulässt. Oberflächen zwischen zwei Räumen sind nicht
betroffen.
Oberflächen, die zu keinem Raum gehören, werden weggelassen; *Fehler und Warnungen anzeigen* nennt sie.

### gbXML: falsch herum liegende Oberflächen { #gbxml-facing }

Manche gbXML-Dateien enthalten Böden, Decken und Wände, die in ihren Raum hinein zeigen, oder nennen eine Decke einen
Boden. Enthält die Datei Raumhüllen, dreht der Import die ersten um und berichtigt bei den anderen den Typ. Sonst bekämen
Wände die Sonne von der falschen Seite, und Räume könnten zwei Böden haben. Oberflächen, bei denen die Hülle keine klare Antwort gibt, bleiben, wie sie sind. *Fehler und
Warnungen anzeigen* nennt die Anzahl.

### Fenster so groß wie ihre Wand { #full-size-windows }

Manche Revit-Versionen geben jedem Fenster in einer gbXML-Datei ein eigenes, genau gleich großes Wandstück. EnergyPlus
braucht rund um ein Fenster etwas Wand. Fenster und Türen, die ihre Oberfläche allein oder gemeinsam ganz ausfüllen,
werden deshalb beim Export um etwa 1 % verkleinert, ebenso ihre Gegenstücke im Nachbarraum. Die Objekte in Blender bleiben
unverändert.

Fenster und Türen in Außenwänden, die den Rand ihrer Wand berühren, werden mit 1 mm Abstand exportiert. Sonst warnt
EnergyPlus oft, dass die Wand das Fenster nicht umschließt.

### Volumen der Räume { #zone-volume }

EnergyPlus erkennt das Volumen eines Raums nur, wenn benachbarte Oberflächen alle Eckpunkte gemeinsam haben, und rechnet
sonst unter Umständen mit 10 m³. Der Export berechnet deshalb das Volumen jedes geschlossenen Raums und trägt es bei der
thermischen Zone ein, außer es ist für die Zone oder den Raum schon ein *Volumen* eingestellt. Für einen nicht
geschlossenen Raum nimmt er das in der gbXML-Datei angegebene Volumen und warnt davor. Fehlt auch das, entscheidet
EnergyPlus; [Modell prüfen](modeling/cleanup.md#check-model) zeigt, was fehlt.

## Exportoptionen

Werden im Dateibrowser angezeigt.

Nur Auswahl
:   Nur die ausgewählten Objekte exportieren.

Einheitenskalierung anwenden
:   Koordinaten mit der *Unit Scale* der Szene multiplizieren, sodass eine Blender-Einheit *Unit Scale* Metern entspricht. Die gleichnamige
    Importoption macht das Gegenteil.

Platzhalter-Konstruktionen
:   Für jeden Konstruktionsnamen, den keine Vorlage liefert, eine leere Konstruktion erstellen.

Oberflächen zuordnen
:   Deckungsgleiche Oberflächen verschiedener Räume verknüpfen.

Genaue Schatten
:   Stellt das Schattenverfahren von EnergyPlus auf *PixelCounting*, standardmäßig an. Das übliche Verfahren
    (*PolygonClipping*) übersieht viele Schatten von Oberflächen mit einspringenden Ecken, etwa L-förmigen Dächern. Dadurch
    kommt zu viel Sonne herein, in unseren Testgebäuden bis zu 26 %. *PixelCounting* braucht eine Grafikkarte mit
    OpenGL; ohne sie warnt EnergyPlus und nimmt das übliche Verfahren. Es behandelt Verschattungsflächen als undurchsichtig.
    Hat eine davon einen Transmissionsgrad-Zeitplan, bleibt es deshalb beim üblichen Verfahren.
    *In OpenStudioApplication öffnen* verwendet immer die Voreinstellung.

Unübersetzt
:   Nur IDF. Die OpenStudio-Objekte (`OS:`) ohne EnergyPlus-Übersetzung als IDF-Text schreiben.

## Verknüpfte Dateien { #linked-files }

Beim Speichern der `.blend` legt Zonal die Pfade von Vorlagen, Wetterdatei, Ergebnissen und Exporten, die in ihrem Ordner
oder darunter liegen, relativ zu ihr ab. Der ganze Ordner lässt sich so verschieben. Andere Dateien behalten ihren vollen
Pfad.

Vorlagen und Wetterdateien, die Skripte oder Measures bei ungespeicherter Szene in den temporären Ordner geschrieben haben,
werden beim ersten Speichern neben die `.blend` kopiert. Simulationsergebnisse werden nicht kopiert.

## Export nach dem Speichern { #export-after-saving }

Ist *Nach dem Speichern Export anbieten* in den [Einstellungen](preferences.md) an, öffnet sich nach jedem Speichern der
`.blend` der Dialog *Modell exportieren?*, nicht aber nach *Save Copy*. Mit *Exportieren* wird exportiert; wer den Dialog
schließt, speichert nur.

Format
:   `.osm`, gbXML, `.idf` oder SDD. Die Dateiendung richtet sich nach dem Format. SDD-Dateien erhalten `_sdd` im Namen,
    damit sie keine gbXML-Datei ersetzen, die ebenfalls auf `.xml` endet.

Datei
:   Ein Hinweis erscheint, wenn die Datei vorhanden ist: Der Export überschreibt sie, auch wenn es die importierte Datei ist.

Der Dialog beginnt mit Format, Datei und Optionen des letzten Exports der Szene oder mit einer `.osm` neben der `.blend`.
Sie werden beim nächsten Speichern in die `.blend` geschrieben. Dateien im Ordner der `.blend` werden auch gefunden, nachdem
der ganze Ordner verschoben wurde. Exporte mit *Nur Auswahl* und *In OpenStudioApplication öffnen* merkt sich Zonal nicht;
der Dialog exportiert immer die ganze Szene.

## Werkzeuge

Ein eingeklapptes Unterpanel unterhalb der Schaltflächen.

In OpenStudioApplication öffnen
:   Die Szene exportieren (neben die `.blend`-Datei oder, bei ungespeicherter Datei, in den temporären Ordner) und in der
    OpenStudio Application öffnen. Die ausführbare Datei wird in den [Einstellungen](preferences.md) festgelegt.

Fehler und Warnungen anzeigen
:   Jede Warnung des letzten Exports oder Imports auflisten und in den Text `Zonal Report` schreiben.

!!! note "Hinweis"
    Lassen sich die OpenStudio-Bindings nicht laden, zeigt das Panel den Grund oberhalb der Schaltflächen an.
