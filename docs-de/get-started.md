---
hide:
  - navigation
---

# Erste Schritte

Ein Zwei-Raum-Modell in etwa 20 Minuten aufbauen, prüfen und exportieren. Diese Seite richtet sich an **Einsteiger mit wenig oder keiner Blender-Erfahrung**:
Wenn Blender neu für Sie ist (oder Sie von SketchUp kommen), lesen Sie zuerst [Blender in fünf Minuten](#blender-in-five-minutes) und folgen Sie dann den zehn Schritten.

!!! note "Namen in der Oberfläche"
    Die Bezeichnungen von Panels, Schaltflächen und Optionen entsprechen der **deutschen** Oberfläche (*Edit > Preferences > Interface > Language > Deutsch*).
    Bei englischer Oberfläche lauten sie wie im [englischen Handbuch](../../get-started/); wichtige Begriffe stehen beim ersten Auftreten zusätzlich in Klammern.

## Bevor Sie beginnen

- **Blender 5.0 oder neuer** (kostenlos, [blender.org](https://www.blender.org/download/)). Die Erweiterung bringt die OpenStudio-Bindings mit.
- **Zonal installieren**: *Edit > Preferences > Get Extensions > Repositories > + > Add Remote Repository*, den Link
  `https://github.com/bitenergie/zonal/releases/latest/download/index.json` einfügen, dann nach **Zonal** suchen und auf **Install** klicken.
  Oder die Datei `zonal-<version>.zip` von der Seite [Releases](https://github.com/bitenergie/zonal/releases) ins Blender-Fenster ziehen.
  Unter [Dev > Setup](dev/setup.md) steht, wie Sie das Zip selbst bauen.
- **Eine Maus mit mittlerer Taste** erleichtert die Navigation. Auf einem Laptop aktivieren Sie *Edit > Preferences > Input > Emulate 3 Button Mouse*
  (dann ersetzt ++alt+lmb++ die mittlere Taste).

## Blender in fünf Minuten

### Das Fenster

![Das Blender-Fenster mit nummerierten Bereichen](img/start/00-overview.webp)

1. **Werkzeugleiste**: die Werkzeuge (Auswählen, Verschieben, Rotieren, ...). Zonal ergänzt das **Werkzeug „Rechteck zeichnen“**.
2. **3D-Viewport**: hier modellieren Sie. Tastenkürzel wirken auf den Bereich *unter dem Mauszeiger*.
3. **Seitenleiste**: ++n++ drücken, während der Mauszeiger über dem Viewport steht. Ihre Tabs sind *Item* (Position und Größe des ausgewählten Objekts)
   sowie die beiden Tabs mit den Zonal-Panels, **Zonal** (Modellierung) und **Zonal-Daten** (Bibliothek, Suche, Ergebnisse, Skripte).
4. **Outliner**: der Modellbaum, wie der Outliner in SketchUp. Eine **Sammlung** (Collection) ist ein Ordner mit Objekten, und in Zonal ist eine Sammlung ein **Raum**.
5. **Eigenschaften-Editor**: Szenen-, Objekt- und Render-Einstellungen. Die Schaltfläche **.osm exportieren** von Zonal befindet sich unter *Szene > Zonal*.
6. **Timeline**: Animation, ignorieren Sie sie.
7. **Kopfzeile und Werkzeugeinstellungen**: Menüs und die Optionen des aktiven Werkzeugs.

### Sich bewegen

| Was Sie wollen | SketchUp | Blender |
| --- | --- | --- |
| Orbit (drehen) | mittlere Maustaste | ++mmb++ ziehen |
| Verschieben (Pan) | ++shift+mmb++ | ++shift+mmb++ ziehen |
| Zoom | Mausrad | Mausrad |
| Ganzes Modell einpassen | Zoom Extents | ++home++ |
| Auf die Auswahl zoomen | Zoom Selection | ++numpad-period++ |
| Standardansichten | Standard Views | ++numpad-1++ vorn, ++numpad-3++ rechts, ++numpad-7++ oben |
| Perspektivisch / parallel | Kameramenü | ++numpad-5++ |

### Dinge tun

| Was Sie wollen | SketchUp | Blender |
| --- | --- | --- |
| Auswählen | Auswahlwerkzeug (++space++) | ++lmb++ klicken; ++shift+lmb++ ergänzt; ++a++ alles; ++alt+a++ nichts |
| Verschieben / Drehen / Skalieren | ++m++ / ++q++ / ++s++ | ++g++ / ++r++ / ++s++, dann eine Zahl eingeben und ++enter++ drücken |
| An eine Achse binden | Pfeiltasten | nach ++g++ die Taste ++x++, ++y++ oder ++z++ drücken |
| Exakte Größe | ins Maßfeld tippen | **N > Item > Dimensions** |
| Rechteckwerkzeug | Rectangle (++r++) | **Werkzeug „Rechteck zeichnen“** in der Werkzeugleiste, für Fenster und Türen |
| Push / Pull | Push/Pull | gibt es nicht: einen Quader hinzufügen oder im Edit Mode eine Fläche wählen und ++e++ drücken (Extrudieren) |
| Gruppe / Komponente | Group, Component | **Objekt**. Jede OpenStudio-Oberfläche ist ein Objekt |
| Tags (Ebenen) | Tags | **Sammlungen**. Eine Sammlung ist ein Raum |
| Entity Info | Entity Info | **Seitenleiste > Zonal > Eigenschaften** |
| Ausblenden / einblenden | Hide, Unhide All | ++h++ / ++alt+h++ |
| Löschen | ++delete++ | ++x++ oder ++delete++ |
| Rückgängig | ++ctrl+z++ | ++ctrl+z++ (Wiederholen ++ctrl+shift+z++) |

### Vier Gewohnheiten, die sich von SketchUp unterscheiden

- **Erst auswählen, dann handeln.** ++g++ drücken, die Maus bewegen (oder `2` tippen), mit ++lmb++ oder ++enter++ bestätigen. ++esc++ oder ++rmb++ bricht ab.
- **Ausgewählt ist nicht aktiv.** Mehrere Objekte können ausgewählt sein, aber nur das zuletzt angeklickte ist *aktiv*, und die Zonal-Panels bearbeiten
  das aktive. Halten Sie ++alt++ gedrückt, während Sie einen Wert ändern, um ihn auf alle ausgewählten Objekte anzuwenden.
- **Im Object Mode bleiben.** Mit ++tab++ wechseln Sie in den Edit Mode (Bearbeiten von Vertices und Flächen). Zonal arbeitet mit ganzen Objekten, Sie brauchen ihn selten.
- **Eine Oberfläche = ein Objekt.** SketchUp-Flächen liegen in einer Gruppe. Hier ist jede Wand, jeder Boden und jedes Dach ein eigenes Objekt; die
  Schaltfläche **Flächen trennen** (Separate Faces) erledigt das für Sie (Schritt 5).

Weitere Tastenkürzel stehen im [Spickzettel](cheat-sheet.md).

## Schritt für Schritt

Zu jedem Schritt gibt es ein kurzes Video (mit **englischer** Oberfläche). Unten links zeigt jedes Video die gedrückten Tasten und Maustasten;
ein farbiger Kreis um den Mauszeiger markiert einen Klick: gelb für die linke Taste, blau für die rechte, grün für die mittlere.

### 1. Eine leere Szene starten und den Zonal-Tab öffnen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/01.mp4"></video>

1. Blender starten und auf dem Startbildschirm **General** wählen (oder *File > New > General*).
2. Im Outliner mit der rechten Maustaste auf die Sammlung **Collection** klicken und **Delete Hierarchy** wählen. Das entfernt den Standardwürfel, das Licht und die Kamera.
3. Den Mauszeiger über den Viewport bewegen, ++n++ drücken und am rechten Rand der Seitenleiste auf den Tab **Zonal** klicken.

### 2. Die Vorlage laden

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/02.mp4"></video>

1. Auf den Tab **Zonal-Daten** (Zonal Data) klicken, **Vorlage & Bibliothek** (Template & Library) öffnen und neben *Vorlage* auf **Standard** (Default) klicken. Das füllt die Namensbibliothek
   mit Raumtypen, Konstruktionssätzen und Konstruktionen, aus denen Sie später wählen.
2. Zum Ansehen **Bibliothek** (Library) öffnen und **Art** (Kind) auf *Construction Sets* stellen.

### 3. Einen Raum erstellen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/03.mp4"></video>

Ein Raum ist eine **Sammlung**.

1. Im Outliner mit der rechten Maustaste auf eine leere Stelle klicken und **New Collection** wählen.
2. Die neue Sammlung doppelklicken, `Office` eintippen und ++enter++ drücken.
3. Einmal anklicken, sodass sie hervorgehoben ist (die *aktive* Sammlung). Alles, was Sie jetzt hinzufügen, landet in `Office`.

### 4. Den Raum modellieren

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/04.mp4"></video>

1. Den Mauszeiger über den Viewport bewegen, ++shift+a++ drücken und **Mesh > Cube** wählen.
2. Den Tab **Item** der Seitenleiste öffnen. Auf **Dimensions** X klicken und `5`, ++tab++, `4`, ++tab++, `3`, ++enter++ eingeben.
3. **Location Z** auf `1.5` setzen. Der Würfel ist um seinen Ursprung zentriert, dadurch liegt der Boden bei `Z = 0`.
4. ++home++ drücken, um das Modell ins Bild zu holen, und mit dem Mausrad herauszoomen.
5. ++ctrl+a++ drücken und **Scale** wählen. Die Eingabe der Abmessungen ändert die *Scale* des Objekts; das Anwenden setzt sie auf 1 zurück
   und behält die Größe, damit Einrasten und Toleranzen korrekt funktionieren.

### 5. Flächen trennen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/05.mp4"></video>

OpenStudio braucht ein Objekt pro Oberfläche.

1. Zurück zum Tab **Zonal**, **Modellierung** (Modeling) öffnen und auf **Flächen trennen** (Separate Faces) klicken.
2. Jede Fläche wird zu einem eigenen Objekt, benannt nach dem Quader (`Cube`, `Cube 1`, ...), wobei der Oberflächentyp (Wall, Floor,
   RoofCeiling) aus der Richtung gesetzt wird. Zum Prüfen einzelne Flächen anklicken.

### 6. Ein Fenster hinzufügen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/06.mp4"></video>

1. Mit ++mmb++ ziehen, um die Ansicht zu einer Wand zu drehen, und heranzoomen.
2. Die Schaltfläche **Add Cube** in der Werkzeugleiste gedrückt halten, bis ihr Menü erscheint, und **Rechteck zeichnen** wählen.
   **In lose Geometrie klonen** und **Automatische Randbedingung** bleiben angehakt (die Standardwerte).
3. Eine Ecke **auf der Wand** anklicken, die Maus bewegen und die gegenüberliegende Ecke anklicken. Ein Fenster erscheint auf der Wand
   (eine **Tür**, wenn das Rechteck die Unterkante der Wand berührt, ein **Dachfenster** auf einem Dach).

Ein Fenster ist eine **Teiloberfläche** (Sub Surface): Das Werkzeug zeichnet es als *lose Geometrie* und **projiziert** es auf die
dahinterliegende Wand. Lose Geometrie liegt in der Sammlung `Zonal - Loose Geometry` und wird nie exportiert. Um von Hand zu projizieren,
entfernen Sie den Haken bei **Automatische Randbedingung**, zeichnen (oder wählen ein beliebiges Mesh und klicken in
**Modellierung > Teiloberfläche** auf **In lose Geometrie verschieben**) und klicken auf **Auswahl projizieren** oder **Alle projizieren**.
Erneutes Projizieren ersetzt das frühere Ergebnis, Sie können das Rechteck also verschieben und erneut projizieren.

!!! note "Warum das Fenster leicht vor der Wand sitzt"
    Ein Fenster liegt in derselben Ebene wie seine Wand. Zwei Flächen in einer Ebene lassen den Viewport zwischen ihnen flimmern
    (**Z-Fighting**). Deshalb gibt Zonal jeder Teiloberfläche einen **Displace**-Modifikator namens `Zonal Displace`, der sie 8 cm
    weiter außen entlang ihrer Normale zeichnet. Das ändert nur die Darstellung: Das exportierte Fenster liegt auf der Wand.
    **Wenden Sie den Modifikator nicht an** (*Apply*), sonst rückt das Fenster wirklich von der Wand ab. Mehr unter
    [Teiloberfläche](manual/modeling/subsurface.md#viewport-offset-and-z-fighting).

!!! warning "Das Rechteck muss auf der Wand liegen"
    Die lose Fläche wird auf Oberflächen in derselben Ebene projiziert, innerhalb der **Toleranz** des Operators (standardmäßig 1 mm).
    Ein Rechteck, das 5 cm vor der Wand schwebt, wird ignoriert (die Meldung lautet „loose faces ignored“), es sei denn, Sie erhöhen die **Toleranz** in dem
    Panel, das nach dem Klick auf **Auswahl projizieren** unten links im Viewport erscheint. Das Werkzeug „Rechteck zeichnen“ rastet für Sie an der Wand ein.

### 7. Eigenschaften zuweisen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/07.mp4"></video>

1. Oben in der Werkzeugleiste das Werkzeug **Auswählen** wählen und eine Wand anklicken.
2. **Modellierung** schließen und **Eigenschaften** öffnen. Das Panel zeigt und bearbeitet das aktive Objekt. Die Werte unter **Raum** gehören
   zum *gesamten Raum* `Office`, Sie setzen sie also nur einmal.
3. Neben **Thermische Zone** auf die Schaltfläche zum Hinzufügen klicken, `Office Zone` eintippen und ++enter++ drücken.
4. Das Feld **Konstruktionssatz** anklicken und einen aus der Liste wählen. Leere Werte bedeuten „OpenStudio-Standard verwenden“.

Die Werte unter **Randbedingung** können auf *Default* bleiben. Halten Sie ++alt++ gedrückt, während Sie einen Wert ändern, um ihn auf jede
ausgewählte Oberfläche anzuwenden.

### 8. Das Modell mit Farben prüfen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/08.mp4"></video>

1. Mit ++alt+a++ alles abwählen, dann das Popover **Viewport-Shading** öffnen (der Pfeil am rechten Ende der
   Viewport-Kopfzeile) und zum Abschnitt **Zonal** gehen.
2. Nacheinander **Oberflächentyp**, **Randbedingung** und **Thermische Zone** anklicken. Die Legende steht unter den Schaltflächen.

Außerdem gibt es **Raumtyp**, **Gebäudestockwerk**, **Konstruktion** und **Normale**; **Aus** kehrt zu Blenders eigenen Farben zurück. Diese
Modi ändern nie die exportierten Daten, sie helfen Ihnen, eine als Dach eingestufte Wand oder eine nicht gesetzte Randbedingung zu erkennen.
Mit der **Oberflächensuche** (Tab **Zonal-Daten**) wählen Sie zum Beispiel alle `Floor`-Oberflächen oder alle nach Norden zeigenden Wände aus.

### 9. Einen zweiten Raum hinzufügen und die Wände zuordnen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/09.mp4"></video>

Aneinandergrenzende Räume teilen sich Wände. EnergyPlus muss wissen, dass zwei Oberflächen dieselbe Wand aus beiden Räumen sind.

1. Wie in Schritt 3 eine Sammlung `Corridor` erstellen und anklicken.
2. Wie in Schritt 4 einen Würfel hinzufügen, mit **Dimensions** `5`, `2`, `3` und **Location** Y `3`, Z `1.5`, sodass er die Wand des Büros
   berührt. Die Skalierung anwenden und auf **Flächen trennen** klicken.
3. In **Modellierung > Oberfläche** den **Bereich** (Scope) auf *Gesamtes Modell* setzen und auf **Zuordnen** klicken.
4. Im Popover **Viewport-Shading** auf **Randbedingung** klicken. Um die gemeinsame Wand zu sehen, mit ++h++ den ausgewählten Flur ausblenden, die
   Ansicht mit ++mmb++ drehen und ihn mit ++alt+h++ wieder einblenden.

Die gemeinsame Wand hat jetzt in beiden Räumen die Randbedingung `Surface` und verweist auf ihren Partner. Wände, die sich nur teilweise
überlappen, werden geteilt, sodass der gemeinsame Teil zugeordnet wird. **Zuordnung aufheben** macht es rückgängig. Oberflächen desselben
Raums werden nie miteinander zugeordnet.

### 10. Exportieren

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="img/start/video/10.mp4"></video>

1. Im Eigenschaften-Editor den Tab **Szene** öffnen (das Symbol mit Kegel und Kugel), zu **Zonal** hinunterscrollen und auf **.osm exportieren**
   klicken, oder *File > Export > OpenStudio-Modell exportieren (.osm)* verwenden. Der Pfeil neben der Schaltfläche bietet gbXML, IDF, SDD
   und glTF an.
2. Ordner und Dateinamen wählen und bestätigen. Die Statusleiste meldet, wie viele Oberflächen geschrieben wurden.

Öffnen Sie die Datei in der OpenStudio Application (das Unterpanel **Werkzeuge** hat **In OpenStudioApplication öffnen**) oder führen Sie sie mit der OpenStudio-CLI aus.
Wenn etwas nicht stimmt, listet **Werkzeuge > Fehler und Warnungen anzeigen** auf, was der Export repariert oder übersprungen hat.

!!! tip "Wenn etwas nicht funktioniert"
    - **Kein Zonal-Tab**: den Mauszeiger über den Viewport bewegen und ++n++ drücken; prüfen, ob die Erweiterung unter *Preferences > Add-ons* aktiviert ist.
    - **Eine gemeinsame Wand wird nicht zu `Surface`**: beide Räume müssen in verschiedenen Sammlungen liegen und dieselbe Ebene teilen. Führen Sie **Zuordnen** nach dem Verschieben eines Raums erneut aus.
    - **Ein Fenster fehlt**: das lose Rechteck lag nicht auf der Wand (siehe die Warnung in Schritt 6).
    - **Ein Tastendruck bewirkt nichts**: der Mauszeiger steht über einem anderen Bereich (Outliner, Eigenschaften-Editor).

## Nächste Schritte

- [Referenzhandbuch](manual/index.md): jedes Panel im Detail.
- [Spickzettel](cheat-sheet.md): Tastenkürzel auf einer Seite.
- [Benutzerskripte](manual/scripts/index.md): das Skript-Panel und alle 39 portierten Skripte (Gebäudeformen, Fensterflächenanteil, Überstände, ...).
- [Dev](dev/setup.md): das Add-on bauen, testen und erweitern.
