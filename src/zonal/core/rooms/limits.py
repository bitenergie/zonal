"""Limits shared by the repairs of rooms, in metres.

There are three kinds, and they must not be mixed: numerical ones say when two things are the same and are never a
choice of the user; clean-up ones say what is too small to keep; alignment ones say how far walls may move on purpose.
A limit only one module needs stays in that module.
"""

# numerical: the same point, line or height
ON = 0.005  # points and edges this close to a line in plan lie on it
THIN = 0.012  # OpenStudio refuses thinner surfaces, so smaller jogs of an outline are removed
FLAT = 0.02  # vertices closer in height are on one level

# clean-up: too small to keep
MIN_AREA = 0.1  # m2: smaller outlines are dropped
LOW = 0.5  # lower rooms and parts of rooms are left out
STEP = 0.3  # smaller differences in height are no step and no other storey

# alignment: how far walls and slabs may move (defaults of the commands)
GAP = 0.45  # thickest wall or slab between two rooms
HOLE = 1.0  # m2: smaller holes in a floor are filled
SEGMENT = 0.2  # shorter sides of an outline are removed
COURTYARD = 15.0  # m2: smaller areas inside a building are no courtyard

# not a length
WALL = 0.2  # faces with a smaller normal z are walls, also when they lean a little
