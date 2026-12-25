# Triangulierte Meshes

OBJ, STL und viele CAD-Exporte zerschneiden jede Wand in Dreiecke. Verbinden Sie sie, bevor Sie Räume erstellen.

## 1. Die Dreiecke verbinden

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/mesh-1.mp4"></video>

1. Die Datei importieren und ihre Transformationen anwenden ([Schritt 3](../from-3d-model.md#3-import-and-check-units)).
   ++tab++ zeigt die Dreiecke.
2. Im Object Mode das Mesh auswählen und auf
   [**Koplanare Flächen verbinden**](../../manual/modeling/cleanup.md#join-coplanar-faces) klicken
   (*Modellierung > Bereinigen*). Jede Wand, der Boden und das Dach werden zu einer Fläche.

Bleiben Wände geteilt, die eben sein sollten, erhöhen Sie die **Winkeltoleranz** in *Adjust Last Operation*.

## 2. Den Raum erstellen

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/mesh-2.mp4"></video>

Auf [**Räume aus Mesh erstellen**](../../manual/modeling/spaces-groups.md#create-spaces-from-mesh) klicken
(*Modellierung > Räume & Gruppen*) und **OK** drücken.
