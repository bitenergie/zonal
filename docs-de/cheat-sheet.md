# Blender-Spickzettel

Tasten wirken auf den Bereich unter dem Mauszeiger. Details: [Erste Schritte](get-started.md) · [Referenzhandbuch](manual/index.md).

## Ansicht und Auswahl

| Taste | Aktion | Taste | Aktion |
| --- | --- | --- | --- |
| ++n++ | Seitenleiste (Tabs Zonal und Zonal-Daten) | ++lmb++ / ++shift+lmb++ | Auswählen / hinzufügen, aktiv setzen |
| ++mmb++ | Orbit | ++a++ / ++alt+a++ / ++ctrl+i++ | Alle / keine / invertieren |
| ++shift+mmb++ | Verschieben (Pan) | ++b++ | Rahmenauswahl |
| Mausrad | Zoom | ++l++ | Verbundene auswählen |
| ++home++ | Alles einpassen | ++h++ / ++alt+h++ | Ausblenden / alles einblenden |
| ++numpad-period++ | Auswahl einpassen | ++numpad-slash++ | Auswahl isolieren |
| ++numpad-1++ ++numpad-3++ ++numpad-7++ | Vorn / rechts / oben | ++numpad-5++ | Perspektivisch / parallel |

## Bearbeiten

| Taste | Aktion | Taste | Aktion |
| --- | --- | --- | --- |
| ++g++ ++r++ ++s++ | Verschieben / drehen / skalieren | ++x++ ++y++ ++z++ | Achse sperren, dann einen Wert eingeben |
| ++shift+a++ | Objekt hinzufügen | ++m++ | In Sammlung verschieben (anderer Raum) |
| ++shift+d++ | Duplizieren | ++x++ | Löschen |
| ++tab++ | Edit Mode / Object Mode | ++ctrl+z++ | Rückgängig (Wiederholen ++ctrl+shift+z++) |

## Zonal in einer Tabelle

| Thema | Regel |
| --- | --- |
| Aktiv vs. ausgewählt | Die Panels bearbeiten das **aktive** Objekt (zuletzt angeklickt). Halten Sie ++alt++ beim Bestätigen eines Werts gedrückt, um ihn auf **alle ausgewählten** anzuwenden; Rechtsklick auf ein Feld > *Copy to Selected* funktioniert ebenfalls. |
| Raumwerte | Thermische Zone, Raumtyp, Gebäudestockwerk, Gebäudeeinheit und Konstruktionssatz gehören zum **Raum** (Sammlung): einmal setzen, gilt für alle seine Oberflächen. |
| Flächen trennen | Ein Objekt pro Fläche; `surfaceType` ergibt sich aus der Richtung der Fläche. |
| Flächen verbinden | Die Umkehrung: ein Mesh pro Raum, ohne Zuordnungen und Oberflächentypen. |
| Rechteck zeichnen | Die Standardwerte (*In lose Geometrie klonen*, *Automatische Randbedingung*) zeichnen **Fenster**. Entfernen Sie beide Haken, um echte Oberflächen zu zeichnen. ++ctrl++ rastet am Raster ein. |
| Projizieren | Ein loses Rechteck **auf der Wand** (innerhalb der *Toleranz*, 1 mm) wird zu einer Teiloberfläche; erneutes Projizieren ersetzt sie. Immer ein Fixed Window (anderen Typ im Redo-Panel wählen); nur das Werkzeug „Rechteck zeichnen“ mit *Automatischer Randbedingung* wählt Door / Skylight automatisch. |
| Zuordnen | Gegenüberliegende, koplanare Oberflächen **verschiedener** Räume erhalten die Randbedingung `Surface`; teilweise Überlappungen werden geteilt; *Zuordnung aufheben* löscht. Einmal ausführen, wenn alle Räume existieren, und erneut nach dem Verschieben eines Raums. |
| Farben | Popover **Viewport-Shading**, Abschnitt **Zonal**: Oberflächentyp, Randbedingung, Thermische Zone ... nur eine Viewport-Hilfe, wird nie exportiert. |

## Häufige Fehler

| Fehler | Lösung |
| --- | --- |
| **Objektskalierung nicht angewendet.** Automatisches Verschmelzen, Einrasten, Toleranzen und die Mesh-Werkzeuge arbeiten dann mit falschen Abständen. | Zuerst anwenden: ++ctrl+a++ > *Scale* (oder *All Transforms*). |
| **2D-Befehle auf einem nicht flachen Mesh.** Die 2D-Befehle funktionieren nur auf flachen (2D-)Meshes, alle Vertices auf gleichem Z. Blenders eigene Befehle (Messer, Bisect, ...) sind kein Ersatz. | Verwenden Sie die Zonal-Befehle unter **Mesh-Werkzeuge > 2D-Werkzeuge** und führen Sie zuerst *Abflachen* (Ebene *XY*) aus, wenn das Mesh nicht flach ist. |
| **Vertices nicht verschmolzen.** Sich nur berührende Kanten bleiben offen, es entstehen keine Flächen, und Oberflächen verbinden sich nicht. | Alles auswählen, ++m++ > *By Distance* (Merge by Distance). |
| **Kanten nicht geschnitten.** Sich kreuzende Kanten haben am Schnittpunkt keinen Vertex, daher findet *Flächen aus Kanten erstellen* keine Räume. | Mesh-Werkzeuge > 2D-Werkzeuge > *Alle Kanten schneiden*, dann Vertices verschmelzen. |
