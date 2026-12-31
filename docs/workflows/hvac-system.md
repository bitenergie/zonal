# An HVAC system

Give the model a heating system, simulate it and look at the results. The videos use a house with three rooms, 10 x 7 m,
as in [From zero or a picture](from-zero-or-picture.md). A gas boiler heats the water for radiators in all rooms.

In a hurry? Do step 1, then [use a ready-made system](#9-or-use-a-ready-made-system) and continue with step 6.

Details are in the chapter [HVAC Systems](../manual/hvac/index.md) of the manual.

## 1. Zones and thermostats

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-1.mp4"></video>

A system heats thermal zones, and only if they have a thermostat.

1. Load a [template](../manual/library/index.md) with constructions, if the model has none yet.
2. Click a surface, then press ++a++ to select everything.
3. Click [**Zone per Space**](../manual/modeling/spaces-groups.md#zone-per-space) (*Modeling > Spaces & Groups*).
4. In [*Properties > Thermal Zone*](../manual/properties/thermal-zone.md), click the **add** button next to **Heating Setpoint
   Schedule** and press ++enter++. All selected rooms get the new schedule.
5. Open the [**OpenStudio Inspector**](../manual/inspector/index.md), choose *Type* and *OS:Schedule*, pick *Heating Setpoint* and
   set **Value** to 20.

!!! warning
    A new setpoint schedule starts at **0 °C**. If you forget step 5, the simulation runs, but the heating never does.

## 2. Start an empty system

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-2.mp4"></video>

1. In the panel **HVAC Systems** (tab **Zonal**), click **New**.
2. Click **Open HVAC Editor**. The node editor appears below the 3D view.

Drag the border between the two editors for more room, or press ++ctrl+space++ over the node editor to fill the window.

## 3. Build the supply side

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-3.mp4"></video>

The supply side is a chain that ends in the loop. The video builds it from the end to the beginning.

1. Press ++shift+a++ over the node editor, type `plant loop`, press ++enter++ and click to place the node.
2. Double-click **Exit Temperature** and enter 60. This is the water temperature for the radiators.
3. Add **Setpoint, Scheduled** and drag from its output *Water* to the input **Supply** of the loop. Without a schedule it
   uses the temperature of the loop.
4. Add a **Boiler** and link it to the setpoint.
5. Add **Pump, Variable Speed** and link it to the boiler.
6. Press ++home++ to see all nodes.

The values on *Autosize* are calculated by EnergyPlus.

## 4. Add radiators

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-4.mp4"></video>

1. Add **Baseboard, Water**. One node is enough for all rooms.
2. Click the plug button beside its input **Heating Coil**. It adds the coil and links it.
3. Drag from the output *Water* of the coil to the input **Demand** of the loop.
4. Click the plug button beside **Zones**. It adds the node **Thermal Zones**.

## 5. Choose the rooms

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-5.mp4"></video>

1. Select the rooms in the 3D view, here all with ++a++. One surface per room is enough.
2. Click **Grab Selection** on the node **Thermal Zones**. It shows the number of zones and their floor area.

## 6. Check the system

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-6.mp4"></video>

1. With the pointer over the node editor, press ++n++ and open the tab **Zonal**.
2. **Arrange Nodes** tidies the graph. ++home++ shows all of it.
3. Click **Check System**. Click a line of the list to read the whole message and select its nodes.

The only problem left is that there are no design days. They come with the next step.

## 7. Weather and export

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-7.mp4"></video>

1. In the Inspector, choose the [WeatherFile](../manual/inspector/properties.md#weather-file) and pick the `.epw` of the place.
   The `.ddy` file beside it, with the same name, brings the design days.
2. Click **Export .osm** (*Properties editor > Scene > Zonal*).

The status bar reports the number of HVAC components.

### Simulate

Open the file in the OpenStudio Application (*Tools > Open in OpenStudioApplication*), save it, and start the simulation in
the tab *Run Simulation*. The results are in the folder `run`, in a folder named like the `.osm`.

## 8. Look at the results

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-8.mp4"></video>

1. In the sidebar of the node editor, panel **Results**, click the folder button and choose `eplusout.sql`.
2. Every node shows its temperatures, highest loads and energy. The boiler in the video delivers up to 5.18 kW and
   5.74 MWh in the year, from 7.18 MWh of gas.
3. Click a node to see its values in the sidebar, with the sizes that EnergyPlus calculated.

**Frame** shows the values at the current frame instead. See [Results on the Nodes](../manual/hvac/results.md).

## 9. Or use a ready-made system

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../img/workflows/hvac-9.mp4"></video>

1. Select the rooms.
2. In the panel **HVAC Systems**, click **Ready-Made System**, choose one of the ten
   [systems](../manual/hvac/editor.md#ready-made-systems) and press ++enter++.
3. Click **Open HVAC Editor**, press ++ctrl+space++ over it to fill the window and ++home++ to see all nodes. Everything can
   be changed.

Systems that cool also need a **Cooling Setpoint Schedule** in step 1.
