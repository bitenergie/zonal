# Gaps between rooms

Imported models often leave the wall thickness open between two rooms, or have walls that do not line up. Such walls
cannot be matched. Two commands repair this:

| Command | Use it when |
| --- | --- |
| **Rebuild Rooms** | the surfaces may be replaced: they are built anew from floor outline and heights |
| **Align Walls** | the surfaces must keep their names, properties and windows: only their corners move |

## Rebuild Rooms

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/gaps-1.mp4"></video>

1. Select the rooms (++a++ for all).
2. Click [**Rebuild Rooms**](../../manual/modeling/cleanup.md#rebuild-rooms) (*Modeling > Cleanup*).
3. The two walls now lie on one line, halfway between the rooms, and are matched.

## Align Walls

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/gaps-2.mp4"></video>

1. Select the rooms that may move. Rooms without a selected surface stay where they are.
2. Click [**Align Walls**](../../manual/modeling/cleanup.md#align-walls).

Both commands join walls closer than **Gap Distance** (0.45 m by default, in *Adjust Last Operation*): set it to about
the thickness of your thickest wall. Rooms that a command leaves unchanged are listed in *File > Show Errors and
Warnings*.
