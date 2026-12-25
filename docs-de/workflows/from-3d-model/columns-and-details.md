# Stützen und kleine Details

Stützen, Schächte und kleine Nischen bringen viele Oberflächen, die am Energieergebnis kaum etwas ändern, aber die
Simulation verlangsamen. Wählen Sie den Raum aus und führen Sie den passenden Befehl aus (*Modellierung > Bereinigen*).
Die Räume in den Videos haben keine Decke, damit man hineinsehen kann.

## Eine Stütze in einem Raum

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/details-1.mp4"></video>

[**Löcher entfernen**](../../manual/modeling/cleanup.md#remove-holes) entfernt Löcher, die kleiner sind als der
**Flächenschwellwert** (standardmäßig 1 m²), samt den Wänden darin.

## Eine Nische in einer Wand

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/details-2.mp4"></video>

[**Kurze Segmente entfernen**](../../manual/modeling/cleanup.md#remove-short-segments) entfernt Umrisssegmente, die kürzer
sind als die **Segmentlänge** (standardmäßig 0.2 m). Eine flache Nische, zum Beispiel um eine Stütze in einer Wand, wird
zu einer geraden Wand.

## Wände, die sich kreuzen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/details-3.mp4"></video>

[**Selbstüberschneidungen entfernen**](../../manual/modeling/cleanup.md#remove-self-intersections) teilt den Umriss dort,
wo er sich selbst kreuzt, und behält den größten Teil.

Führen Sie danach erneut [**Zuordnen**](../../manual/modeling/surface.md#surface-matching) aus.
