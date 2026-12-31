# Zusätzliche Objekte

!!! reference "Referenz"

    Panel
    :   Seitenleiste ‣ Zonal-Daten ‣ Vorlage & Bibliothek ‣ Zusätzliche Objekte

OpenStudio- und EnergyPlus-Objekte als Text hinzufügen, für alles, wofür Zonal keine Bedienelemente hat: Ausgabevariablen,
Programme des Energiemanagements, Photovoltaik, Simulationseinstellungen.

## Schaltflächen

Einfügen
:   Übernimmt die Objekte in der Zwischenablage, etwa aus einer `.osm`- oder `.idf`-Datei, der EnergyPlus-Dokumentation oder
    einem Forum.

Öffnen…
:   Übernimmt alle Objekte einer Textdatei. Die Datei wird in die `.blend` kopiert und nicht noch einmal gelesen.

Neu
:   Legt einen leeren Text an und zeigt ihn im Text-Editor.

Jeder Text hat ein Kontrollkästchen, um ihn vorübergehend auszulassen, und Schaltflächen zum Bearbeiten, zum erneuten Prüfen
nach einer Änderung und zum Entfernen. Darunter stehen seine Objekte und was an ihnen falsch ist: unbekannte Typen, Werte
außerhalb des Bereichs, zu viele Felder. Der Export verwendet immer den aktuellen Text, auch ohne erneute Prüfung.

## Welche Objekte

| Objekte | Beginnen mit | Hinzugefügt zu |
| --- | --- | --- |
| OpenStudio | `OS:` | dem Modell, also in jedem Exportformat |
| EnergyPlus | allem anderen | nur der EnergyPlus-`.idf`, nach der Übersetzung |

!!! warning "Warnung"
    Eine `.osm` hat keinen Platz für EnergyPlus-Objekte. Eine Warnung beim Export zählt die ausgelassenen. Wenn Sie mit der
    OpenStudio Application simulieren, verwenden Sie das `OS:`-Objekt, falls es eines gibt.

## Regeln

- Ein Objekt mit **Typ und Namen** eines vorhandenen ändert dieses. Felder, die am Ende fehlen, behalten ihre Werte. Dasselbe
  gilt für Objekte, die es nur einmal gibt, etwa `Timestep`, und für die Auslegung einer Zone oder Anlage.
- Ein Objekt, das es schon gibt, wird nicht doppelt hinzugefügt.
- Objekte verweisen mit Namen aufeinander. In OpenStudio-Objekten kann das Handle leer bleiben oder fehlen.
- Ein Name, den es nicht gibt, führt zu einer Warnung beim Export.
- Konstruktionen, Zeitpläne und Raumtypen erscheinen in der [Bibliothek](library.md). Werte, die Sie im Inspektor ändern, haben
  Vorrang vor dem Text. Alle anderen Objekte des Texts haben Vorrang vor der Szene, aber nicht vor
  [Alle Felder](../inspector/properties.md#all-fields).

```
OS:Schedule:Constant,
  ,                        !- Handle
  Halbe Last,              !- Name
  ,                        !- Schedule Type Limits Name
  0.5;                     !- Value

Output:Variable,
  *,                       !- Key Value
  Zone Air Temperature,    !- Variable Name
  Hourly;                  !- Reporting Frequency
```

!!! note "Hinweis"
    Skripte und Measures, die die Szene ändern, übernehmen die OpenStudio-Objekte. Den Text danach auszuschalten entfernt sie
    nicht; machen Sie dafür das Skript rückgängig.
