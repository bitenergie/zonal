# Eine HLK-Anlage

Geben Sie dem Modell eine Heizung, simulieren Sie es und sehen Sie sich die Ergebnisse an. Die Videos verwenden ein Haus mit
drei Räumen, 10 x 7 m, wie in [Von null oder aus einem Bild](from-zero-or-picture.md). Ein Gaskessel erwärmt das Wasser für
Heizkörper in allen Räumen.

Keine Zeit? Machen Sie Schritt 1, [verwenden Sie dann eine fertige Anlage](#9-or-use-a-ready-made-system) und fahren Sie mit
Schritt 6 fort.

Einzelheiten stehen im Kapitel [HLK-Anlagen](../manual/hvac/index.md) des Handbuchs.

## 1. Zonen und Thermostate

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-1.mp4"></video>

Eine Anlage beheizt thermische Zonen, und nur, wenn sie einen Thermostat haben.

1. Laden Sie eine [Vorlage](../manual/library/index.md) mit Konstruktionen, falls das Modell noch keine hat.
2. Klicken Sie auf eine Oberfläche und drücken Sie ++a++, um alles auszuwählen.
3. Klicken Sie auf [**Zone pro Raum**](../manual/modeling/spaces-groups.md#zone-per-space) (*Modellierung > Räume & Gruppen*).
4. Klicken Sie in [*Eigenschaften > Thermische Zone*](../manual/properties/thermal-zone.md) auf die Schaltfläche **+** neben
   **Heizsollwert-Zeitplan** und drücken Sie ++enter++. Alle ausgewählten Räume bekommen den neuen Zeitplan.
5. Öffnen Sie den [**OpenStudio-Inspektor**](../manual/inspector/index.md), wählen Sie *Typ* und *OS:Schedule*, dann
   *Heating Setpoint*, und stellen Sie **Wert** auf 20.

!!! warning "Warnung"
    Ein neuer Sollwert-Zeitplan beginnt bei **0 °C**. Wenn Sie Schritt 5 vergessen, läuft die Simulation, aber die Heizung nie.

## 2. Eine leere Anlage beginnen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-2.mp4"></video>

1. Klicken Sie im Panel **HLK-Anlagen** (Tab **Zonal**) auf **Neu**.
2. Klicken Sie auf **HLK-Editor öffnen**. Der Node-Editor erscheint unter der 3D-Ansicht.

Ziehen Sie die Grenze zwischen den beiden Editoren für mehr Platz, oder drücken Sie ++ctrl+space++ über dem Node-Editor, um das
Fenster zu füllen.

## 3. Die Versorgungsseite bauen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-3.mp4"></video>

Die Versorgungsseite ist eine Kette, die im Loop endet. Das Video baut sie vom Ende zum Anfang.

1. Drücken Sie ++shift+a++ über dem Node-Editor, tippen Sie `plant loop`, drücken Sie ++enter++ und klicken Sie, um den Node
   abzusetzen.
2. Doppelklicken Sie auf **Exit Temperature** und geben Sie 60 ein. Das ist die Wassertemperatur für die Heizkörper.
3. Fügen Sie **Setpoint, Scheduled** hinzu und ziehen Sie von seinem Ausgang *Water* zum Eingang **Supply** des Loops. Ohne
   Zeitplan verwendet er die Temperatur des Kreises.
4. Fügen Sie einen **Boiler** (Kessel) hinzu und verbinden Sie ihn mit dem Sollwert.
5. Fügen Sie **Pump, Variable Speed** (Pumpe) hinzu und verbinden Sie sie mit dem Kessel.
6. Drücken Sie ++home++, um alle Nodes zu sehen.

Die Werte auf *Automatisch* berechnet EnergyPlus.

## 4. Heizkörper hinzufügen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-4.mp4"></video>

1. Fügen Sie **Baseboard, Water** hinzu. Ein Node genügt für alle Räume.
2. Klicken Sie auf die Stecker-Schaltfläche neben seinem Eingang **Heating Coil**. Sie fügt das Heizregister hinzu und verbindet
   es.
3. Ziehen Sie vom Ausgang *Water* des Heizregisters zum Eingang **Demand** des Loops.
4. Klicken Sie auf die Stecker-Schaltfläche neben **Zones**. Sie fügt den Node **Thermal Zones** hinzu.

## 5. Die Räume wählen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-5.mp4"></video>

1. Wählen Sie die Räume in der 3D-Ansicht aus, hier alle mit ++a++. Eine Oberfläche pro Raum genügt.
2. Klicken Sie auf dem Node **Thermal Zones** auf **Auswahl übernehmen**. Er zeigt die Anzahl der Zonen und ihre Grundfläche.

## 6. Die Anlage prüfen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-6.mp4"></video>

1. Drücken Sie mit dem Mauszeiger über dem Node-Editor ++n++ und öffnen Sie den Tab **Zonal**.
2. **Nodes anordnen** räumt den Graphen auf. ++home++ zeigt ihn ganz.
3. Klicken Sie auf **Anlage prüfen**. Ein Klick auf eine Zeile der Liste zeigt die ganze Meldung und wählt ihre Nodes aus.

Als einziges Problem bleibt, dass es keine Auslegungstage gibt. Sie kommen mit dem nächsten Schritt.

## 7. Wetter und Export

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-7.mp4"></video>

1. Wählen Sie im Inspektor [WeatherFile](../manual/inspector/properties.md#weather-file) und dann die `.epw` des Ortes. Die
   gleichnamige `.ddy`-Datei daneben bringt die Auslegungstage mit.
2. Klicken Sie auf **.osm exportieren** (*Eigenschaften-Editor > Szene > Zonal*).

Die Statusleiste meldet die Anzahl der HLK-Komponenten.

### Simulieren

Öffnen Sie die Datei in der OpenStudio Application (*Werkzeuge > In OpenStudioApplication öffnen*), speichern Sie sie und starten
Sie die Simulation im Tab *Run Simulation*. Die Ergebnisse liegen im Ordner `run`, in einem Ordner, der wie die `.osm` heißt.

## 8. Die Ergebnisse ansehen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-8.mp4"></video>

1. Klicken Sie in der Seitenleiste des Node-Editors, Panel **Ergebnisse**, auf die Ordner-Schaltfläche und wählen Sie
   `eplusout.sql`.
2. Jeder Node zeigt seine Temperaturen, höchsten Leistungen und Energien. Der Kessel im Video liefert bis zu 5,18 kW und 5,74 MWh
   im Jahr, aus 7,18 MWh Gas.
3. Klicken Sie auf einen Node, um seine Werte in der Seitenleiste zu sehen, mit den Größen, die EnergyPlus berechnet hat.

**Einzelbild** zeigt stattdessen die Werte am aktuellen Frame. Siehe [Ergebnisse auf den Nodes](../manual/hvac/results.md).

## 9. Oder eine fertige Anlage verwenden

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-9.mp4"></video>

1. Wählen Sie die Räume aus.
2. Klicken Sie im Panel **HLK-Anlagen** auf **Fertige Anlage**, wählen Sie eine der zehn
   [Anlagen](../manual/hvac/editor.md#ready-made-systems) und drücken Sie ++enter++.
3. Klicken Sie auf **HLK-Editor öffnen**, drücken Sie ++ctrl+space++ darüber, um das Fenster zu füllen, und ++home++, um alle Nodes
   zu sehen. Alles lässt sich ändern.

Anlagen, die auch kühlen, brauchen in Schritt 1 zusätzlich einen **Kühlsollwert-Zeitplan**.
