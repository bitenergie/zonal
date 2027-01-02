# Cleanup

!!! reference "Reference"

    Editor
    :   3D Viewport

    Mode
    :   Object Mode and Edit Mode

    Panel
    :   Sidebar ‣ Zonal ‣ Modeling ‣ Cleanup, in Edit Mode Sidebar ‣ Zonal ‣ Mesh Tools ‣ Cleanup

Commands that repair and simplify geometry. [Rebuild Rooms](#rebuild-rooms) repairs a whole model at once; the other
four each fix one kind of problem, for example before you [match surfaces](surface.md#surface-matching).

- In **Object Mode** they work on whole spaces: select any surface of a space, and its floor, walls and roof are
  cleaned together. Selected meshes with several faces that are not surfaces yet, such as a floor plan, are cleaned
  as they are.
- In **Edit Mode** they work on the selected faces, or on all faces if none is selected.

[Mesh Tools ‣ Cleanup](../mesh-tools/cleanup.md) shows what *Remove Holes*, *Join Coplanar Faces*, *Remove
Self-Intersections* and *Remove Short Segments* do, in before and after pictures.

The *room outline* is the outline of the floor. In a flat floor plan every face is a room.

## Check Model { #check-model }

*Object Mode only*, in the panel *Modeling ‣ Check Model* above *Cleanup*. Lists what is wrong with the rooms, and on
request what a file format makes of the model, and changes nothing. Use it after an import to decide which command to use, and again afterwards to see whether it helped.

Click a row to select the surfaces it is about; the text below the list explains the problem and names a remedy. The
filter field of the list looks in problems and room names. Errors come first, then warnings, then notes, which do not
count in *Rooms Without Problems*.

Check For
:   *Blender Model* checks the rooms as they are in Blender, which is fast. *OpenStudio*, *EnergyPlus*, *gbXML* and
    *SDD* also build the model as the export would and ask OpenStudio about it, see
    [File formats](#check-model-formats). No file is written.

Compare With Imported gbXML
:   Shown if the scene has room shells or surfaces with the same room on both sides from a gbXML file. Also lists where
    the rooms differ from that file, marked *(gbXML)*. Off by default: the file is not updated when you edit or
    repair the model, so each change would count as a difference.

Gap Distance
:   Walls up to this distance from the floor edge count as beside it, not as missing.

| Problem | Meaning |
| --- | --- |
| Mesh With Several Faces | The checks of the rooms skip such a mesh, and what is missing in its room is not listed. Use [Separate Faces](surface.md). |
| No Floor and No Roof | The room has walls only. |
| Roof Missing, Floor Missing | A part of the floor has nothing above it, or the reverse. Their plan areas have to match, also under a sloped roof. The text says whether a neighboring room, or the room shell of the gbXML file if you compare with it, has the missing part. |
| Wall Missing | A floor edge without a wall within the *Gap Distance*. Length in metres. |
| Gaps in the Floor | Narrow gaps between the pieces of a floor. |
| Walls Beside the Floor Edge | Floor and walls end on different faces of a thick wall. |
| Facing the Wrong Way | Floors that face up, or roofs and ceilings that face down. |
| Surfaces on Top of Each Other | The room has two surfaces in the same place, so their area counts twice. |
| Rooms Overlap | Two rooms take up the same place. |
| Floor Area Differs (gbXML) | The room and its shell in the gbXML file cover different areas in plan, by more than 10 %. Strips along the walls, up to the *Gap Distance* plus 10 cm, do not count. |
| Neighbors Not Matched | Surfaces of two rooms face each other without being [matched](surface.md#surface-matching). |
| Matched Surfaces Do Not Fit | The two surfaces differ in size, or only one refers to the other. |
| Opening Without Partner | A window or door in an interior surface has none on the other side. |
| Opening Does Not Fit Its Wall | It has no wall, reaches beyond it or is larger. |
| Same Room on Both Sides (gbXML) | See [gbXML](../file.md#gbxml-same-room): imported as *Adiabatic*, set *Outdoors* for a real outer surface. |

Less than 2 % of the floor area or of the outline of a room is not listed. *Same Room on Both Sides* is not counted in
*Rooms Without Problems*: the room is closed, only its boundary condition is yours to decide.

### File formats { #check-model-formats }

These are listed in addition if *Check For* is a file format. Texts from OpenStudio are in English.

| Problem | Checked for | Meaning |
| --- | --- | --- |
| Check Stopped | all | OpenStudio is missing or could not build the model; the text says why. |
| Room May Be Open | all | The surfaces do not close the room, although the checks above found no reason. |
| Surface Faces Into the Room | all | A wall with its outer side inwards. Flip its normals. |
| Changed by the Export | all | The export repairs the surface or leaves it out. |
| Invalid Object | all | OpenStudio finds a missing or wrong value. |
| Same Surface Twice, Tiny Surface | all | Two surfaces with the same corners; less than 0.1 m². |
| More Than 25 Corners | all | Only a note: shadows take long to calculate. |
| No Construction | all but SDD | Neither the surface nor the [template](../library/index.md) gives one. EnergyPlus and the gbXML schema demand it. |
| No Thermal Zone | all but gbXML | EnergyPlus leaves the room out. |
| No Building Story | SDD | OpenStudio leaves the room out of the file. |
| Construction Without Layers | EnergyPlus | The construction exists only as a name, for example from *Placeholder Constructions*. |
| Matched Surfaces With Different Corners | EnergyPlus | EnergyPlus stops if the numbers of corners differ. |
| No Weather File, No Design Days | EnergyPlus | Needed to run a simulation, not to write the file. Choose both files in the [OpenStudio Inspector](../inspector/properties.md). |
| HVAC System | all | A problem of the HVAC systems in the node editor. [*Check System*](../hvac/check-export.md#check-system) there marks the nodes. |
| Message of the Translator | all but OpenStudio | What OpenStudio says when it writes the file. |
| Not in the File | SDD | OpenStudio does not write this surface, for example interior partitions. |

## Rebuild Rooms

*Object Mode only.* Replaces the surfaces of every room by new ones, built from its floor outline and its floor and
ceiling heights. Use it for imported models with gaps between rooms, holes, offset or triangulated faces.

1. [Import](../file.md) the gbXML file.
2. Select a surface of each room to rebuild and press **Rebuild Rooms**. For the whole model, select everything, or
   set *Scope* to *Entire Model* in the redo panel; large models take a while.
3. Check the rooms that stay selected, and *File ‣ Show Errors and Warnings*.

Walls closer than the *Gap Distance* end up on one line, halfway between the two rooms, with shared corners. A ceiling
just below the next storey is raised to it, and other ceilings less than 2 cm apart get the same height. The new surfaces are then [matched](surface.md#surface-matching).
Construction and boundary condition come from the nearest old surface facing the same way (a mostly exterior wall stays
exterior, even if a column in it is *Adiabatic*); windows and doors are put
on the new walls, also on those of another room if their own has none there. They may lie up to the *Gap Distance*,
and at least 1 m, away from that wall. If matching splits a wall, its windows and doors move to the piece they lie in.
A wall that is below ground only in its lower part is split where the old ground walls end: the lower part stays
*Ground*, the part above takes its boundary condition from the walls there.
An exterior window or door that finds no wall this way, for example in a zigzag facade that the floor of the file
does not follow, goes to the nearest exterior wall of its own room: up to 2 m away, turned by up to 30° and clear of
other windows. It keeps its size; *Show Errors and Warnings* lists each one. Whatever has no place there either is moved
to [Loose Geometry](subsurface.md).
A window or door between two rooms is paired with the one on the other side; if there is none, a counterpart is
created. Different ones that overlap from both sides are trimmed first, see below.

A room whose floor or ceiling has several levels, such as a hall with a lower side room, is built from parts with a
floor and ceiling height each, joined to one closed room. Height differences up to 0.3 m are evened out. Under a
sloped roof, only the floor may have several levels. This needs level floors and vertical walls; if the parts do not
make a closed room, it gets one floor and one ceiling height.

Some files count the air space of a high room twice, also as a part of the gallery beside it. A part of a stepped room
that lies at least 85 % inside another room is left out, and *Show Errors and Warnings* says so.

Walls that are separate in the file can become one wall, on which windows and doors then overlap. The larger one stays,
the smaller one loses the shared part, or is removed if nothing useful is left.

With the room shells of a gbXML file, walls first move onto the original walls next to them, which two rooms share, so
curved walls of neighbouring rooms meet. Floor areas then reach to those walls and are larger than in the shells.

If you run the command again, walls that two rebuilt rooms already share stay where they are. To join more of them, use
a larger *Gap Distance* than the last time.

Gap Distance
:   Walls, and ceilings below floors, closer than this are joined. About the thickness of the thickest wall.

Scope
:   The rooms with a selected surface (default), or the entire model. Select neighbouring rooms together, so their
    walls are joined.

Outlines From
:   *Shell Geometry* uses the room shells that a gbXML file carries besides its surfaces; they are usually much
    cleaner. Choose *Surfaces* to start from the surfaces in the scene, for example after editing them, or for models
    from other formats.

Area Threshold, Segment Distance
:   As in [Remove Holes](#remove-holes) and [Remove Short Segments](#remove-short-segments).

Fill Empty Areas
:   Creates a space, named *Empty Area 1*, *2*, …, for every area that is enclosed by the rooms of a storey but belongs
    to no room, such as a shaft or a corridor missing in the file. On by default.

    - Areas narrower than the *Gap Distance* or smaller than the *Area Threshold* are added to a room beside them.
    - An area with windows facing it and no rooms above is taken for a courtyard and stays open, unless it is smaller
      than the *Smallest Courtyard*.
    - Windows and doors facing a new space become interior ones, with a matching one on its side.
    - Areas at the edge of the building and areas under sloped roofs are not filled.

    If the rooms around it have thermal zones, each new space gets one of its own, without heating or cooling.

    The new spaces stay selected: check each one, and give it a space type, or delete it. *File ‣ Show Errors and
    Warnings* lists them, the areas left open, and rooms that overlap each other.

Smallest Courtyard
:   Empty areas smaller than this, 15 m² by default, are filled even if windows face them.

Sloped roofs are kept: the walls follow them. A roof with a height difference of 10 cm or less becomes a level ceiling at
its highest point. Walls that lean slightly are made vertical.

A room is left unchanged if it has no floor area (such as a wall cavity), if its floor is sloped, if its roof is too
complex to close, or if the outline found in its shell fits neither the floor area nor the volume stated in the file. It is matched again
with the neighbours it had before, across gaps of up to 45 cm: its surfaces stay where they are and are only divided.
Interior surfaces that find no partner are set to *Adiabatic*.

!!! note

    Walls move to the middle between two rooms, so floor areas change, typically by a few percent. Undo restores the
    imported surfaces.

<figure markdown="span">
  ![Two rooms with a gap between them.](../../img/modeling/rebuild-gap-1.webp)
  <figcaption>Two rooms with a gap between them.</figcaption>
</figure>

<figure markdown="span">
  ![Rebuilt rooms share one line and the walls are matched.](../../img/modeling/rebuild-gap-2.webp)
  <figcaption>Rebuilt rooms share one line and the walls are matched.</figcaption>
</figure>

### Example: a Whole Building

A large sample gbXML file of an office headquarters, rebuilt with *Scope* on *Entire Model*: all 76 rooms are rebuilt.
Wall panels with gaps between them become continuous walls.

<figure markdown="span">
  ![The imported file, roofs and ceilings hidden: the outer walls are separate panels.](../../img/modeling/rebuild-example-1.webp)
  <figcaption>The imported file, roofs and ceilings hidden: the outer walls are separate panels.</figcaption>
</figure>

<figure markdown="span">
  ![After Rebuild Rooms: the outer walls are closed.](../../img/modeling/rebuild-example-2.webp)
  <figcaption>After Rebuild Rooms: the outer walls are closed.</figcaption>
</figure>

## Align Walls

*Object Mode only.* Moves the walls of neighbouring rooms onto common lines, so they can be matched. Unlike
[Rebuild Rooms](#rebuild-rooms) it keeps the existing surfaces with their names, properties and windows and only moves
their corners.

Walls of different rooms that face each other closer than the *Gap Distance* end up on one line; walls that already
match stay where they are. A wall always moves as a whole, so walls up to 15° askew are joined, but none is left
slightly tilted against its neighbour. With *Scope* on *Selection* (default), the rooms with a selected
surface move and all other rooms stay. The surfaces are then [matched](surface.md#surface-matching).

A surface that collapses, such as a short step between two aligned walls, is removed. A room whose surfaces would not
stay flat, or whose floor area would change much, is left unchanged and listed in *File ‣ Show Errors and Warnings*.
Gaps between a ceiling and the floor above are not closed, and no holes are filled.

<figure markdown="span">
  ![Two neighbouring rooms with offset walls and a gap.](../../img/modeling/align-walls-1.webp)
  <figcaption>Two neighbouring rooms with offset walls and a gap.</figcaption>
</figure>

<figure markdown="span">
  ![The facing walls lie on one line.](../../img/modeling/align-walls-2.webp)
  <figcaption>The facing walls lie on one line.</figcaption>
</figure>

## Close Roof Gaps

*Object Mode only.* For floors, ceilings and roofs that stop short of correct walls, or leave a strip open between two
pieces. Their edges move onto the parallel wall of the space next to them, or meet the facing piece halfway; a sloped
roof keeps its slope. Walls stay where they are. The surfaces are then [matched](surface.md#surface-matching).

Gaps wider than the *Gap Distance*, missing surfaces and vertical gaps between walls and roof are not closed.

<figure markdown="span">
  ![A roof that stops short of two walls.](../../img/modeling/roof-gaps-1.webp)
  <figcaption>A roof that stops short of two walls.</figcaption>
</figure>

<figure markdown="span">
  ![The roof reaches the walls.](../../img/modeling/roof-gaps-2.webp)
  <figcaption>The roof reaches the walls.</figcaption>
</figure>

<figure markdown="span">
  ![A strip left open between two roof pieces.](../../img/modeling/roof-strip-1.webp)
  <figcaption>A strip left open between two roof pieces.</figcaption>
</figure>

<figure markdown="span">
  ![The two pieces meet halfway.](../../img/modeling/roof-strip-2.webp)
  <figcaption>The two pieces meet halfway.</figcaption>
</figure>

## Extract Exterior Shell

*Object Mode only.* Creates one closed mesh around the building: outer walls, roofs and lowest floors as large faces,
without inner walls, slabs and wall thickness. Use it to check the building volume, or as a light model for other
programs. The spaces are not changed.

Select a surface of each room, or set *Scope* to *Entire Model* in the redo panel. The mesh is placed in the collection
*Zonal - Exterior Shell*, which is never exported to OpenStudio. It lies on the outer walls: hide the spaces to see it.
Running the command again replaces it.

Smallest Courtyard
:   Holes inside the building with less area than this are filled on every storey, 15 m² by default. Larger ones are
    taken for courtyards, atriums or light wells and stay open. Slits narrower than the *Gap Distance* are filled too,
    also where they are open at the edge of the building.

The other options are those of [Rebuild Rooms](#rebuild-rooms), and the rooms are aligned in the same way first.
Cavities enclosed on all sides, also from above and below, always become part of the building. Rooms that *Rebuild Rooms* leaves
unchanged are used as they are, as far as they have a floor and a ceiling; *File ‣ Show Errors and Warnings* lists the
others.

!!! note

    The shell runs along the outlines of the rooms, not along the outside of thick walls. Windows, shading surfaces
    and roof overhangs are not part of it.

## Remove Holes

Removes holes in a room that are smaller than a certain area, together with the walls inside them. Use it to remove
column and duct holes.

Area Threshold
:   The maximum area for a hole below which it is removed.

## Join Coplanar Faces

Joins coplanar walls, floors and roofs and removes collinear vertices from the room outline. Surfaces with a different
surface type, boundary condition or construction are not joined. Matched surfaces are only joined if they face the same
room and the surfaces on the other side can be joined alike, so select both rooms; they stay matched. Windows and doors stay as they are and move to the
joined wall. Wall pieces around a window become one wall; a wall with a cut opening is left unchanged.

Angle Tolerance
:   Faces that meet at a smaller angle count as coplanar.

## Remove Self-Intersections

Splits a room outline where it crosses itself and keeps only the part with the largest area. The walls follow.

## Remove Short Segments

Removes segments of the room outline that are shorter than a certain length, for example the notch around a column.

- A U-shaped notch or bump that is not deeper than the segment distance is projected onto the walls beside it,
  however wide it is. A slot narrower than the segment distance is closed.
- A step between two parallel walls is removed by moving the inner wall out to the line of the outer one.
- Otherwise the neighbouring walls are lengthened until they meet in a corner.

An outline with fewer than three longer segments is left unchanged.

Segment Distance
:   The maximum length of a segment below which it is removed.

Keep Coplanar Walls
:   Keep coplanar walls apart in the result. Otherwise they are joined as by *Join Coplanar Faces*.

## What Happens to the Surfaces

A surface that stays keeps its name and settings. Surfaces that changed or disappeared are unmatched if they no
longer fit their partner: run
[**Match**](surface.md#surface-matching) again. Windows and doors move to the surface that now contains them. Those
that no longer fit on any surface are moved to the [Loose Geometry](subsurface.md) collection.

Every command also has a *Tolerance* in *Adjust Last Operation*: vertices closer than this count as the same point.
