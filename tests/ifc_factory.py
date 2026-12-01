"""A small synthetic IFC building for the IFC script tests, in IFC2X3, IFC4 or IFC4X3.

Plan (metres), one storey, height 2.7:

    room A: x 0 .. 4.0, y 0 .. 3.0      room B: x 4.1 .. 7.1, y 0 .. 3.0      (0.1 internal wall between them)

Exterior walls are 0.315 thick (plaster 0.015 + concrete 0.2 + insulation 0.1, listed inside -> outside; wall local +Y
points outwards). Slabs: ground floor and roof, 0.2 concrete. A 1.2 x 1.0 window (sill 0.9) in A's south wall and a
0.9 x 2.1 door in the internal wall. Lengths are written in `unit` ("MILLIMETRE" or "METRE").

`IfcFactory(schema).build()` returns the factory; `.file` is the ifcopenshell file, `.walls`, `.spaces`, ... give the
entities. Space boundaries are optional (`boundaries=True`).
"""

import ifcopenshell
import ifcopenshell.guid

HEIGHT = 2.7
EXT = 0.315
INT = 0.1
ROOMS = {"A": (0.0, 0.0, 4.0, 3.0), "B": (4.1, 0.0, 7.1, 3.0)}  # x0, y0, x1, y1
WINDOW = (1.0, 0.9, 1.2, 1.0)  # x along room A's south side, sill, width, height
DOOR = (1.0, 0.0, 0.9, 2.1)  # y along the internal wall, sill, width, height


