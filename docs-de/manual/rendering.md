# Darstellung

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Panel
    :   Seitenleiste ‣ Zonal ‣ Darstellung oder das Viewport-Shading-Popover ‣ Zonal

    Pie-Menü
    :   ++ctrl+shift+o++

<figure markdown="span">
  ![Das Panel Darstellung](../img/panel-rendering.png){ width="320" }
  <figcaption>Die Darstellungsmodi.</figcaption>
</figure>

Die Modi färben den Viewport nach OpenStudio-Daten ein. Sie schreiben *Objekt ‣ Viewport-Darstellung ‣ Farbe* und stellen den
Farbtyp des Viewports auf *Objekt*. Die exportierten Daten werden nie angetastet.

## Modi

Oberflächentyp
:   Wände, Böden, Dächer, Fenster, Türen und Verschattungsflächen.

Randbedingung
:   Outdoors, Ground, Surface, Adiabatic, Foundation. Nicht gesetzte Werte sind grau.

Normale
:   Richtung der Oberflächennormalen (XYZ als RGB).

Konstruktion, Thermische Zone, Raumtyp, Gebäudestockwerk
:   Eine Farbe pro Name.

Aus
:   Zurück zu Blenders Farben.

<figure markdown="span">
  ![Nach Oberflächentyp eingefärbtes Modell](../img/view-render-surface-type.png)
  <figcaption>Modus <i>Oberflächentyp</i>.</figcaption>
</figure>

<figure markdown="span">
  ![Nach Randbedingung eingefärbtes Modell](../img/view-render-boundary.png)
  <figcaption>Modus <i>Randbedingung</i>.</figcaption>
</figure>

## Farben

Ein Abschnitt mit der Legende des aktiven Modus.

Farbfelder
:   Anklicken, um eine Farbe zu ändern.

Farben zurücksetzen
:   Die bearbeiteten Farben des aktiven Modus verwerfen.

Mit [Darstellungsmodus automatisch aktualisieren](preferences.md#general) folgen die Farben Ihren Änderungen.
