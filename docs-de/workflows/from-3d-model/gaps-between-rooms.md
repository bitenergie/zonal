# Lücken zwischen Räumen

Importierte Modelle lassen oft die Wanddicke zwischen zwei Räumen offen oder haben Wände, die nicht fluchten. Solche Wände
lassen sich nicht zuordnen. Zwei Befehle reparieren das:

| Befehl | Verwenden, wenn |
| --- | --- |
| **Räume neu aufbauen** | die Oberflächen ersetzt werden dürfen: Sie werden aus Grundrissumriss und Höhen neu gebaut |
| **Wände ausrichten** | die Oberflächen Namen, Eigenschaften und Fenster behalten müssen: Nur ihre Ecken wandern |

## Räume neu aufbauen { #rebuild-rooms }

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/gaps-1.mp4"></video>

1. Die Räume auswählen (++a++ für alle).
2. Auf [**Räume neu aufbauen**](../../manual/modeling/cleanup.md#rebuild-rooms) klicken (*Modellierung > Bereinigen*).
3. Die beiden Wände liegen nun auf einer Linie, in der Mitte zwischen den Räumen, und sind zugeordnet.

## Wände ausrichten { #align-walls }

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/gaps-2.mp4"></video>

1. Die Räume auswählen, die sich bewegen dürfen. Räume ohne ausgewählte Oberfläche bleiben, wo sie sind.
2. Auf [**Wände ausrichten**](../../manual/modeling/cleanup.md#align-walls) klicken.

Beide Befehle verbinden Wände, die näher beieinander liegen als die **Spaltweite** (standardmäßig 0.45 m, in
*Adjust Last Operation*): Stellen Sie sie etwa auf die Dicke Ihrer dicksten Wand. Räume, die ein Befehl unverändert lässt,
stehen unter *File > Fehler und Warnungen anzeigen*.
