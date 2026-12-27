# 2D-Werkzeuge

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Modus
    :   Edit Mode

    Panel
    :   Seitenleiste ‣ Zonal ‣ Mesh-Werkzeuge ‣ 2D-Werkzeuge

Die Werkzeuge arbeiten in der XY-Ebene der Welt. Führen Sie zuerst [Abflachen](#flatten) mit der Ebene *XY* aus, wenn das Mesh nicht flach ist.

Jedes Werkzeug außer *Abflachen* hat unter *Letzte Operation anpassen* eine **Toleranz**.

## Alle Kanten schneiden

Die ausgewählten Kanten dort teilen, wo sie sich kreuzen, ein Vertex auf einer anderen Kante liegt und sie sich überlappen.

![Zwei schräge Linien kreuzen eine waagerechte Linie, vor und nach dem Teilen der Kanten an den Kreuzungen](../../img/reference/mesh_intersection.png)

## T-Trimmen

Die ausgewählten Kanten bis zur Linie der **aktiven** Kante verlängern oder kürzen und diese dort teilen.

Die Kanten müssen sich nicht berühren. Reicht die aktive Kante nicht bis zum Treffpunkt, wird sie verlängert. Eine
ausgewählte Kante in einer Linie mit der aktiven wird ebenfalls verlängert, wenn der Treffpunkt in der Lücke zwischen
beiden liegt. So wird aus drei getrennten Kanten ein T-Anschluss.

Die Kanten dürfen in verschiedenen Objekten im Edit Mode liegen. Enden im selben Objekt werden verbunden, Enden in einem
anderen Objekt an dieselbe Stelle verschoben.

![Eine senkrechte Linie, bis zur aktiven waagerechten Linie verlängert, die dort geteilt wird](../../img/reference/mesh_t-trim.png)

## L-Trimmen

Zwei ausgewählte Kanten bis zu ihrer gemeinsamen Ecke verlängern oder kürzen.

Die zwei Kanten dürfen in verschiedenen Objekten liegen. Bei mehreren Objekten im Edit Mode können Sie auch in jedem
Objekt zwei Kanten auswählen; jedes Objekt erhält dann seine eigene Ecke.

![Eine waagerechte und eine senkrechte Linie, an ihrer gemeinsamen Ecke verbunden](../../img/reference/mesh_l-trim.png)

## Mittelkante

Zwischen jedem Paar paralleler ausgewählter Kanten eine Kante in der Mitte erstellen, über die Länge, auf der sie sich überlappen.

Max. Abstand
:   Weiter entfernte Kanten ignorieren (0 = beliebig).

Winkel
:   Kanten innerhalb dieses Winkels gelten als parallel.

Originale löschen
:   Die beiden Quellkanten entfernen.

![Die beiden langen Seiten eines schmalen Rechtecks, ersetzt durch eine Kante in der Mitte zwischen ihnen](../../img/reference/mesh_center-edge.png)

## Flächen aus Kanten erstellen

Die ausgewählten Kanten an ihren Schnittpunkten teilen und jede geschlossene Zelle mit einer Fläche füllen. Die Flächen überlappen sich nicht,
und lose Kanten werden ignoriert.

![Ein L-förmiger Kantenumriss, vor und nach dem Füllen seiner geschlossenen Zellen mit Flächen](../../img/reference/mesh_face-from-edge.png)

## Offene Kanten verlängern

Das freie Ende einer ausgewählten Kante verlängern, bis es eine andere ausgewählte Kante trifft.

Max. Länge
:   Längste Verlängerung.

![Kurze Innenlinien eines L-förmigen Grundrisses, vor und nach dem Verlängern bis zu den Nachbarkanten](../../img/reference/mesh_extend-open-edges.png)

## Abflachen

Die ausgewählten Vertices (alle, wenn keine ausgewählt sind) entlang einer Normalen in eine Ebene verschieben.

Ebene
:   *Auswahl*: Normale des umschließenden Rechtecks (Ausgleichsebene) der ausgewählten Vertices. *Aktive Kante*: die
    senkrechte Ebene entlang der aktiven Kante. *XY*, *XZ*, *YZ*: die Weltebenen.

Referenz
:   Wo die Ebene liegt. *Mitte*: zwischen den äußersten Vertices. *Mittelwert*: Mittelwert aller Vertices. *Aktiv*:
    der aktive Vertex, die aktive Kante oder Fläche. *Vorne* / *Hinten*: der äußerste Vertex zum Betrachter der
    Ansicht Oben (XY), Vorne (XZ) oder Rechts (YZ) hin / von ihm weg; andere Ebenen verwenden die Ansicht, die ihrer
    Normalen am nächsten liegt. *Wert*: eine vorgegebene Position.

Position
:   Abstand der Ebene vom Weltursprung (nur bei *Wert*).

![Ein geneigtes Mesh, vor und nach dem Setzen seiner Vertices auf dieselbe Höhe](../../img/reference/mesh_flatten_to-xy.png)
