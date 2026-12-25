# Triangulated meshes

OBJ, STL and many CAD exports cut every wall into triangles. Join them before you make spaces.

## 1. Join the triangles

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/mesh-1.mp4"></video>

1. Import the file and apply its transforms ([step 3](../from-3d-model.md#3-import-and-check-units)). ++tab++ shows the
   triangles.
2. In object mode, select the mesh and click [**Join Coplanar Faces**](../../manual/modeling/cleanup.md#join-coplanar-faces)
   (*Modeling > Cleanup*). Each wall, the floor and the roof become one face.

If walls that should be flat stay split, raise **Angle Tolerance** in *Adjust Last Operation*.

## 2. Make the space

<video class="zonal-video" muted loop playsinline controls preload="metadata" src="../../img/workflows/mesh-2.mp4"></video>

Click [**Create Spaces From Mesh**](../../manual/modeling/spaces-groups.md#create-spaces-from-mesh) (*Modeling > Spaces &
Groups*) and press **OK**.
