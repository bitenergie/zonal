# Open roofs

The walls are right, but a floor, ceiling or roof stops short of them, or a strip is left open between two pieces.
[**Close Roof Gaps**](../../manual/modeling/cleanup.md#close-roof-gaps) moves only those edges; the walls stay.

## A roof that stops short of the walls

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/roofs-1.mp4"></video>

1. Select the rooms.
2. Click **Close Roof Gaps** (*Modeling > Cleanup*). The roof edges move onto the walls.

## A strip between two roof pieces

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/roofs-2.mp4"></video>

The same command: the two pieces meet halfway.

Gaps wider than **Gap Distance** (0.45 m by default) stay open. Missing surfaces and vertical gaps between walls and
roof are not closed either; draw those, or use [**Rebuild Rooms**](gaps-between-rooms.md#rebuild-rooms).
