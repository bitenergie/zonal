# Extra Objects

!!! reference "Reference"

    Panel
    :   Sidebar ‣ Zonal Data ‣ Template & Library ‣ Extra Objects

Add OpenStudio and EnergyPlus objects as text, for everything Zonal has no controls for: output variables, energy management
programs, photovoltaics, simulation settings.

## Buttons

Paste
:   Take the objects in the clipboard, as copied from an `.osm` or `.idf` file, the EnergyPlus documentation or a forum.

Open…
:   Take all objects of a text file. The file is copied into the `.blend` and not read again.

New
:   Make an empty text and show it in the Text Editor.

Each text has a checkbox to leave it out for the moment, and buttons to edit it, to check it again after a change and to
remove it. Below it stand its objects and what is wrong with them: unknown types, values out of range, too many fields.
The export always uses the present text, also without checking it again.

## Which Objects

| Objects | Begin with | Added to |
| --- | --- | --- |
| OpenStudio | `OS:` | the model, so every export format |
| EnergyPlus | anything else | the EnergyPlus `.idf` only, after the translation |

!!! warning
    An `.osm` has no place for EnergyPlus objects. A warning on export counts those that are left out. If you simulate with the
    OpenStudio Application, use the `OS:` object if there is one.

## Rules

- An object with the **type and name** of an existing one changes that one. Fields left out at the end keep their values. The
  same holds for objects that exist once, such as `Timestep`, and for the sizing of a zone or system.
- An object that is there already is not added twice.
- Objects refer to each other by name. In OpenStudio objects the handle can stay empty or be left out.
- A name that does not exist gives a warning on export.
- Constructions, schedules and space types appear in the [library](library.md). Values you change in the Inspector win over the
  text. All other objects of the text win over the scene, but not over [All Fields](../inspector/properties.md#all-fields).

```
OS:Schedule:Constant,
  ,                        !- Handle
  Half Load,               !- Name
  ,                        !- Schedule Type Limits Name
  0.5;                     !- Value

Output:Variable,
  *,                       !- Key Value
  Zone Air Temperature,    !- Variable Name
  Hourly;                  !- Reporting Frequency
```

!!! note
    Scripts and measures that change the scene take in the OpenStudio objects. Switching a text off afterwards does not remove
    them; undo the script for that.
