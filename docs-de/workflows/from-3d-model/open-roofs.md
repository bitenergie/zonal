# Offene Dächer

Die Wände stimmen, aber ein Boden, eine Decke oder ein Dach endet vor ihnen, oder zwischen zwei Teilen bleibt ein Streifen
offen. [**Dachlücken schließen**](../../manual/modeling/cleanup.md#close-roof-gaps) verschiebt nur diese Kanten; die Wände
bleiben.

## Ein Dach, das vor den Wänden endet

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/roofs-1.mp4"></video>

1. Die Räume auswählen.
2. Auf **Dachlücken schließen** klicken (*Modellierung > Bereinigen*). Die Dachkanten wandern auf die Wände.

## Ein Streifen zwischen zwei Dachteilen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/roofs-2.mp4"></video>

Derselbe Befehl: Die beiden Teile treffen sich in der Mitte.

Lücken, die breiter sind als die **Spaltweite** (standardmäßig 0.45 m), bleiben offen. Fehlende Oberflächen und
senkrechte Lücken zwischen Wänden und Dach werden ebenfalls nicht geschlossen; zeichnen Sie diese oder verwenden Sie
[**Räume neu aufbauen**](gaps-between-rooms.md#rebuild-rooms).
