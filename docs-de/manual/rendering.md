# Darstellung

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Panel
    :   Viewport-Shading-Popover ‣ Zonal (der Pfeil am rechten Ende der Viewport-Kopfzeile)

        Das Panel *Darstellung* der Seitenleiste ist standardmäßig aus, siehe [Panels der Seitenleiste](preferences.md#sidebar-panels).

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

## Geschosse

Das Dropdown **Geschosse** in der Kopfzeile des 3D-Viewports (Objektmodus), rechts neben dem proportionalen
Bearbeiten, listet alle Gebäudestockwerke auf, das höchste zuerst. Die Schaltflächen in der obersten Zeile erlauben oder
verhindern die Auswahl aller Oberflächen eines Typs in allen Geschossen: Wände, Böden, Dächer und Decken, Fenster (mit
Oberlichtern und Tageslichtröhren), Türen und Verschattung. Eine gedrückte Schaltfläche bedeutet, dass der Typ
ausgewählt werden kann. Jedes Geschoss hat zwei Schaltflächen:

Pfeil
:   Auswahl der Objekte des Geschosses erlauben oder verhindern, um an einem Geschoss zu arbeiten, ohne Oberflächen eines
    anderen zu treffen.

Auge
:   Objekte des Geschosses ein- oder ausblenden. Ausgeblendete Geschosse werden trotzdem exportiert.

Sind nur einige Objekte eines Geschosses ausgeblendet oder gesperrt, blendet der erste Klick auch die übrigen aus oder
sperrt sie. Geschosse ohne Objekte sind ausgegraut. Typen und Geschosse setzen dieselbe Sperre eines Objekts, der letzte
Klick zählt: Wird ein Geschoss entsperrt, sind auch seine Oberflächen eines gesperrten Typs wieder auswählbar. Das Stockwerk eines Raums wird unter
[Räume & Gruppen](modeling/spaces-groups.md) gesetzt.
