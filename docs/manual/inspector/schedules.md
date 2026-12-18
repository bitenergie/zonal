# Schedules

!!! reference "Reference"

    Panel
    :   Sidebar ‣ Zonal ‣ OpenStudio Inspector ‣ Properties (type *Schedule*)

A schedule is a constant **Value**, optionally refined by time tables and rules.

## Template Schedules

Schedules of a template are shown read-only and exported unchanged. Only the value of a template constant can be
edited.

Duplicate and Edit
:   Make an editable copy. Objects that use the original keep using it, so assign the copy where you want it.

## Day Profiles

Use Time Table for the Default Day
:   Replace the constant value by a table of *Until (h)* and *Value* rows.

Summer Design Day, Winter Design Day
:   Add a time table for the design day.

## Rules

A list in priority order: the top rule wins. Add, remove and move rules with the buttons beside the list.

Hours, Value
:   The value between two hours of the day.

Outside
:   Value outside that range. Off: the schedule's default value.

Use Time Table
:   Give the rule a full day table instead of one hour range.

## When a Rule Applies

Weekdays
:   Weekday toggles, with *Mon-Fri* and *Sat-Sun* shortcuts.

Months
:   Month checkboxes.

Days of the Month
:   A day grid; click or drag across days.

Dates of the Year
:   A month calendar that shows the effective dates of the pattern above. Click a day to add or remove it, or a week
    number (`w#`) to toggle the week. *Reset* returns to the pattern. Weekdays follow the year 2009.
