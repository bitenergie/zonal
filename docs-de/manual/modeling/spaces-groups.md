# Räume & Gruppen

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Modus
    :   Object Mode

    Panel
    :   Seitenleiste ‣ Zonal ‣ Modellierung ‣ Räume & Gruppen

<figure markdown="span">
  ![Der Abschnitt Räume & Gruppen](../../img/panel-modeling-spaces.png){ width="465" }
  <figcaption>Der Abschnitt Räume & Gruppen.</figcaption>
</figure>

Einige Schaltflächen haben kürzere Namen: *Räume aus Plan*, *Räume aus Mesh* und *Attribute setzen* (*Attribute für
ausgewählte Räume setzen*).

## Räume aus Plan erstellen

Die ausgewählten horizontalen Flächen (einen 2D-Grundriss) zu Räumen extrudieren: eine Sammlung pro Raum und Geschoss, mit Boden,
Dach und einer Wand pro Kante.

Geschosshöhe, Anzahl Geschosse
:   Höhe eines Geschosses und wie viele gestapelt werden.

Thermische Zone pro Raum
:   Jedem neuen Raum eine Thermische Zone mit seinem Namen geben.

Planflächen entfernen
:   Die Plan-Objekte anschließend löschen.

<figure markdown="span">
  ![Ein Grundriss aus drei horizontalen Flächen, alle ausgewählt.](../../img/modeling/spaces-diagram-1.webp)
  <figcaption>Ein Grundriss aus drei horizontalen Flächen, alle ausgewählt.</figcaption>
</figure>

<figure markdown="span">
  ![Nach Räume aus Plan erstellen mit zwei Geschossen: sechs Räume (obere Dächer ausgeblendet).](../../img/modeling/spaces-diagram-2.webp)
  <figcaption>Nach Räume aus Plan erstellen mit zwei Geschossen: sechs Räume (obere Dächer ausgeblendet).</figcaption>
</figure>

## Räume aus Mesh erstellen

Ein 3D-Mesh aus mehreren Volumen (geschlossene Hüllen, Räume mit gemeinsamen Wänden, teilweise überlappende Wände) in Räume umwandeln: eine
Sammlung pro umschlossenem Volumen und ein Objekt pro Fläche.

Toleranz
:   Abstand für das Verschweißen.

Modifikatoren anwenden
:   Das Mesh so verwenden, wie die Modifikatoren es formen (Spiegeln, Array, Verfestigen, ...).

Zuerst Flächen schneiden
:   Flächen dort schneiden, wo andere Flächen hindurchgehen, etwa eine Trennwand, die in einer Wand endet, oder sich überlappende Räume.
    Überlappende Volumen werden zu zusätzlichen Räumen.

Koplanare Flächen verschmelzen
:   Sich berührende koplanare Flächen eines Raums zu einer Oberfläche verbinden.

Offene Volumen behalten
:   Auch für ein nicht wasserdichtes Volumen einen Raum erstellen.

Oberflächen schneiden und zuordnen
:   Nur teilweise gemeinsame Wände teilen und die gemeinsamen zuordnen.

Gebäudestockwerke zuweisen
:   Räume nach ihrer tiefsten Ebene in `Story 1`, `Story 2`, ... gruppieren.

Thermische Zone pro Raum
:   Jedem neuen Raum eine Thermische Zone mit seinem Namen geben.

Quell-Mesh entfernen
:   Die ausgewählten Mesh-Objekte anschließend löschen.

<figure markdown="span">
  ![Ein Mesh aus zwei aneinandergrenzenden Volumen.](../../img/modeling/spaces-mesh-1.webp)
  <figcaption>Ein Mesh aus zwei aneinandergrenzenden Volumen.</figcaption>
</figure>

<figure markdown="span">
  ![Nach Räume aus Mesh erstellen: zwei Räume mit getrennten Oberflächen und einer zugeordneten Wand (Dächer ausgeblendet).](../../img/modeling/spaces-mesh-2.webp)
  <figcaption>Nach Räume aus Mesh erstellen: zwei Räume mit getrennten Oberflächen und einer zugeordneten Wand (Dächer ausgeblendet).</figcaption>
</figure>

## Nach Geschosshöhe schneiden

Die ausgewählten Objekte oder das gesamte Modell auf jeder Geschossebene schneiden. Gedacht für Räume oder ein
Volumenmodell, die mehrere Geschosse hoch sind.

