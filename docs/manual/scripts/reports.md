# Reports

!!! reference "Reference"

    Panel
    :   Sidebar ‣ Zonal Data ‣ Scripts

    Folder
    :   Reports

Write files, or list problems, without changing the scene.

The pictures show each script before and after it runs, on a small example model.

## Export RPX File

Write the geometry of one thermal zone as an RPX file.

Variables
:   Thermal Zone to Export (choice from the model)<br>
    Output Path (file)

Note
:   Model unchanged

## OSM Diagnostic Script

Look for invalid objects, degenerate or tiny surfaces, duplicate geometry and duplicate vertices; optionally remove the offenders from the model.

Variables
:   Remove Objects with Errors? (on)<br>
    Remove Objects with Warnings? (off)

<figure markdown="span">
  ![A second surface lies on the far wall (drawn in front for this picture).](../../img/scripts/diagnostic-1.webp)
  <figcaption>A second surface lies on the far wall (drawn in front for this picture).</figcaption>
</figure>

<figure markdown="span">
  ![The duplicate is removed.](../../img/scripts/diagnostic-2.webp)
  <figcaption>The duplicate is removed.</figcaption>
</figure>

## Space Type Report

Write a CSV with floor areas and load densities per building, story, space type and space.

Variables
:   Save Space Type Report As (file)

Note
:   Model unchanged