class IfcFactory:
    """Builds the entities with raw `create_entity` calls, so one code path serves every schema."""

    def __init__(self, schema="IFC4", unit="MILLIMETRE"):
        self.schema = schema
        self.file = ifcopenshell.file(schema={"IFC4X3": "IFC4X3_ADD2"}.get(schema, schema))
        self.k = 1000.0 if unit == "MILLIMETRE" else 1.0  # file units per metre
        self.prefix = "MILLI" if unit == "MILLIMETRE" else None
        self.walls, self.spaces, self.materials, self.layer_sets, self.slabs = {}, {}, {}, {}, {}
        self.window = self.door = self.storey = self.site = self.building = self.project = None
        self.boundaries = []

    # --- primitives --------------------------------------------------------------------
    def e(self, cls, **kw):
        return self.file.create_entity(cls, **kw)

    def root(self, cls, name=None, **kw):
        return self.e(cls, GlobalId=ifcopenshell.guid.new(), Name=name, **kw)

    def point(self, *c):
        return self.e("IfcCartesianPoint", Coordinates=[float(v) * self.k for v in c])

    def direction(self, *c):
        return self.e("IfcDirection", DirectionRatios=[float(v) for v in c])

    def axis3(self, origin=(0, 0, 0), z=(0, 0, 1), x=(1, 0, 0)):
        return self.e(
            "IfcAxis2Placement3D",
            Location=self.point(*origin),
            Axis=self.direction(*z),
            RefDirection=self.direction(*x),
        )

    def local(self, origin=(0, 0, 0), x=(1, 0, 0), parent=None):
        return self.e("IfcLocalPlacement", PlacementRelTo=parent, RelativePlacement=self.axis3(origin, x=x))

    def polyline(self, pts, closed=True):
        points = [self.point(*p) for p in pts]
        if closed:
            points.append(points[0])
        return self.e("IfcPolyline", Points=points)

    def representation(self, items, identifier="Body", kind="SweptSolid"):
        return self.e(
            "IfcShapeRepresentation",
            ContextOfItems=self.context,
            RepresentationIdentifier=identifier,
            RepresentationType=kind,
            Items=items,
        )

    def box(self, x0, y0, z0, x1, y1, z1):
        """Extruded rectangle in the element's local coordinates."""
        profile = self.e(
            "IfcArbitraryClosedProfileDef",
            ProfileType="AREA",
            OuterCurve=self.polyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)]),
        )
        return self.e(
            "IfcExtrudedAreaSolid",
            SweptArea=profile,
            Position=self.axis3((0, 0, z0)),
            ExtrudedDirection=self.direction(0, 0, 1),
            Depth=(z1 - z0) * self.k,
        )

    def product(self, cls, name, placement, reps, **kw):
        shape = self.e("IfcProductDefinitionShape", Representations=reps)
        return self.root(cls, name, ObjectPlacement=placement, Representation=shape, **kw)

    # --- relations ---------------------------------------------------------------------
    def aggregate(self, parent, children):
        self.root("IfcRelAggregates", RelatingObject=parent, RelatedObjects=children)

    def contain(self, structure, elements):
        self.root("IfcRelContainedInSpatialStructure", RelatingStructure=structure, RelatedElements=elements)

    def associate(self, element, material):
        self.root("IfcRelAssociatesMaterial", RelatedObjects=[element], RelatingMaterial=material)

    def pset(self, element, name, values):
        props = [self.e("IfcPropertySingleValue", Name=k, NominalValue=self.value(v)) for k, v in values.items()]
        definition = self.root("IfcPropertySet", name, HasProperties=props)
        self.root("IfcRelDefinesByProperties", RelatedObjects=[element], RelatingPropertyDefinition=definition)

    def value(self, v):
        if isinstance(v, bool):
            return self.file.create_entity("IfcBoolean", v)
        if isinstance(v, str):
            return self.file.create_entity("IfcLabel", v)
        return self.file.create_entity("IfcReal", float(v))

    # --- materials ---------------------------------------------------------------------
    def material(self, name, conductivity, density, heat):
        m = self.e("IfcMaterial", Name=name)
        if self.schema == "IFC2X3":
            self.e("IfcGeneralMaterialProperties", Material=m, MassDensity=float(density))
            self.e(
                "IfcThermalMaterialProperties",
                Material=m,
                SpecificHeatCapacity=float(heat),
                ThermalConductivity=float(conductivity),
            )
        else:
            for pset, values in (
                ("Pset_MaterialCommon", {"MassDensity": density}),
                ("Pset_MaterialThermal", {"ThermalConductivity": conductivity, "SpecificHeatCapacity": heat}),
            ):
                props = [
                    self.e("IfcPropertySingleValue", Name=k, NominalValue=self.value(v)) for k, v in values.items()
                ]
                self.e("IfcMaterialProperties", Name=pset, Properties=props, Material=m)
        self.materials[name] = m
        return m

    def layer_set(self, name, layers):
        items = [self.e("IfcMaterialLayer", Material=self.materials[m], LayerThickness=t * self.k) for m, t in layers]
        s = self.e("IfcMaterialLayerSet", MaterialLayers=items, LayerSetName=name)
        self.layer_sets[name] = s
        return s

    def usage(self, element, layer_set, axis="AXIS2", sense="POSITIVE", offset=0.0):
        u = self.e(
            "IfcMaterialLayerSetUsage",
            ForLayerSet=self.layer_sets[layer_set],
            LayerSetDirection=axis,
            DirectionSense=sense,
            OffsetFromReferenceLine=offset * self.k,
        )
        self.associate(element, u)

    # --- building ----------------------------------------------------------------------
    def build(self, boundaries=True, links=True, site_origin=(0, 0, 0)):
        units = [self.e("IfcSIUnit", UnitType="LENGTHUNIT", Prefix=self.prefix, Name="METRE")]
        units.append(self.e("IfcSIUnit", UnitType="PLANEANGLEUNIT", Name="RADIAN"))
        assignment = self.e("IfcUnitAssignment", Units=units)
        self.context = self.e(
            "IfcGeometricRepresentationContext",
            ContextType="Model",
            CoordinateSpaceDimension=3,
            Precision=1e-5,
            WorldCoordinateSystem=self.axis3(),
            TrueNorth=self.direction(0.0, 1.0),
        )
        self.project = self.root("IfcProject", "Test", UnitsInContext=assignment, RepresentationContexts=[self.context])
        site_place = self.local(site_origin)
        self.site = self.root(
            "IfcSite",
            "Site",
            ObjectPlacement=site_place,
            RefLatitude=(47, 22, 0),
            RefLongitude=(8, 33, 0),
            RefElevation=400.0 * self.k,
        )
        building_place = self.local(parent=site_place)
        self.building = self.root("IfcBuilding", "House", ObjectPlacement=building_place)
        self.storey_place = self.local(parent=building_place)
        self.storey = self.root("IfcBuildingStorey", "Ground", ObjectPlacement=self.storey_place, Elevation=0.0)
        self.aggregate(self.project, [self.site])
        self.aggregate(self.site, [self.building])
        self.aggregate(self.building, [self.storey])

        self.material("Plaster", 0.7, 1400, 1000)
        self.material("Concrete", 2.3, 2400, 1000)
        self.material("Insulation", 0.035, 30, 1450)
        self.layer_set("Ext Wall", [("Plaster", 0.015), ("Concrete", 0.2), ("Insulation", 0.1)])
        self.layer_set("Int Wall", [("Concrete", INT)])
        self.layer_set("Slab", [("Concrete", 0.2)])

        spaces = []
        for key, (x0, y0, x1, y1) in ROOMS.items():
            place = self.local((x0, y0, 0), parent=self.storey_place)
            rep = self.representation([self.box(0, 0, 0, x1 - x0, y1 - y0, HEIGHT)])
            space = self.product("IfcSpace", key, place, [rep], LongName=f"Room {key}")
            self.spaces[key] = space
            spaces.append(space)
        self.aggregate(self.storey, spaces)

        # exterior walls: reference line on the inner face, local +Y outwards (run clockwise seen from above)
        outline = {
            "south": ((7.1, 0.0), (-1, 0, 0), 7.1),
            "north": ((0.0, 3.0), (1, 0, 0), 7.1),
            "west": ((0.0, 0.0), (0, 1, 0), 3.0),
            "east": ((7.1, 3.0), (0, -1, 0), 3.0),
        }
        elements = []
        for name, ((x, y), direction, length) in outline.items():
            wall = self.wall(name, (x, y), direction, length, 0.0, EXT)
            self.usage(wall, "Ext Wall")
            self.pset(wall, "Pset_WallCommon", {"IsExternal": True, "ThermalTransmittance": 0.3})
            elements.append(wall)
        inner = self.wall("inner", (4.05, 0.0), (0, 1, 0), 3.0, -INT / 2, INT / 2)
        self.usage(inner, "Int Wall", offset=-INT / 2)
        self.pset(inner, "Pset_WallCommon", {"IsExternal": False})
        elements.append(inner)
        for name, z0 in (("floor", -0.2), ("roof", HEIGHT)):
            place = self.local((0, 0, z0), parent=self.storey_place)
            rep = self.representation([self.box(-EXT, -EXT, 0, 7.1 + EXT, 3.0 + EXT, 0.2)])
            slab = self.product("IfcSlab", name, place, [rep])
            self.usage(slab, "Slab", axis="AXIS3")
            self.slabs[name] = slab
            elements.append(slab)

        x, sill, w, h = WINDOW
        # the south wall runs from x = 7.1 towards -x: local x = 7.1 - global x
        self.window = self.filling("IfcWindow", "Window", self.walls["south"], 7.1 - x - w, sill, w, h, 0.0, EXT)
        y, sill, w, h = DOOR
        self.door = self.filling("IfcDoor", "Door", inner, y, sill, w, h, -INT / 2, INT / 2)
        self.pset(self.window, "Pset_WindowCommon", {"ThermalTransmittance": 1.1, "IsExternal": True})
        self.contain(self.storey, [*elements, self.window, self.door])
        if boundaries:
            self.add_boundaries(links)
        return self

    def wall(self, name, start, direction, length, y0, y1):
        place = self.local((*start, 0), x=direction, parent=self.storey_place)
        body = self.representation([self.box(0, y0, 0, length, y1, HEIGHT)])
        axis = self.representation([self.polyline([(0, 0), (length, 0)], closed=False)], "Axis", "Curve2D")
        wall = self.product("IfcWall", name, place, [axis, body])
        self.walls[name] = wall
        return wall

    def filling(self, cls, name, wall, along, sill, width, height, y0, y1):
        """A window / door with its opening element voiding `wall`."""
        opening_place = self.local((along, 0, sill), parent=wall.ObjectPlacement)
        opening = self.product(
            "IfcOpeningElement",
            f"{name} Opening",
            opening_place,
            [self.representation([self.box(0, y0, 0, width, y1, height)])],
        )
        self.root("IfcRelVoidsElement", RelatingBuildingElement=wall, RelatedOpeningElement=opening)
        place = self.local(parent=opening_place)
        mid = (y0 + y1) / 2
        element = self.product(
            cls,
            name,
            place,
            [self.representation([self.box(0, mid - 0.02, 0, width, mid + 0.02, height)])],
            OverallWidth=width * self.k,
            OverallHeight=height * self.k,
        )
        self.root("IfcRelFillsElement", RelatingOpeningElement=opening, RelatedBuildingElement=element)
        return element

    # --- space boundaries ----------------------------------------------------------------
    def boundary(self, key, element, loop, external="EXTERNAL", physical="PHYSICAL", parent=None, curve=None):
        """A 2nd level boundary of room `key` from a world-coordinate loop (normal pointing out of the room)."""
        x0, y0 = ROOMS[key][:2]
        pts = [(p[0] - x0, p[1] - y0, p[2]) for p in loop]
        o = pts[0]
        u = [pts[1][i] - o[i] for i in range(3)]
        length = sum(c * c for c in u) ** 0.5
        u = [c / length for c in u]
        w = [pts[2][i] - o[i] for i in range(3)]
        n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]]
        ln = sum(c * c for c in n) ** 0.5
        n = [c / ln for c in n]
        v = [n[1] * u[2] - n[2] * u[1], n[2] * u[0] - n[0] * u[2], n[0] * u[1] - n[1] * u[0]]
        local = [
            (sum((p[i] - o[i]) * u[i] for i in range(3)), sum((p[i] - o[i]) * v[i] for i in range(3))) for p in pts
        ]
        plane = self.e("IfcPlane", Position=self.axis3(o, n, u))
        surface = self.e(
            "IfcCurveBoundedPlane", BasisSurface=plane, OuterBoundary=curve or self.polyline(local), InnerBoundaries=[]
        )
        geometry = self.e("IfcConnectionSurfaceGeometry", SurfaceOnRelatingElement=surface)
        second = self.schema != "IFC2X3"
        kw = dict(
            RelatingSpace=self.spaces[key],
            RelatedBuildingElement=element,
            ConnectionGeometry=geometry,
            PhysicalOrVirtualBoundary=physical,
            InternalOrExternalBoundary=external,
        )
        if second and parent is not None:
            kw["ParentBoundary"] = parent
        cls = "IfcRelSpaceBoundary2ndLevel" if second else "IfcRelSpaceBoundary"
        b = self.root(cls, "2ndLevel", Description="2a", **kw)
        self.boundaries.append(b)
        return b

    def add_boundaries(self, links=True):
        h = HEIGHT
        for key, (x0, y0, x1, y1) in ROOMS.items():

            def wall(a, b):
                return [(a[0], a[1], 0), (b[0], b[1], 0), (b[0], b[1], h), (a[0], a[1], h)]

            # counter-clockwise seen from outside the room
            sides = {
                "south": wall((x0, y0), (x1, y0)),
                "north": wall((x1, y1), (x0, y1)),
                "west": wall((x0, y1), (x0, y0)),
                "east": wall((x1, y0), (x1, y1)),
            }
            inner_side = "east" if key == "A" else "west"
            made = {}
            for side, loop in sides.items():
                if side == inner_side:
                    made[side] = self.boundary(key, self.walls["inner"], loop, external="INTERNAL")
                else:
                    made[side] = self.boundary(key, self.walls[side], loop)
            self.boundary(key, self.slabs["floor"], [(x0, y0, 0), (x0, y1, 0), (x1, y1, 0), (x1, y0, 0)])
            self.boundary(key, self.slabs["roof"], [(x0, y0, h), (x1, y0, h), (x1, y1, h), (x0, y1, h)])
            if key == "A":
                x, sill, w, hh = WINDOW
                loop = [(x, 0, sill), (x + w, 0, sill), (x + w, 0, sill + hh), (x, 0, sill + hh)]
                self.boundary(key, self.window, loop, parent=made["south"] if links else None)
            y, sill, w, hh = DOOR
            x = x1 if key == "A" else x0
            ya, yb = (y, y + w) if key == "A" else (y + w, y)
            loop = [(x, ya, sill), (x, yb, sill), (x, yb, sill + hh), (x, ya, sill + hh)]
            self.boundary(key, self.door, loop, external="INTERNAL", parent=made[inner_side] if links else None)
        if links and self.schema != "IFC2X3":
            for element in (self.walls["inner"], self.door):
                a, b = [x for x in self.boundaries if x.RelatedBuildingElement == element]
                a.CorrespondingBoundary, b.CorrespondingBoundary = b, a

    def write(self, path):
        self.file.write(str(path))
        return str(path)
