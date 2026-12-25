# Bereinigen

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Modus
    :   Edit Mode

    Panel
    :   Seitenleiste ‣ Zonal ‣ Mesh-Werkzeuge ‣ Bereinigen

Befehle, die ein Mesh reparieren und vereinfachen, etwa einen importierten Grundriss oder einen Raum, der noch ein
einziges Objekt ist. Sie wirken auf die ausgewählten Flächen, ohne Auswahl auf alle Flächen. Im Object Mode bereinigen
dieselben Befehle ganze Räume, siehe [Bereinigen in der Modellierung](../modeling/cleanup.md); dort stehen auch die
Befehle für ganze Modelle.

Der *Raumumriss* ist der Umriss des Bodens. In einem flachen Grundriss ist jede Fläche ein Raum. Die Räume in den
Bildern haben keine Decke, damit man hineinsehen kann.

Jeder Befehl hat außerdem eine *Toleranz* in *Adjust Last Operation*: Vertices, die näher beieinander liegen, gelten
als derselbe Punkt.

## Löcher entfernen

Entfernt Löcher, die kleiner als der *Flächenschwellwert* sind, samt den Wänden darin.

### Stütze in einem Raum

<figure markdown="span">
  ![Eine Stütze in einem Raum.](../../img/modeling/holes-column-1.webp)
  <figcaption>Eine Stütze in einem Raum.</figcaption>
</figure>

<figure markdown="span">
  ![Die Stütze und das Loch im Boden sind verschwunden.](../../img/modeling/holes-column-2.webp)
  <figcaption>Die Stütze und das Loch im Boden sind verschwunden.</figcaption>
</figure>

### Schachtöffnung in einem Grundriss

<figure markdown="span">
  ![Ein Grundriss mit einer Schachtöffnung.](../../img/modeling/holes-plan-1.webp)
  <figcaption>Ein Grundriss mit einer Schachtöffnung.</figcaption>
</figure>

<figure markdown="span">
  ![Die Öffnung ist gefüllt, der Grundriss ist eine Fläche.](../../img/modeling/holes-plan-2.webp)
  <figcaption>Die Öffnung ist gefüllt, der Grundriss ist eine Fläche.</figcaption>
</figure>

## Koplanare Flächen verbinden

Verbindet Flächen, die in einer Ebene liegen, und entfernt kollineare Vertices. Die *Winkeltoleranz* legt fest, wie
flach zwei Flächen zueinander sein müssen, um als koplanar zu gelten.

### Triangulierte Geometrie

<figure markdown="span">
  ![Ein importierter Raum aus Dreiecken.](../../img/modeling/join-triangles-1.webp)
  <figcaption>Ein importierter Raum aus Dreiecken.</figcaption>
</figure>

<figure markdown="span">
  ![Eine Fläche für den Boden und eine je Wand.](../../img/modeling/join-triangles-2.webp)
  <figcaption>Eine Fläche für den Boden und eine je Wand.</figcaption>
</figure>

### Überflüssige Vertices auf geraden Kanten

<figure markdown="span">
  ![Ein Bodenumriss mit Vertices mitten auf seinen geraden Seiten.](../../img/modeling/join-vertices-1.webp)
  <figcaption>Ein Bodenumriss mit Vertices mitten auf seinen geraden Seiten.</figcaption>
</figure>

<figure markdown="span">
  ![Nur die Ecken bleiben übrig.](../../img/modeling/join-vertices-2.webp)
  <figcaption>Nur die Ecken bleiben übrig.</figcaption>
</figure>

## Selbstüberschneidungen entfernen

Teilt einen Raumumriss dort, wo er sich selbst kreuzt, und behält nur den flächengrößten Teil. Die Wände folgen.

### Grundriss

<figure markdown="span">
  ![Ein Umriss, der sich selbst kreuzt, als Drahtgitter dargestellt.](../../img/modeling/intersections-plan-1.webp)
  <figcaption>Ein Umriss, der sich selbst kreuzt, als Drahtgitter dargestellt.</figcaption>
</figure>

<figure markdown="span">
  ![Die kleine Schleife ist abgeschnitten.](../../img/modeling/intersections-plan-2.webp)
  <figcaption>Die kleine Schleife ist abgeschnitten.</figcaption>
</figure>

### Raum mit Wänden

<figure markdown="span">
  ![Die Wände kreuzen sich und bilden eine kleine Schleife.](../../img/modeling/intersections-room-1.webp)
  <figcaption>Die Wände kreuzen sich und bilden eine kleine Schleife.</figcaption>
</figure>

<figure markdown="span">
  ![Die Wände der Schleife sind verschwunden.](../../img/modeling/intersections-room-2.webp)
  <figcaption>Die Wände der Schleife sind verschwunden.</figcaption>
</figure>

## Kurze Segmente entfernen

Entfernt Segmente des Raumumrisses, die kürzer als die *Segmentlänge* sind. *Koplanare Wände behalten* lässt Wände, die
auf einer Linie landen, getrennt, statt sie zu verbinden.

### Aussparung um eine Stütze

Eine U-förmige Aussparung oder Ausbuchtung, die nicht tiefer als die Segmentlänge ist, wird auf die Wände daneben
projiziert.

<figure markdown="span">
  ![Eine flache Aussparung in einer Wand.](../../img/modeling/segments-notch-1.webp)
  <figcaption>Eine flache Aussparung in einer Wand.</figcaption>
</figure>

<figure markdown="span">
  ![Eine gerade Wand.](../../img/modeling/segments-notch-2.webp)
  <figcaption>Eine gerade Wand.</figcaption>
</figure>

### Stufe zwischen zwei Wänden

Die innere Wand rückt auf die Linie der äußeren.

<figure markdown="span">
  ![Zwei parallele Wände mit einer kurzen Stufe dazwischen.](../../img/modeling/segments-step-1.webp)
  <figcaption>Zwei parallele Wände mit einer kurzen Stufe dazwischen.</figcaption>
</figure>

<figure markdown="span">
  ![Beide Wände liegen auf einer Linie.](../../img/modeling/segments-step-2.webp)
  <figcaption>Beide Wände liegen auf einer Linie.</figcaption>
</figure>

### Abgeschnittene Ecke

Die Nachbarwände werden verlängert, bis sie sich treffen.

<figure markdown="span">
  ![Eine Ecke, die eine kurze Wand abschneidet.](../../img/modeling/segments-corner-1.webp)
  <figcaption>Eine Ecke, die eine kurze Wand abschneidet.</figcaption>
</figure>

<figure markdown="span">
  ![Die beiden langen Wände treffen sich in einer Ecke.](../../img/modeling/segments-corner-2.webp)
  <figcaption>Die beiden langen Wände treffen sich in einer Ecke.</figcaption>
</figure>

### Schmaler Schlitz

<figure markdown="span">
  ![Ein Schlitz, der schmaler als die Segmentlänge ist.](../../img/modeling/segments-slot-1.webp)
  <figcaption>Ein Schlitz, der schmaler als die Segmentlänge ist.</figcaption>
</figure>

<figure markdown="span">
  ![Der Schlitz ist geschlossen.](../../img/modeling/segments-slot-2.webp)
  <figcaption>Der Schlitz ist geschlossen.</figcaption>
</figure>