- Aus einem **Raum** wird ein Raum pro Geschoss, mit einander zugeordnetem Boden und Decke dazwischen. Das unterste
  Geschoss behält den Namen, die anderen werden nummeriert (`Halle`, `Halle 1`, ...). Eine ausgewählte Oberfläche
  genügt: Der ganze Raum wird geteilt.
- Ein **Mesh** ohne Oberflächen erhält auf jeder Ebene eine Fläche quer hindurch. Danach macht
  [Räume aus Mesh erstellen](#create-spaces-from-mesh) aus jedem Geschoss Räume.

Fenster werden mit ihrer Wand geschnitten, ebenso die zugeordnete Oberfläche eines Nachbarraums, auch wenn dieser nicht
ausgewählt ist.

Geschosshöhe
:   Abstand zwischen zwei Ebenen.

Höhe des Erdgeschosses
:   Höhe des Geschosses auf der Basishöhe, falls sie von den anderen abweicht. 0 verwendet die Geschosshöhe.

Basishöhe
:   Höhe des Bodens des untersten Geschosses, voreingestellt auf den tiefsten Punkt der Objekte. Auch darunter wird
    geschnitten.

Mindesthöhe
:   Nicht schneiden, wo der Teil unter oder über der Ebene niedriger als dieser Wert wäre, etwa eine Attika.

Räume teilen
:   Ausschalten, um die Flächen nur zu schneiden: Es kommen keine Böden hinzu und die Teile bleiben in ihrem Raum. Dann
    werden nur die ausgewählten Oberflächen geschnitten, nicht der ganze Raum.

Bereich
:   Die ausgewählten Objekte oder das gesamte Modell ohne Verschattungsflächen.

Die neuen Räume behalten Raumtyp, Konstruktionssatz und **Thermische Zone** des ursprünglichen Raums; mit
[Zone pro Raum](#zone-per-space) bekommt jedes Geschoss eine eigene Zone. Neue Räume, und die bearbeiteten ohne
Gebäudestockwerk, erhalten das Stockwerk anderer Räume auf derselben Ebene, sonst `Story 1`, `Story 2`, ...
Tageslichtobjekte kommen in das Geschoss, in dem sie liegen.

Ein Raum, dessen Oberflächen auf einer Ebene nicht geschlossen sind, wird nur geschnitten, nicht geteilt. *Datei ‣ Fehler
und Warnungen anzeigen* listet diese Räume auf.

## Mit Ebene schneiden

Räume, Oberflächen oder ein Volumenmodell entlang einer Ebene in beliebigem Winkel schneiden, zum Beispiel um einen Raum
zu teilen, ein Dachgeschoss abzutrennen oder eine Halle in zwei Ebenen zu gliedern.

1. Eine Ebene hinzufügen (++shift+a++ ‣ *Mesh ‣ Ebene*) und dorthin verschieben, drehen und skalieren, wo der Schnitt
   liegen soll.
2. Die Räume auswählen und zuletzt die Ebene, damit sie das aktive Objekt ist. Eine Oberfläche pro Raum genügt. Ist nur
   die Ebene ausgewählt, wird das gesamte Modell geschnitten.
3. Den Befehl ausführen und unter *Letzte Operation anpassen* einstellen.

Aus einem geschnittenen Raum werden zwei Räume mit einander zugeordneten Oberflächen dazwischen. Der obere Teil ist der
neue Raum (`Halle 1`), der andere behält den Namen. Fenster werden mit ihrer Wand geschnitten, ebenso die zugeordnete
Oberfläche eines Nachbarraums.

Schnittebene
:   Das Objekt, das die Ebene vorgibt. Bei einem Mesh mit mehreren Flächen zählt die aktive Fläche. Auch eine Oberfläche
    des Modells ist möglich.

Bereich
:   Die ausgewählten Objekte und ihre Räume oder das gesamte Modell ohne Verschattungsflächen.

Nur im Bereich der Ebene
:   Nur Räume und Objekte schneiden, die die Fläche selbst berührt; diese werden ganz durchgeschnitten. Ausschalten, um die
    Ebene ohne ihre Ränder zu verwenden.

Räume teilen
:   Ausschalten, um die Flächen nur zu schneiden. Dann werden nur die ausgewählten Oberflächen geschnitten, nicht der ganze
    Raum.

Oberflächen hinzufügen
:   Was die beiden Teile schließt. Eine steile Ebene ergibt **Wände**, eine flache unten eine **Decke** und oben einen
    **Boden**. Ein ausgeschalteter Typ lässt diesen Teil offen; die Oberfläche auf der anderen Seite wird adiabatisch.

Gebäudestockwerk anpassen
:   Ein Teil, der mehr als 0,5 m über dem Boden des ursprünglichen Raums beginnt, erhält das Gebäudestockwerk anderer Räume
    auf dieser Höhe, sonst ein neues (`Story 1` ‣ `Story 2`). Durch eine Wand geteilte Räume behalten ihr Stockwerk.

Neue thermische Zone
:   Dem neuen Raum eine eigene thermische Zone geben, benannt wie der Raum und mit den Einstellungen der ursprünglichen
    Zone. Ausschalten, um beide Teile in einer Zone zu lassen.

Ebene entfernen
:   Die Ebene danach löschen. Ausschalten, um sie noch einmal zu verwenden; vor dem Export dann zur
    [losen Geometrie](subsurface.md) verschieben. Oberflächen des Modells werden nie gelöscht.

Alle anderen Eigenschaften wie Raumtyp und Konstruktionssatz werden übernommen. Ein Raum, dessen Oberflächen an der Ebene
nicht geschlossen sind, wird nur geschnitten, nicht geteilt. Bleiben auf einer Seite getrennte Bereiche übrig, etwa bei
einem U-förmigen Raum, gehören sie weiterhin zu einem Raum.

## In neue Sammlung verbinden

Die Oberflächen des Modells kopieren und zu einem Mesh pro Raum, pro Geschoss oder für das ganze Modell verbinden, zum
Beispiel um die Form an andere Programme zu übergeben. Die Oberflächen selbst bleiben unverändert.

Die Kopien liegen in der Sammlung `Zonal - Joined Spaces`, `Zonal - Joined Storeys` oder `Zonal - Joined Model`. Sie
gehören nicht zum Energiemodell und werden nie nach OpenStudio exportiert. Ein erneuter Aufruf ersetzt die Kopien
gleichen Namens; eine umbenannte Kopie bleibt erhalten.

Ein Mesh pro
:   *Raum*, *Geschoss* oder *Modell*. Ein Geschoss besteht aus den Räumen mit demselben **Gebäudestockwerk**; Räume ohne
    Stockwerk werden ausgelassen.

Bereich
:   Das gesamte Modell oder die Räume mit einer ausgewählten Oberfläche.

Fenster und Türen
:   Auch die Teiloberflächen kopieren. Sie liegen auf ihren Wänden: für ein geschlossenes Volumen ausschalten.

Innere Oberflächen
:   Die zugeordneten Oberflächen zwischen Räumen desselben Meshs kopieren; aus beiden Seiten wird eine Fläche.
    Ausschalten, um nur die Außenhülle zu behalten.

Verschattungsflächen
:   Auch die Verschattungsflächen kopieren.

Verschmelzungsabstand
:   Vertices, die näher beieinander liegen, werden verschmolzen, sodass die Flächen verbunden sind. 0 lässt sie getrennt.

## Attribute für ausgewählte Räume setzen

Werte jedem Raum zuweisen, der eine ausgewählte Oberfläche hat. Leere Felder bleiben unverändert.

Raumtyp, Thermische Zone, Gebäudestockwerk, Gebäudeeinheit, Konstruktionssatz
:   Die zuzuweisenden Werte, gewählt aus der [Namensbibliothek](../library/library.md).

Neue Thermische Zone pro Raum
:   Die Zone jedes Raums wie den Raum benennen.

<figure markdown="span">
  ![Zwei von drei Räumen über ihre Böden ausgewählt, nach Raumtyp eingefärbt.](../../img/modeling/attributes-1.webp)
  <figcaption>Zwei von drei Räumen über ihre Böden ausgewählt, nach Raumtyp eingefärbt.</figcaption>
</figure>

<figure markdown="span">
  ![Nach dem Setzen eines Büro-Raumtyps für die ausgewählten Räume: Nur diese ändern sich.](../../img/modeling/attributes-2.webp)
  <figcaption>Nach dem Setzen eines Büro-Raumtyps für die ausgewählten Räume: Nur diese ändern sich.</figcaption>
</figure>

## Zone pro Raum

Jedem Raum eine eigene Thermische Zone geben, benannt wie der Raum.

<figure markdown="span">
  ![Drei Räume ohne thermische Zone.](../../img/modeling/zone-per-space-1.webp)
  <figcaption>Drei Räume ohne thermische Zone.</figcaption>
</figure>

<figure markdown="span">
  ![Nach Zone pro Raum: Jeder Raum hat eine eigene Zone und Farbe.](../../img/modeling/zone-per-space-2.webp)
  <figcaption>Nach Zone pro Raum: Jeder Raum hat eine eigene Zone und Farbe.</figcaption>
</figure>
