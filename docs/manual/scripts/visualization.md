# Visualization

!!! reference "Reference"

    Panel
    :   Sidebar ‣ Zonal Data ‣ Scripts

    Folder
    :   Visualization

Show / hide the scene's objects by space property, or make view layers. They never change the model.

The pictures show each script before and after it runs, on a small example model.

## Find Spaces By Space Type

Show only the spaces of one space type.

Variables
:   Space Type (choice from the model)

Note
:   Scene input only

<figure markdown="span">
  ![Six rooms of two space types.](../../img/scripts/find-space-type-1.webp)
  <figcaption>Six rooms of two space types.</figcaption>
</figure>

<figure markdown="span">
  ![Only the offices are shown.](../../img/scripts/find-space-type-2.webp)
  <figcaption>Only the offices are shown.</figcaption>
</figure>

## Find Spaces By Thermal Zone

Show only the spaces of one thermal zone.

Variables
:   Thermal Zone (choice from the model)

Note
:   Scene input only

<figure markdown="span">
  ![Six rooms in two thermal zones.](../../img/scripts/find-zone-1.webp)
  <figcaption>Six rooms in two thermal zones.</figcaption>
</figure>

<figure markdown="span">
  ![Only Zone Storage is shown.](../../img/scripts/find-zone-2.webp)
  <figcaption>Only <code>Zone Storage</code> is shown.</figcaption>
</figure>

## Hide Manifold Solid Spaces

Hide the spaces that are closed solids, leaving the ones with gaps or open geometry visible.

Note
:   Scene input only

<figure markdown="span">
  ![The middle room has no front wall.](../../img/scripts/manifold-1.webp)
  <figcaption>The middle room has no front wall.</figcaption>
</figure>

<figure markdown="span">
  ![Only the open room is left.](../../img/scripts/manifold-2.webp)
  <figcaption>Only the open room is left.</figcaption>
</figure>

## Hide Spaces Included In Building Area

Hide the spaces that are part of the total floor area, show the others.

Note
:   Scene input only

<figure markdown="span">
  ![The two storage rooms on the right are not part of the floor area.](../../img/scripts/building-area-1.webp)
  <figcaption>The two storage rooms on the right are not part of the floor area.</figcaption>
</figure>

<figure markdown="span">
  ![Only they are shown.](../../img/scripts/building-area-2.webp)
  <figcaption>Only they are shown.</figcaption>
</figure>

## Make View Layer For Each Building Story Floorplan

Create a view layer 'OS - &lt;story&gt;' per building story (plus 'OS - All Stories' and 'OS - &lt;no story&gt;') that shows only that story's spaces.

Note
:   Scene input only

<figure markdown="span">
  ![A building with two stories.](../../img/scripts/story-layers-1.webp)
  <figcaption>A building with two stories.</figcaption>
</figure>

<figure markdown="span">
  ![The view layer of the ground floor, roofs hidden by hand.](../../img/scripts/story-layers-2.webp)
  <figcaption>The view layer of the ground floor, roofs hidden by hand.</figcaption>
</figure>
