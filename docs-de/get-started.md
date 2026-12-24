---
hide:
  - navigation
---

# Erste Schritte

Ein Zwei-Raum-Modell in etwa 20 Minuten aufbauen, prüfen und exportieren. Diese Seite richtet sich an **Einsteiger mit wenig oder keiner Blender-Erfahrung**:
Wenn Blender neu für Sie ist (oder Sie von SketchUp kommen), lesen Sie zuerst [Blender in fünf Minuten](#blender-in-five-minutes) und folgen Sie dann den zehn Schritten.

<video class="zonal-video" autoplay loop muted playsinline controls preload="metadata" src="img/walkthrough.mp4"></video>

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
   und **Zonal**, das alle Zonal-Panels enthält.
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

### 1. Eine leere Szene starten und den Zonal-Tab öffnen

1. Blender starten und auf dem Startbildschirm **General** wählen (oder *File > New > General*).
2. Im Outliner mit der rechten Maustaste auf die Sammlung **Collection** klicken und **Delete Hierarchy** wählen. Das entfernt den Standardwürfel, das Licht und die Kamera.
3. Den Mauszeiger über den Viewport bewegen und ++n++ drücken. Am rechten Rand der Seitenleiste auf den Tab **Zonal** klicken.

![Die Zonal-Panels, noch eingeklappt](img/start/01-panels.webp){ width="350" }

### 2. Die Vorlage laden

Öffnen Sie **Vorlage & Bibliothek** (Template & Library) und klicken Sie neben *Vorlage* auf **Standard** (Default). Das füllt die Namensbibliothek mit Raumtypen, Konstruktionssätzen und
Konstruktionen, aus denen Sie später wählen. Stellen Sie **Art** (Kind) auf *Construction Sets*, um sie zu sehen.

![Vorlage & Bibliothek nach dem Laden der Standardvorlage](img/start/02-template-panel.webp){ width="350" }

### 3. Einen Raum erstellen

Ein Raum ist eine **Sammlung**. Klicken Sie im Outliner mit der rechten Maustaste auf eine leere Stelle und wählen Sie **New Collection**, doppelklicken Sie darauf, benennen Sie sie `Office` um und
klicken Sie sie einmal an, sodass sie hervorgehoben ist (die *aktive* Sammlung). Alles, was Sie jetzt hinzufügen, landet in `Office` und erhält `spaceName = Office`.

![Der Outliner mit der neuen Sammlung Office](img/start/03-outliner.webp)

### 4. Den Raum modellieren

1. Den Mauszeiger über den Viewport bewegen, ++shift+a++ drücken und **Mesh > Cube** wählen, um einen Quader hinzuzufügen.
2. Den Tab **Item** der Seitenleiste öffnen. Geben Sie unter **Dimensions** X, Y, Z `5`, `4`, `3` ein (++tab++ springt ins nächste Feld) und `1.5` bei **Location Z**.
   Der Würfel ist um seinen Ursprung zentriert, dadurch liegt der Boden bei `Z = 0`.

<div class="zonal-pair" markdown>
![Der Quader im Viewport](img/start/04a-box.webp)
![Der Tab Item mit Position und Abmessungen](img/start/04a-item-panel.webp){ width="350" }
</div>

### 5. Flächen trennen

!!! note "Skalierung"
    Die Eingabe unter **Dimensions** ändert die **Scale** des Objekts. Setzen Sie sie mit ++ctrl+a++ > **Scale** auf 1 zurück: die Größe bleibt, und Einrasten und Toleranzen funktionieren korrekt.

OpenStudio braucht ein Objekt pro Oberfläche. Wählen Sie den Quader aus, öffnen Sie **Modellierung** (Modeling) und klicken Sie auf **Flächen trennen**. Jede Fläche wird zu einem eigenen
Objekt (`Office`, `Office 1`, ...), wobei `surfaceType` (Wall, Floor, RoofCeiling) aus ihrer Richtung gesetzt wird.

<div class="zonal-pair" markdown>
![Das Panel Modellierung](img/start/05a-modeling-panel.webp){ width="350" }
![Wände, Boden und Dach nach Flächen trennen, nach Oberflächentyp eingefärbt](img/start/05b-separated.webp)
</div>

Die Farben stammen aus dem Panel **Darstellung** (Rendering): Klicken Sie auf **Oberflächentyp** (Surface Type), um sie einzuschalten (siehe Schritt 8). Sie ändern nur, wie das Modell im Viewport aussieht.

### 6. Ein Fenster hinzufügen

Ein Fenster ist eine **Teiloberfläche** (Sub Surface): Sie zeichnen es als *lose Geometrie* und **projizieren** es auf die dahinterliegende Wand. Lose Geometrie liegt in der
Sammlung `Zonal - Loose Geometry` und wird nie exportiert.

1. Wählen Sie das **Werkzeug „Rechteck zeichnen“** und lassen Sie **In lose Geometrie klonen** und **Automatische Randbedingung** angehakt (die Standardwerte).
2. Klicken Sie zwei Ecken **auf der Wand**. Das Rechteck wird als lose Geometrie gezeichnet und sofort projiziert: Ein Fenster erscheint auf der Wand
   (eine **Tür**, wenn das Rechteck die Unterkante der Wand berührt, ein **Dachfenster** auf einem Dach).
3. Um es von Hand zu tun, entfernen Sie den Haken bei **Automatische Randbedingung**, zeichnen (oder wählen ein beliebiges Mesh und klicken in **Modellierung > Teiloberfläche** auf **In lose Geometrie verschieben**),
   wählen das lose Rechteck aus und klicken auf **Auswahl projizieren**. **Alle projizieren** projiziert alles aus der Sammlung für lose Geometrie.
4. Erneutes Projizieren ersetzt das frühere Ergebnis, Sie können das Rechteck also verschieben und erneut projizieren.

![Ein loses Rechteck auf der Südwand](img/start/06a-loose-rectangle.webp)

![Das Fenster nach Auswahl projizieren](img/start/06b-window.webp)

![Das Panel Teiloberfläche](img/start/06a-subsurface-panel.webp){ width="350" }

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

Klicken Sie eine Wand an. Das Panel **Eigenschaften** zeigt und bearbeitet das aktive Objekt.

1. Unter **Raum** ist der Name `Office` die Sammlung. Die Werte darunter (**Thermische Zone**, **Raumtyp**, **Gebäudestockwerk**, ...) gehören zum
   *gesamten Raum*, Sie setzen sie also nur einmal.
2. Klicken Sie neben **Thermische Zone** auf die Schaltfläche **+**, tippen Sie `Office Zone` und bestätigen Sie. Mit der Auswahlliste im Feld wählen Sie später Namen aus der Bibliothek.
3. Wählen Sie auf die gleiche Weise einen **Konstruktionssatz**. Leere Werte bedeuten „OpenStudio-Standard verwenden“.
4. Unter **Randbedingung** ist die Wand `Outdoors`. Halten Sie ++alt++ gedrückt, während Sie einen Wert ändern, um ihn auf jede ausgewählte Oberfläche anzuwenden.

<div class="zonal-pair" markdown>
![Das Panel Eigenschaften für eine Wand](img/start/07-properties-panel.webp){ width="350" }
![Die ausgewählte Wand im Viewport](img/start/07-wall-selected.webp)
</div>

### 8. Das Modell mit Farben prüfen

Öffnen Sie **Darstellung** und klicken Sie auf einen Modus: **Oberflächentyp**, **Randbedingung**, **Thermische Zone**, **Raumtyp**, **Gebäudestockwerk**,
**Konstruktion**, **Normale**. **Aus** kehrt zu Blenders eigenen Farben zurück. Das Unterpanel **Farben** ist die Legende.
Diese Modi ändern nie die exportierten Daten, sie helfen Ihnen, eine als Dach eingestufte Wand oder eine nicht gesetzte Randbedingung zu erkennen.

![Das Panel Darstellung](img/start/08-rendering-panel.webp){ width="350" }

<div class="zonal-triptych" markdown>
<figure markdown>
![Oberflächentyp](img/start/08-mode-surface-type.webp)
<figcaption>Oberflächentyp</figcaption>
</figure>
<figure markdown>
![Randbedingung](img/start/08-mode-boundary.webp)
<figcaption>Randbedingung</figcaption>
</figure>
<figure markdown>
![Thermische Zone](img/start/08-mode-zone.webp)
<figcaption>Thermische Zone</figcaption>
</figure>
</div>

Mit der **Oberflächensuche** wählen Sie zum Beispiel alle `Floor`-Oberflächen oder alle nach Norden zeigenden Wände aus.

### 9. Einen zweiten Raum hinzufügen und die Wände zuordnen

Aneinandergrenzende Räume teilen sich Wände. EnergyPlus muss wissen, dass zwei Oberflächen dieselbe Wand aus beiden Räumen sind.

1. Erstellen Sie eine neue Sammlung `Corridor` (Schritt 3) und klicken Sie sie an.
2. Fügen Sie einen Quader hinzu (Schritt 4) mit **Dimensions** `5`, `2`, `3` und **Location** X `0`, Y `3`, Z `1.5`, sodass er die Wand des Büros bei `Y = 2` berührt. Klicken Sie auf **Flächen trennen**.
3. Setzen Sie in **Modellierung > Oberfläche** den **Bereich** (Scope) auf *Gesamtes Modell* und klicken Sie auf **Zuordnen**.

![Die beiden Räume vor der Zuordnung](img/start/09a-two-spaces.webp)

![Nach Zuordnen, der Flur zur Seite geschoben: die gemeinsame Wand hat die Randbedingung Surface](img/start/09b-matched.webp)

Die gemeinsame Wand hat jetzt in beiden Räumen die Randbedingung `Surface` und verweist auf ihren Partner. Wände, die sich nur teilweise überlappen, werden
geteilt, sodass der gemeinsame Teil zugeordnet wird. **Zuordnung aufheben** macht es rückgängig. Oberflächen desselben Raums werden nie miteinander zugeordnet.

<div class="zonal-pair" markdown>
![Das Panel Oberfläche mit Zuordnen](img/start/09-matching-panel.webp){ width="350" }
![Farben der Randbedingungen: Surface ist grün](img/start/09-legend-panel.webp){ width="350" }
</div>

### 10. Exportieren

Öffnen Sie den Tab **Szene** im Eigenschaften-Editor (das Symbol mit Kegel und Kugel), klappen Sie **Zonal** auf und klicken Sie auf **.osm exportieren**,
oder verwenden Sie *File > Export > OpenStudio-Modell exportieren (.osm)*. Der Pfeil neben der Schaltfläche bietet gbXML, IDF, SDD und glTF an.

![Export und Import in den Szeneneigenschaften](img/start/10-export.webp){ width="340" }

Öffnen Sie die Datei in der OpenStudio Application (das Unterpanel **Werkzeuge** hat **In OpenStudioApplication öffnen**) oder führen Sie sie mit der OpenStudio-CLI aus.
Wenn etwas nicht stimmt, listet **Werkzeuge > Fehler und Warnungen anzeigen** auf, was der Export repariert oder übersprungen hat.

!!! tip "Wenn etwas nicht funktioniert"
    - **Kein Zonal-Tab**: den Mauszeiger über den Viewport bewegen und ++n++ drücken; prüfen, ob die Erweiterung unter *Preferences > Add-ons* aktiviert ist.
    - **Eine Wand bleibt `Outdoors`, obwohl sie einen Raum berührt**: beide Räume müssen in verschiedenen Sammlungen liegen und dieselbe Ebene teilen. Führen Sie **Zuordnen** nach dem Verschieben eines Raums erneut aus.
    - **Ein Fenster fehlt**: das lose Rechteck lag nicht auf der Wand (siehe die Warnung in Schritt 6).
    - **Ein Tastendruck bewirkt nichts**: der Mauszeiger steht über einem anderen Bereich (Outliner, Eigenschaften-Editor).

## Nächste Schritte

- [Referenzhandbuch](manual/index.md): jedes Panel im Detail.
- [Spickzettel](cheat-sheet.md): Tastenkürzel auf einer Seite.
- [Benutzerskripte](manual/scripts/index.md): das Skript-Panel und alle 39 portierten Skripte (Gebäudeformen, Fensterflächenanteil, Überstände, ...).
- [Dev](dev/setup.md): das Add-on bauen, testen und erweitern.
