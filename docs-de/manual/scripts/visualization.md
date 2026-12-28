# Visualisierung

!!! reference "Referenz"

    Panel
    :   Seitenleiste ‣ Zonal-Daten ‣ Skripte

    Ordner
    :   Visualization

Die Objekte der Szene nach Raumeigenschaften ein- oder ausblenden oder View-Layer erstellen. Sie ändern nie das Modell.

Die Bilder zeigen die Skripte vor und nach dem Ausführen an einem kleinen Beispielmodell.

## Find Spaces By Space Type

Nur die Räume eines Raumtyps anzeigen.

Variablen
:   Space Type (Auswahl aus dem Modell)

Hinweis
:   Nur Szeneneingabe

<figure markdown="span">
  ![Sechs Räume mit zwei Raumtypen.](../../img/scripts/find-space-type-1.webp)
  <figcaption>Sechs Räume mit zwei Raumtypen.</figcaption>
</figure>

<figure markdown="span">
  ![Nur die Büros sind sichtbar.](../../img/scripts/find-space-type-2.webp)
  <figcaption>Nur die Büros sind sichtbar.</figcaption>
</figure>

## Find Spaces By Thermal Zone

Nur die Räume einer Thermischen Zone anzeigen.

Variablen
:   Thermal Zone (Auswahl aus dem Modell)

Hinweis
:   Nur Szeneneingabe

<figure markdown="span">
  ![Sechs Räume in zwei Thermischen Zonen.](../../img/scripts/find-zone-1.webp)
  <figcaption>Sechs Räume in zwei Thermischen Zonen.</figcaption>
</figure>

<figure markdown="span">
  ![Nur Zone Storage ist sichtbar.](../../img/scripts/find-zone-2.webp)
  <figcaption>Nur <code>Zone Storage</code> ist sichtbar.</figcaption>
</figure>

## Hide Manifold Solid Spaces

Die Räume ausblenden, die geschlossene Volumenkörper sind, sodass die mit Lücken oder offener Geometrie sichtbar bleiben.

Hinweis
:   Nur Szeneneingabe

<figure markdown="span">
  ![Dem mittleren Raum fehlt die vordere Wand.](../../img/scripts/manifold-1.webp)
  <figcaption>Dem mittleren Raum fehlt die vordere Wand.</figcaption>
</figure>

<figure markdown="span">
  ![Nur der offene Raum bleibt sichtbar.](../../img/scripts/manifold-2.webp)
  <figcaption>Nur der offene Raum bleibt sichtbar.</figcaption>
</figure>

## Hide Spaces Included In Building Area

Die Räume ausblenden, die Teil der Gesamtgrundfläche sind, die anderen anzeigen.

Hinweis
:   Nur Szeneneingabe

<figure markdown="span">
  ![Die beiden Lagerräume rechts zählen nicht zur Grundfläche.](../../img/scripts/building-area-1.webp)
  <figcaption>Die beiden Lagerräume rechts zählen nicht zur Grundfläche.</figcaption>
</figure>

<figure markdown="span">
  ![Nur sie sind sichtbar.](../../img/scripts/building-area-2.webp)
  <figcaption>Nur sie sind sichtbar.</figcaption>
</figure>

## Make View Layer For Each Building Story Floorplan

Pro Gebäudestockwerk eine View-Layer 'OS - &lt;story&gt;' erstellen (plus 'OS - All Stories' und 'OS - &lt;no story&gt;'), die nur die Räume dieses Stockwerks zeigt.

Hinweis
:   Nur Szeneneingabe

<figure markdown="span">
  ![Ein Gebäude mit zwei Stockwerken.](../../img/scripts/story-layers-1.webp)
  <figcaption>Ein Gebäude mit zwei Stockwerken.</figcaption>
</figure>

<figure markdown="span">
  ![Die Ansichtsebene des Erdgeschosses, Dächer von Hand ausgeblendet.](../../img/scripts/story-layers-2.webp)
  <figcaption>Die Ansichtsebene des Erdgeschosses, Dächer von Hand ausgeblendet.</figcaption>
</figure>
