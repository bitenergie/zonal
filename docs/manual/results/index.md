# Results

!!! reference "Reference"

    Editor
    :   3D Viewport

    Panel
    :   Sidebar ‣ Zonal Data ‣ Results

<figure markdown="span">
  ![The Results panel before a file is loaded](../../img/panel-results.png){ width="320" }
  <figcaption>The Results panel.</figcaption>
</figure>

Animate EnergyPlus results on the model. The values are keyframed, so they play back and render.

## Options

SQL File
:   An `eplusout.sql`, with buttons to browse and to load it.

Period, Frequency
:   Run period and reporting frequency.

Variable
:   The output variable, picked from the list.

Key Filter
:   Only keys containing this text.

Selected Objects Only
:   Restrict the matching to the selection.

Apply Variable
:   Keyframe the value on every surface (by object name) or zone (by thermal zone, space or collection).

Clear
:   Remove keyframes and labels and restore the original materials.

## Sections

Shown once a file is loaded.

- [Heatmap](heatmap.md)
- [Labels](labels.md)
- [Animation](animation.md)
- HVAC Systems: the same file also shows [results on the nodes](../hvac/results.md) of the node editor.
