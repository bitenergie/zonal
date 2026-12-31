# Template & Library

!!! reference "Reference"

    Editor
    :   3D Viewport

    Panel
    :   Sidebar ‣ Zonal Data ‣ Template & Library

<figure markdown="span">
  ![The Template & Library panel](../../img/panel-library.png){ width="320" }
  <figcaption>Templates and the name library.</figcaption>
</figure>

## Template

Default
:   Set the bundled `MinimalTemplate.osm` as the main template.

Add .osm…
:   Add the space types, construction sets, constructions and schedules of further `.osm` or `.idf` files.

Each file is listed with an **X** to remove it. Click the name to open its folder.

Kept from Imports
:   Imported `.osm` and `.idf` files, whose constructions, schedules and space types are available like those of a template.
    See [Keep Unknown Values](../file.md#keep-unknown-values).

## When a Template is Read

1. **When you choose the file**, its names appear in the library and drop-downs, and the Inspector shows its values.
2. **When you export** (`.osm`, gbXML, IDF, SDD) **or run a script on the scene**, the file is read again (a changed
   `.idf` is translated again) and its objects are copied into the model. Its spaces, zones and stories are stripped.

The Blender scene is not changed. glTF export does not use templates.

## Sections

- [Library](library.md)
- [Extra Objects](extra-objects.md)
