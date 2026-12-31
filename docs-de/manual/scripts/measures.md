# Maßnahmen

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Panel
    :   Seitenleiste ‣ Zonal-Daten ‣ Skripte ‣ Maßnahmen

Führt OpenStudio-Maßnahmen (*Measures*) auf dem Modell der Szene, auf einer `.osm`-Datei oder [bei jedem Export](#run-on-export) aus. Die meisten Maßnahmen sind in Ruby
geschrieben und laufen daher in der OpenStudio-CLI: Legen Sie die **OpenStudio Application** in den
[Einstellungen](../preferences.md) fest. Sie darf nicht älter sein als die OpenStudio-Version des Add-ons, die unten in den Einstellungen
steht.

## Maßnahmen finden { #finding-measures }

Diese Ordner werden mit allen Unterordnern durchsucht:

1. der **Maßnahmenordner** aus den [Einstellungen](../preferences.md),
2. `OpenStudio/Measures` in Ihrem Benutzerordner: Ihre eigenen Maßnahmen,
3. `BCL` in Ihrem Benutzerordner: mit der OpenStudio Application heruntergeladene Maßnahmen.

Eine mehrfach gefundene Maßnahme wird einmal aufgelistet: Der erste Ordner hat Vorrang, innerhalb eines Ordners die neueste Version.

Es gibt drei Arten. *Modell-Maßnahmen* ändern das OpenStudio-Modell und können sofort laufen. *EnergyPlus-Maßnahmen* ändern die `.idf`,
und *Berichtsmaßnahmen* werten eine fertige Simulation aus: Diese beiden laufen nur mit einem Export.

Kategorie
:   Schränkt die Liste ein. Die Schaltfläche daneben durchsucht die Ordner erneut.

Maßnahme
:   Die auszuführende Maßnahme.

## Argumente

Die Argumente der Maßnahme, mit Einheiten in der Beschriftung. Die Aktualisieren-Schaltfläche in der Kopfzeile fragt die Maßnahme erneut
nach ihren Argumenten. Drücken Sie sie, wenn eine Liste Objekte des Modells zeigen soll, etwa Konstruktionen oder Raumtypen.

## Eingabe / Ausgabe

Eingabe
:   **Szene**: Das Modell wird aus den OpenStudio-Objekten der Szene erstellt. **OSM-Datei**: Eine vorhandene `.osm` wird geladen.

Ausgabe
:   **Als .osm speichern**: Das geänderte Modell geht in eine Datei, und die Szene bleibt unberührt. Bei leerem Pfad wird neben der
    `.blend` eine neue Datei geschrieben, die nach der Maßnahme benannt ist. **In neuem Blender öffnen** öffnet das Ergebnis zusätzlich
    in einem zweiten Blender.

    **Aktive Datei aktualisieren**: Die Objekte der Szene werden durch das geänderte Modell ersetzt.

!!! warning "Warnung"
    *Aktive Datei aktualisieren* ändert die [HLK-Anlagen](../hvac/index.md) des Node-Editors nicht. Anlagen, die eine Maßnahme
    hinzugefügt hat, stehen nur in der `.osm` im Ordner `zonal_measures` neben der `.blend`, und der nächste Export enthält sie
    nicht. Verwenden Sie für HLK-Maßnahmen *Als .osm speichern*. Um das Ergebnis zu bearbeiten, importieren Sie diese Datei mit
    *HLK importieren* in eine neue Szene.

Nach *Aktive Datei aktualisieren* ist diese `.osm` auch die Haupt-[Vorlage](../library/index.md) der Szene, damit neue Konstruktionen,
Zeitpläne und Raumtypen wieder exportiert werden. Löschen Sie sie nicht, solange die Szene sie verwendet.
Was die Maßnahme außerhalb von Räumen und Nodes geändert hat, etwa Lasten und Simulationseinstellungen, bleibt ebenfalls
[erhalten](../file.md#keep-unknown-values).

Weitere Dateien, die eine Maßnahme schreibt, etwa Tabellen, Datenbanken oder Bilder, bleiben bei beiden Ausgaben erhalten: in einem
neuen Ordner in `zonal_measures`, benannt nach der `.blend`, der Maßnahme und der Zeit. Manche Maßnahmen schreiben viel (die
Radiance-Maßnahme über 100 MB pro Lauf). Zonal löscht diese Ordner nie.

## Beim Export ausführen { #run-on-export }

**Zum Export hinzufügen** setzt die gewählte Maßnahme mit ihren jetzigen Argumenten auf die Liste *Beim Export ausführen*. Die Maßnahmen
der Liste laufen bei jedem Export. Die Szene ändert sich nicht, es muss also nichts rückgängig gemacht werden. Eine Maßnahme kann
mehrmals mit verschiedenen Argumenten auf der Liste stehen.

Der Pfeil vor einer Maßnahme zeigt ihre Argumente, das Kontrollkästchen schaltet sie aus. Die Maßnahmen laufen von oben nach unten, jede
mit dem Ergebnis der vorherigen. Die Liste wird in der `.blend` gespeichert.

| Art | `.osm` | `.idf` | Andere Formate |
| --- | --- | --- | --- |
| Modell-Maßnahme | ändert das Modell | ändert das Modell | ändert das Modell |
| EnergyPlus-Maßnahme | Schritt des Workflows | ändert die Datei | ausgelassen |
| Berichtsmaßnahme | Schritt des Workflows | ausgelassen | ausgelassen |

Eine Warnung nennt die ausgelassenen Maßnahmen.

Die Schritte des Workflows stehen in `workflow.osw` im Ordner, der wie die `.osm` heißt, mit einer Kopie der Maßnahme. Die OpenStudio
Application zeigt sie im Reiter *Measures* und führt sie mit der Simulation aus. Ihre Namen beginnen mit `Zonal:`. Jeder Export ersetzt
diese Schritte. Schritte, die Sie in der OpenStudio Application hinzufügen, bleiben.

Schlägt eine Maßnahme fehl, wird nichts exportiert, und eine vorhandene Datei bleibt, wie sie war. Ist eine Maßnahme nicht anwendbar, geht
der Export mit einer Warnung weiter. Dateien, die eine Maßnahme schreibt, kommen in den Ordner `<Dateiname>_measures` neben der
exportierten Datei. Der nächste Export überschreibt sie.

Die `.blend` enthält nur die Auswahl und die Argumente, nicht die Maßnahmen selbst. Auf einem anderen Computer müssen sie in einem der
[Maßnahmenordner](#finding-measures) liegen, sonst bricht der Export mit einer Meldung ab. Blender reagiert nicht, während die Maßnahmen
laufen.

!!! note "Hinweis"
    OpenStudio leert Felder einer `.idf`, die auf ein nicht vorhandenes Objekt verweisen. Eine Warnung nennt sie.

## Sicherungen { #backups }

Bevor *Aktive Datei aktualisieren* die Szene ändert, wird eine Kopie der `.blend` im Ordner `zonal_backups` daneben gespeichert (im
Temp-Ordner, wenn die Datei nie gespeichert wurde). Die neuesten fünf bleiben erhalten. Beides lässt sich in den
[Einstellungen](../preferences.md) ändern. Auch ++ctrl+z++ macht die Änderung rückgängig.

## Ausführen

Ausführen
:   Führt die Maßnahme aus. ++esc++ bricht sie ab. Ist eine Maßnahme nicht anwendbar oder schlägt sie fehl, wird nichts geändert.

Meldungen erscheinen in der Statusleiste und im Info-Editor. Der Text *Zonal Measure Log* enthält alle, zusammen mit der Ausgabe der CLI.

Einige Maßnahmen der Building Component Library benötigen die Ruby-Bibliothek `openstudio-extension`, die die CLI nicht enthält. Sie enden
mit einer Meldung, die die fehlende Bibliothek nennt.

!!! note "Hinweis"
    Eine Maßnahme ist ein Programm mit Zugriff auf Ihre Dateien. Führen Sie nur Maßnahmen aus vertrauenswürdigen Quellen aus.
