# Skripte

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Panel
    :   Seitenleiste ‣ Zonal-Daten ‣ Skripte ‣ Klassische Skripte

<figure markdown="span">
  ![Das Panel Skripte](../../img/panel-scripts.png){ width="320" }
  <figcaption>Das Panel Skripte.</figcaption>
</figure>

Python-Portierungen der ursprünglichen *Benutzerskripte* des OpenStudio-SketchUp-Plug-ins. Alle 39 Skripte des Plug-ins sind verfügbar,
in denselben Ordnern. Sie arbeiten auf einem OpenStudio-Modell, daher muss außer dem Add-on nichts installiert werden. Der
zusätzliche Ordner [IFC](ifc.md) liest IFC-Daten und benötigt das Add-on Bonsai.

OpenStudio-Maßnahmen haben ein eigenes Unterpanel, siehe [Maßnahmen](measures.md).

## Das Panel verwenden

Ordner
:   Skriptordner.

Skript
:   Wird angezeigt, wenn der Ordner mehr als eines enthält.

IFC-Datei
:   Nur IFC-Skripte, siehe [IFC](ifc.md#source).

Ausführen
:   Das Skript ausführen. Meldungen erscheinen in der Statusleiste und im Info-Editor.

## Variablen

Die Argumente des Skripts, mit Einheiten in der Beschriftung. Auswahllisten mit Modellobjekten werden aus dem Eingabemodell
gefüllt: Drücken Sie nach einer Änderung der Szene oder der Eingabedatei die Aktualisieren-Schaltfläche in der Kopfzeile.

## Eingabe / Ausgabe

Eingabe
:   **Szene**: Das Modell wird aus den OpenStudio-Objekten der Szene erstellt (dieselbe Pipeline wie *.osm exportieren*).
    **OSM-Datei**: Stattdessen wird eine vorhandene `.osm` geladen.

Ausgabe
:   **Szene aktualisieren**: Die OpenStudio-Objekte der Szene werden durch das geänderte Modell ersetzt (eine Sammlung pro Raum;
    Ihre Sammlungen werden wiederverwendet). Daten, die nicht Teil eines OpenStudio-Modells sind, etwa Inspektor-Einträge, werden nicht
    übernommen. **Als .osm speichern**: Das geänderte Modell geht in eine neue Datei, und die Szene bleibt unberührt.

Sonderfälle:

- **Formgeneratoren** laufen auf einem leeren Modell und **fügen** ihre Räume als neue Sammlung **hinzu**.
- **Berichte** schreiben ihre Datei und ändern die Szene nie.
- **Visualisierungs**-Skripte ändern nur die Sichtbarkeit oder erstellen View-Layer; sie verwenden immer die Szene.
- Die **Assistenten**- und **BCL-Wetter**-Skripte ändern keine Geometrie. Mit *Szene aktualisieren* wird das Ergebnis des Assistenten zur
  Vorlage der Szene (`<Blend-Name>_template.osm`), und die Gebäudestandards werden im Inspektor gesetzt; die heruntergeladene
  Wetterdatei wird zur Wetterdatei des Inspektors.
- Skripte, die in SketchUp *Ja / Nein* abgefragt haben, zeigen einen Bestätigungsdialog.

Pfade, die mit `//` beginnen, sind relativ zur `.blend`-Datei oder, bei ungespeicherter Datei, zum Arbeitsordner von Blender.

## Hilfe

Beschreibt das ausgewählte Skript.

!!! note "Hinweis"
    Als **Auswahl** gekennzeichnete Skripte betreffen nur die ausgewählten Objekte. Ein Raum gilt als ausgewählt, wenn alle seine Objekte
    ausgewählt sind.

## Skriptordner

- [Standard-Gebäudeformen erstellen](building-shapes.md)
- [Modellelemente ändern oder hinzufügen](alter-model.md)
- [Berichte](reports.md)
- [Visualisierung](visualization.md)
- [Gebäudekomponentenbibliothek](component-library.md)
- [Vorlagengeneratoren auf Abruf](templates.md)
- [IFC](ifc.md)

## Unterschiede zum SketchUp-Plug-in

- Die Interaktion mit SketchUp wird durch Blender-Entsprechungen ersetzt: Die Auswahl ist die Blender-Auswahl, das Ausblenden von
  Entitäten ist die Objektsichtbarkeit, SketchUp-Szenen (*Pages*) sind View-Layer, Dialoge sind Bestätigungs-Popups.
- *Get BCL Weather File* hat keinen zweiten Dialog: Geben Sie die Stadt ein und wählen Sie mit
  **Ergebnisnummer**, welches Suchergebnis heruntergeladen wird (alle Ergebnisse stehen in den Meldungen).
- *OSM Diagnostic Script* läuft auf dem Eingabemodell (Szene oder Datei), statt nach einer Datei zu fragen.
- Der Assistent behebt drei Probleme des Originalskripts (Setter, die es in aktuellem OpenStudio nicht gibt, ein
  falsch geschriebener Schlüssel in der Datendatei und die Dachfensterkonstruktion, die als Sektionaltor gespeichert wurde).
