# 2D-Werkzeuge

!!! reference "Referenz"

    Editor
    :   3D-Viewport

    Modus
    :   Edit Mode

    Panel
    :   Seitenleiste ‣ Zonal ‣ Mesh-Werkzeuge ‣ 2D-Werkzeuge

Die Werkzeuge arbeiten in der XY-Ebene der Welt. Führen Sie zuerst [Auf XY abflachen](#flatten-to-xy) aus, wenn das Mesh nicht flach ist.

Jedes Werkzeug außer *Auf XY abflachen* hat unter *Letzte Operation anpassen* eine **Toleranz**.

## Alle Kanten schneiden

Die ausgewählten Kanten dort teilen, wo sie sich kreuzen, ein Vertex auf einer anderen Kante liegt und sie sich überlappen.

![Zwei schräge Linien kreuzen eine waagerechte Linie, vor und nach dem Teilen der Kanten an den Kreuzungen](../../img/reference/mesh_intersection.png)

## T-Trimmen

Die ausgewählten Kanten bis zur **aktiven** Kante verlängern oder kürzen und diese dort teilen.

![Eine senkrechte Linie, bis zur aktiven waagerechten Linie verlängert, die dort geteilt wird](../../img/reference/mesh_t-trim.png)

## L-Trimmen

Genau zwei ausgewählte Kanten bis zu ihrer gemeinsamen Ecke verlängern oder kürzen.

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

## Auf XY abflachen

Das Welt-Z der ausgewählten Vertices (alle, wenn keine ausgewählt sind) auf einen Wert setzen.

Z
:   Welthöhe.

Aktiven Vertex verwenden
:   Z vom aktiven Vertex übernehmen.

![Ein geneigtes Mesh, vor und nach dem Setzen seiner Vertices auf dieselbe Höhe](../../img/reference/mesh_flatten_to-xy.png)
