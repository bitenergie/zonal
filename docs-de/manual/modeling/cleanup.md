# Bereinigen

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Modus
    :   Object Mode und Edit Mode

    Panel
    :   Seitenleiste ‣ Zonal ‣ Modellierung ‣ Bereinigen, im Edit Mode Seitenleiste ‣ Zonal ‣ Mesh-Werkzeuge ‣ Bereinigen

Befehle, die Geometrie reparieren und vereinfachen. [Räume neu aufbauen](#rebuild-rooms) repariert ein ganzes Modell
auf einmal; die anderen vier beheben je eine Art von Problem, zum Beispiel bevor Sie
[Oberflächen zuordnen](surface.md#surface-matching).

- Im **Object Mode** wirken sie auf ganze Räume: Wählen Sie eine beliebige Oberfläche eines Raums, und Boden, Wände
  und Dach werden gemeinsam bereinigt. Ausgewählte Meshes mit mehreren Flächen, die noch keine Oberflächen sind, etwa
  ein Grundriss, werden direkt bereinigt.
- Im **Edit Mode** wirken sie auf die ausgewählten Flächen, ohne Auswahl auf alle Flächen.

[Mesh-Werkzeuge ‣ Bereinigen](../mesh-tools/cleanup.md) zeigt in Vorher-Nachher-Bildern, was *Löcher entfernen*,
*Koplanare Flächen verbinden*, *Selbstüberschneidungen entfernen* und *Kurze Segmente entfernen* bewirken.

Der *Raumumriss* ist der Umriss des Bodens. In einem flachen Grundriss ist jede Fläche ein Raum.

## Modell prüfen { #check-model }

*Nur im Object Mode*, im Panel *Modellierung ‣ Modell prüfen* über *Bereinigen*. Listet auf, was an den Räumen nicht
stimmt, auf Wunsch auch, was ein Dateiformat aus dem Modell macht, und ändert nichts. Nach einem Import hilft es zu entscheiden, welcher Befehl nötig ist, und danach, ob er
geholfen hat.

Ein Klick auf eine Zeile wählt die betroffenen Oberflächen aus; der Text unter der Liste erklärt das Problem und nennt
eine Abhilfe. Das Filterfeld der Liste sucht in Problemen und Raumnamen. Zuerst kommen Fehler, dann Warnungen, dann
Hinweise, die bei *Räume ohne Probleme* nicht mitzählen.

Prüfen für
:   *Blender-Modell* prüft die Räume, wie sie in Blender sind; das geht schnell. *OpenStudio*, *EnergyPlus*, *gbXML* und
    *SDD* erzeugen zusätzlich das Modell wie beim Export und befragen OpenStudio dazu, siehe
    [Dateiformate](#check-model-formats). Es wird keine Datei gespeichert.

Mit importierter gbXML vergleichen
:   Erscheint, wenn die Szene aus einer gbXML-Datei Raumhüllen oder Oberflächen mit demselben Raum auf beiden Seiten
    enthält. Listet auch auf, wo die Räume von dieser Datei abweichen, mit *(gbXML)* markiert. Standardmäßig aus: Die
    Datei ändert sich nicht mit, wenn das Modell bearbeitet oder repariert wird, jede Änderung gälte also als
    Abweichung.

Spaltweite
:   Wände bis zu diesem Abstand von der Bodenkante gelten als daneben, nicht als fehlend.

| Problem | Bedeutung |
| --- | --- |
| Mesh mit mehreren Flächen | Die Raumprüfungen überspringen ein solches Mesh, und was in seinem Raum fehlt, wird nicht aufgeführt. [Flächen trennen](surface.md) verwenden. |
| Kein Boden und kein Dach | Der Raum hat nur Wände. |
| Dach fehlt, Boden fehlt | Über einem Teil des Bodens ist nichts, oder umgekehrt. Ihre Flächen im Grundriss müssen übereinstimmen, auch unter einem geneigten Dach. Der Text sagt, ob ein Nachbarraum das fehlende Stück hat, oder beim Vergleich mit der gbXML-Datei deren Raumhülle. |
| Wand fehlt | Eine Bodenkante ohne Wand innerhalb der *Spaltweite*. Länge in Metern. |
| Lücken im Boden | Schmale Lücken zwischen den Stücken eines Bodens. |
| Wände neben der Bodenkante | Boden und Wände enden an verschiedenen Seiten einer dicken Wand. |
| Falsch ausgerichtet | Böden, die nach oben zeigen, oder Dächer und Decken, die nach unten zeigen. |
| Oberflächen übereinander | Der Raum hat zwei Oberflächen am selben Ort, ihre Fläche zählt also doppelt. |
| Räume überschneiden sich | Zwei Räume liegen am selben Ort. |
| Bodenfläche weicht ab (gbXML) | Der Raum und seine Hülle in der gbXML-Datei bedecken im Grundriss verschiedene Flächen, mehr als 10 % Abweichung. Streifen entlang der Wände bis zur *Spaltweite* plus 10 cm zählen nicht. |
| Nachbarn nicht zugeordnet | Oberflächen zweier Räume liegen aneinander, sind aber nicht [zugeordnet](surface.md#surface-matching). |
| Zugeordnete Oberflächen passen nicht | Sie sind verschieden groß, oder nur eine verweist auf die andere. |
| Öffnung ohne Gegenstück | Ein Fenster oder eine Tür in einer inneren Oberfläche hat keines auf der anderen Seite. |
| Öffnung passt nicht in ihre Wand | Sie hat keine Wand, ragt über sie hinaus oder ist größer. |
| Gleicher Raum auf beiden Seiten (gbXML) | Siehe [gbXML](../file.md#gbxml-same-room): als *Adiabatic* importiert, für eine echte Außenfläche *Outdoors* einstellen. |

Weniger als 2 % der Bodenfläche oder des Umrisses eines Raums werden nicht aufgeführt. *Gleicher Raum auf beiden
Seiten* zählt bei *Räume ohne Probleme* nicht mit: Der Raum ist geschlossen, nur seine Randbedingung ist zu entscheiden.

### Dateiformate { #check-model-formats }

Diese Probleme kommen hinzu, wenn unter *Prüfen für* ein Dateiformat gewählt ist. Texte von OpenStudio sind englisch.

| Problem | Geprüft für | Bedeutung |
| --- | --- | --- |
| Prüfung abgebrochen | alle | OpenStudio fehlt oder konnte das Modell nicht erzeugen; der Text nennt den Grund. |
| Raum eventuell offen | alle | Die Oberflächen schließen den Raum nicht, obwohl die Prüfungen oben keinen Grund fanden. |
| Oberfläche zeigt in den Raum | alle | Eine Wand mit der Außenseite nach innen. Ihre Normalen umdrehen. |
| Vom Export geändert | alle | Der Export repariert die Oberfläche oder lässt sie weg. |
| Ungültiges Objekt | alle | OpenStudio findet einen fehlenden oder falschen Wert. |
| Oberfläche doppelt, Winzige Oberfläche | alle | Zwei Oberflächen mit denselben Ecken; weniger als 0,1 m². |
| Mehr als 25 Ecken | alle | Nur ein Hinweis: Schatten brauchen lange zum Berechnen. |
| Keine Konstruktion | alle außer SDD | Weder die Oberfläche noch die [Vorlage](../library/index.md) gibt eine vor. EnergyPlus und das gbXML-Schema verlangen sie. |
| Keine thermische Zone | alle außer gbXML | EnergyPlus lässt den Raum weg. |
| Kein Gebäudestockwerk | SDD | OpenStudio lässt den Raum in der Datei weg. |
| Konstruktion ohne Schichten | EnergyPlus | Die Konstruktion gibt es nur als Namen, etwa durch *Platzhalter-Konstruktionen*. |
| Zugeordnete Oberflächen mit verschiedenen Ecken | EnergyPlus | EnergyPlus bricht ab, wenn die Zahl der Ecken verschieden ist. |
| Keine Wetterdatei, Keine Auslegungstage | EnergyPlus | Nötig zum Simulieren, nicht zum Schreiben der Datei. Beide Dateien im [OpenStudio-Inspektor](../inspector/properties.md) wählen. |
| HLK-Anlage | alle | Ein Problem der HLK-Anlagen im Node-Editor. [*Anlage prüfen*](../hvac/check-export.md#check-system) markiert dort die Nodes. |
| Meldung des Übersetzers | alle außer OpenStudio | Was OpenStudio beim Schreiben der Datei meldet. |
| Nicht in der Datei | SDD | OpenStudio schreibt diese Oberfläche nicht, etwa Innentrennwände. |

## Räume neu aufbauen { #rebuild-rooms }

*Nur im Object Mode.* Ersetzt die Oberflächen jedes Raums durch neue, die aus seinem Bodenumriss und den Höhen von
Boden und Decke erzeugt werden. Für importierte Modelle mit Spalten zwischen Räumen, Löchern, versetzten oder
triangulierten Flächen.

1. Die gbXML-Datei [importieren](../file.md).
2. Von jedem neu aufzubauenden Raum eine Oberfläche auswählen und **Räume neu aufbauen** drücken. Für das ganze Modell
   alles auswählen oder im Redo-Panel den Bereich auf das gesamte Modell stellen; große Modelle brauchen eine Weile.
3. Die ausgewählt bleibenden Räume und *Datei ‣ Fehler und Warnungen anzeigen* prüfen.

Wände, die näher als die *Spaltweite* liegen, kommen auf eine Linie in der Mitte zwischen den beiden Räumen und
erhalten gemeinsame Ecken. Eine Decke knapp unter dem nächsten Geschoss wird bis dorthin angehoben, andere Decken
mit weniger als 2 cm Höhenunterschied kommen auf dieselbe Höhe. Danach werden die
neuen Oberflächen [zugeordnet](surface.md#surface-matching). Konstruktion und Randbedingung stammen von der nächsten
alten Oberfläche mit gleicher Ausrichtung (eine überwiegend außen liegende Wand bleibt eine Außenwand, auch wenn eine
Stütze in ihr *Adiabatic* ist); Fenster und Türen werden auf die neuen Wände gesetzt, auch auf die eines
anderen Raums, wenn der eigene dort keine hat. Sie dürfen dabei bis zur *Spaltweite*, mindestens aber 1 m, von dieser
Wand entfernt liegen. Teilt das Zuordnen eine Wand, wandern ihre Fenster und Türen zu dem Teil, in dem sie liegen.
Eine Wand, die nur unten im Erdreich liegt, wird dort geteilt, wo die alten Wände gegen Erdreich enden: Der untere Teil
bleibt *Ground*, der obere erhält die Randbedingung der Wände dort.
Ein Außenfenster oder eine Außentür, die so keine Wand findet, etwa in einer Zickzackfassade, der der Boden in der Datei
nicht folgt, kommt auf die nächste Außenwand des eigenen Raums: höchstens 2 m entfernt, um höchstens 30° gedreht und
ohne andere Fenster zu überdecken. Die Größe bleibt; *Fehler und Warnungen anzeigen* führt jedes davon auf. Was auch
dort keinen Platz hat, kommt in die [lose Geometrie](subsurface.md).
Ein Fenster oder eine Tür zwischen zwei Räumen wird mit dem Gegenstück auf der anderen Seite verbunden; fehlt es, wird es
erzeugt. Verschiedene, die sich von beiden Seiten überlappen, werden vorher beschnitten, siehe unten.

Ein Raum, dessen Boden oder Decke auf mehreren Höhen liegt, etwa ein Saal mit niedrigerem Nebenbereich, wird aus Teilen
mit je einer Boden- und Deckenhöhe erzeugt und zu einem geschlossenen Raum verbunden. Höhenunterschiede bis 0,3 m
werden ausgeglichen. Unter einem geneigten Dach kann nur der Boden mehrere Höhen haben. Voraussetzung sind waagerechte
Böden und senkrechte Wände; ergeben die Teile keinen geschlossenen Raum, erhält er eine Boden- und eine Deckenhöhe.

Manche Dateien zählen den Luftraum eines hohen Raums doppelt, nämlich auch als Teil der Galerie daneben. Ein Teil eines
Raums mit mehreren Höhen, der zu mindestens 85 % in einem anderen Raum liegt, wird weggelassen; *Fehler und Warnungen
anzeigen* weist darauf hin.

Wände, die in der Datei getrennt sind, können zu einer Wand werden, auf der sich Fenster und Türen dann überlappen. Das
größere bleibt, das kleinere verliert den gemeinsamen Teil oder entfällt, wenn nichts Brauchbares übrig bleibt.

Mit den Raumhüllen einer gbXML-Datei rücken die Wände zuerst auf die ursprünglichen Wände daneben, die sich zwei Räume
teilen; so treffen sich auch gebogene Wände benachbarter Räume. Die Bodenflächen reichen dann bis zu diesen Wänden und
sind größer als in den Hüllen.

Bei einem weiteren Aufruf bleiben Wände, die sich zwei neu aufgebaute Räume bereits teilen, an ihrer Stelle. Um mehr
Wände zu verbinden, eine größere *Spaltweite* als beim letzten Mal wählen.

Spaltweite
:   Wände sowie Decken unter Böden, die näher als dieser Wert liegen, werden verbunden. Etwa die Dicke der dicksten
    Wand.

Scope
:   Die Räume mit einer ausgewählten Oberfläche (Standard) oder das gesamte Modell. Benachbarte Räume zusammen
    auswählen, damit ihre Wände verbunden werden.

Umrisse aus
:   *Hüllgeometrie* nutzt die Raumhüllen, die eine gbXML-Datei neben ihren Oberflächen enthält; sie sind meist viel
    sauberer. *Oberflächen* geht von den Oberflächen in der Szene aus, etwa nach eigenen Änderungen oder bei Modellen
    aus anderen Formaten.

Flächenschwellwert, Segmentlänge
:   Wie bei Löcher entfernen und Kurze Segmente entfernen.

Leere Bereiche füllen
:   Legt für jeden Bereich, den die Räume eines Geschosses umschließen, der aber zu keinem Raum gehört, einen Raum mit
    dem Namen *Empty Area 1*, *2*, … an, etwa für einen Schacht oder einen Flur, der in der Datei fehlt. Standardmäßig
    eingeschaltet.

    - Bereiche, die schmaler als die *Spaltweite* oder kleiner als der *Flächenschwellwert* sind, kommen zu einem Raum
      daneben.
    - Ein Bereich, an dem Fenster liegen und über dem keine Räume sind, gilt als Innenhof und bleibt offen, außer er
      ist kleiner als der Wert *Kleinster Innenhof*.
    - Fenster und Türen zu einem neuen Raum werden zu inneren, mit einem zugeordneten Gegenstück auf dessen Seite.
    - Bereiche am Gebäuderand und unter geneigten Dächern werden nicht gefüllt.

    Haben die Räume daneben thermische Zonen, bekommt jeder neue Raum eine eigene, ohne Heizung und Kühlung.

    Die neuen Räume bleiben ausgewählt: Jeden prüfen und ihm einen Raumtyp geben oder ihn löschen.
    *Datei ‣ Fehler und Warnungen anzeigen* listet sie auf, ebenso offen gelassene Bereiche und Räume, die sich
    überlappen.

Kleinster Innenhof
:   Leere Bereiche mit weniger Fläche, standardmäßig 15 m², werden auch dann gefüllt, wenn Fenster an ihnen liegen.

Geneigte Dächer bleiben erhalten: Die Wände folgen ihnen. Ein Dach mit höchstens 10 cm Höhenunterschied wird zu einer
waagerechten Decke auf Höhe seines höchsten Punkts. Leicht geneigte Wände werden senkrecht gestellt.

Ein Raum bleibt unverändert, wenn er keine Bodenfläche hat (etwa ein Wandhohlraum), sein Boden geneigt ist, sein Dach zu
komplex zum Schließen ist oder der in seiner Hülle gefundene Umriss weder zur angegebenen Bodenfläche noch zum angegebenen Volumen der Datei passt.
Er wird wieder mit seinen bisherigen Nachbarn verbunden, über Lücken bis 45 cm hinweg: Seine Flächen bleiben an ihrem
Platz und werden nur geteilt. Innenflächen ohne Partner werden auf *Adiabatic* gesetzt.

!!! note "Hinweis"

    Wände wandern in die Mitte zwischen zwei Räumen, Bodenflächen ändern sich daher, meist um wenige Prozent.
    Rückgängig stellt die importierten Oberflächen wieder her.

<figure markdown="span">
  ![Zwei Räume mit einer Spalte dazwischen.](../../img/modeling/rebuild-gap-1.webp)
  <figcaption>Zwei Räume mit einer Spalte dazwischen.</figcaption>
</figure>

<figure markdown="span">
  ![Die neu aufgebauten Räume teilen sich eine Linie, die Wände sind zugeordnet.](../../img/modeling/rebuild-gap-2.webp)
  <figcaption>Die neu aufgebauten Räume teilen sich eine Linie, die Wände sind zugeordnet.</figcaption>
</figure>

### Beispiel: ein ganzes Gebäude

Eine große Beispiel-gbXML-Datei einer Firmenzentrale, mit dem *Bereich* auf dem gesamten Modell neu aufgebaut: Alle
76 Räume werden neu aufgebaut. Aus Wandstücken mit Spalten dazwischen werden durchgehende Wände.

<figure markdown="span">
  ![Die importierte Datei, Dächer und Decken ausgeblendet: Die Außenwände sind einzelne Stücke.](../../img/modeling/rebuild-example-1.webp)
  <figcaption>Die importierte Datei, Dächer und Decken ausgeblendet: Die Außenwände sind einzelne Stücke.</figcaption>
</figure>

<figure markdown="span">
  ![Nach Räume neu aufbauen: Die Außenwände sind geschlossen.](../../img/modeling/rebuild-example-2.webp)
  <figcaption>Nach Räume neu aufbauen: Die Außenwände sind geschlossen.</figcaption>
</figure>

## Wände ausrichten { #align-walls }

*Nur im Object Mode.* Verschiebt die Wände benachbarter Räume auf gemeinsame Linien, damit sie zugeordnet werden können.
Anders als [Räume neu aufbauen](#rebuild-rooms) bleiben die vorhandenen Oberflächen mit Namen, Eigenschaften und Fenstern
erhalten; nur ihre Eckpunkte werden verschoben.

Wände verschiedener Räume, die sich näher als die *Spaltweite* gegenüberstehen, kommen auf eine Linie; bereits passende
Wände bleiben, wo sie sind. Eine Wand wird immer als Ganzes verschoben: Bis zu 15° schräge Wände werden verbunden, ohne
dass eine leicht verkantet zu ihrer Nachbarwand zurückbleibt. Steht der *Bereich* auf *Auswahl* (Standard),
bewegen sich die Räume mit einer ausgewählten Oberfläche, alle anderen bleiben stehen. Danach werden die Oberflächen
[zugeordnet](surface.md#surface-matching).

Eine Oberfläche, die zusammenfällt, etwa eine kurze Stufe zwischen zwei ausgerichteten Wänden, wird entfernt. Ein Raum,
dessen Oberflächen nicht eben blieben oder dessen Bodenfläche sich stark änderte, bleibt unverändert und wird unter
*Datei ‣ Fehler und Warnungen anzeigen* aufgeführt. Spalten zwischen einer Decke und dem Boden darüber werden nicht
geschlossen, und es werden keine Löcher gefüllt.

<figure markdown="span">
  ![Zwei Nachbarräume mit versetzten Wänden und einer Spalte.](../../img/modeling/align-walls-1.webp)
  <figcaption>Zwei Nachbarräume mit versetzten Wänden und einer Spalte.</figcaption>
</figure>

<figure markdown="span">
  ![Die gegenüberliegenden Wände liegen auf einer Linie.](../../img/modeling/align-walls-2.webp)
  <figcaption>Die gegenüberliegenden Wände liegen auf einer Linie.</figcaption>
</figure>

## Dachlücken schließen { #close-roof-gaps }

*Nur im Object Mode.* Für Böden, Decken und Dächer, die vor richtigen Wänden enden oder zwischen zwei Teilen einen
Streifen offen lassen. Ihre Kanten rücken auf die parallele Wand des Raums daneben oder treffen das gegenüberliegende
Teil in der Mitte; ein geneigtes Dach behält seine Neigung. Die Wände bleiben stehen. Danach werden die Oberflächen
[zugeordnet](surface.md#surface-matching).

Lücken, die breiter als die *Spaltweite* sind, fehlende Oberflächen und senkrechte Spalten zwischen Wand und Dach werden
nicht geschlossen.

<figure markdown="span">
  ![Ein Dach, das vor zwei Wänden endet.](../../img/modeling/roof-gaps-1.webp)
  <figcaption>Ein Dach, das vor zwei Wänden endet.</figcaption>
</figure>

<figure markdown="span">
  ![Das Dach reicht bis an die Wände.](../../img/modeling/roof-gaps-2.webp)
  <figcaption>Das Dach reicht bis an die Wände.</figcaption>
</figure>

<figure markdown="span">
  ![Ein offener Streifen zwischen zwei Dachteilen.](../../img/modeling/roof-strip-1.webp)
  <figcaption>Ein offener Streifen zwischen zwei Dachteilen.</figcaption>
</figure>

<figure markdown="span">
  ![Die beiden Teile treffen sich in der Mitte.](../../img/modeling/roof-strip-2.webp)
  <figcaption>Die beiden Teile treffen sich in der Mitte.</figcaption>
</figure>

## Außenhülle erzeugen { #extract-exterior-shell }

*Nur im Object Mode.* Erzeugt ein geschlossenes Mesh um das Gebäude: Außenwände, Dächer und unterste Böden als große
Flächen, ohne Innenwände, Zwischendecken und Wandstärken. Damit prüfen Sie das Gebäudevolumen oder erhalten ein
leichtes Modell für andere Programme. Die Räume werden nicht verändert.

Wählen Sie eine Oberfläche jedes Raums, oder stellen Sie *Bereich* im Redo-Panel auf *Gesamtes Modell*. Das Mesh liegt
in der Collection *Zonal - Exterior Shell*, die nie nach OpenStudio exportiert wird. Es liegt auf den Außenwänden:
Blenden Sie die Räume aus, um es zu sehen. Ein erneuter Aufruf ersetzt es.

Kleinster Innenhof
:   Löcher im Gebäude mit weniger Fläche werden in jedem Geschoss gefüllt, voreingestellt sind 15 m². Größere gelten
    als Innenhof, Atrium oder Lichtschacht und bleiben offen. Spalte, die schmaler als die *Spaltweite* sind, werden
    ebenfalls gefüllt, auch wenn sie am Gebäuderand offen sind.

Die übrigen Optionen sind die von [Räume neu aufbauen](#rebuild-rooms), und die Räume werden zuerst auf dieselbe Weise
ausgerichtet. Rundum, auch von oben und unten, geschlossene Hohlräume werden immer Teil des Gebäudes.
Räume, die *Räume neu aufbauen* unverändert lässt, werden so verwendet, wie sie sind, soweit sie Boden und Decke haben;
*Datei ‣ Fehler und Warnungen anzeigen* listet die übrigen auf.

!!! note "Hinweis"

    Die Hülle folgt den Umrissen der Räume, nicht der Außenseite dicker Wände. Fenster, Verschattungsflächen und
    Dachüberstände gehören nicht dazu.

## Löcher entfernen

Entfernt Löcher in einem Raum, die kleiner als eine bestimmte Fläche sind, samt den Wänden darin. Damit entfernen Sie
Stützen- und Schachtaussparungen.

Flächenschwellwert
:   Die Höchstfläche eines Lochs, unterhalb derer es entfernt wird.

## Koplanare Flächen verbinden

Verbindet koplanare Wände, Böden und Dächer und entfernt kollineare Vertices aus dem Raumumriss. Oberflächen mit
unterschiedlichem Oberflächentyp, unterschiedlicher Randbedingung oder Konstruktion werden nicht verbunden.
Zugeordnete Oberflächen werden nur verbunden, wenn sie an denselben Raum grenzen und sich die Oberflächen auf der anderen
Seite genauso verbinden lassen; wählen Sie deshalb beide Räume aus. Sie bleiben einander zugeordnet.
Fenster und Türen bleiben unverändert und wandern zur verbundenen Wand. Wandstücke um ein Fenster werden zu einer Wand;
eine Wand mit ausgeschnittener Öffnung bleibt unverändert.

Winkeltoleranz
:   Flächen, die sich in einem kleineren Winkel treffen, gelten als koplanar.

## Selbstüberschneidungen entfernen

Teilt einen Raumumriss dort, wo er sich selbst kreuzt, und behält nur den flächengrößten Teil. Die Wände folgen.

## Kurze Segmente entfernen

Entfernt Segmente des Raumumrisses, die kürzer als eine bestimmte Länge sind, etwa die Aussparung um eine Stütze.

- Eine U-förmige Aussparung oder Ausbuchtung, die nicht tiefer als die Segmentlänge ist, wird auf die Wände daneben
  projiziert, unabhängig von ihrer Breite. Ein Schlitz, der schmaler als die Segmentlänge ist, wird geschlossen.
- Eine Stufe zwischen zwei parallelen Wänden verschwindet, indem die innere Wand auf die Linie der äußeren rückt.
- Sonst werden die Nachbarwände verlängert, bis sie sich in einer Ecke treffen.

Ein Umriss mit weniger als drei längeren Segmenten bleibt unverändert.

Segmentlänge
:   Die Höchstlänge eines Segments, unterhalb derer es entfernt wird.

Koplanare Wände behalten
:   Koplanare Wände im Ergebnis getrennt lassen. Sonst werden sie wie mit *Koplanare Flächen verbinden* verbunden.

## Was mit den Oberflächen geschieht

Eine Oberfläche, die erhalten bleibt, behält Namen und Einstellungen. Geänderte oder entfernte Oberflächen, die nicht
mehr zu ihrem Gegenstück passen, sind nicht mehr zugeordnet: Führen Sie [**Zuordnen**](surface.md#surface-matching) erneut aus. Fenster und Türen wandern zu der
Oberfläche, die sie jetzt enthält. Passen sie auf keine Oberfläche mehr, werden sie in die Sammlung für
[lose Geometrie](subsurface.md) verschoben.

Jeder Befehl hat außerdem eine *Toleranz* in *Adjust Last Operation*: Vertices, die näher beieinander liegen, gelten
als derselbe Punkt.
