# Third-party notices

Zonal is licensed under GPL-3.0-or-later (see `LICENSE`). The extension package
bundles the following third-party software, which keeps its own license.

## BIMxBEM

The IFC scripts (`user_scripts/ifc`), in particular the space boundary processing, are a port of parts of BIMxBEM by
Cyril Waechter, (c) Ecole Polytechnique Federale de Lausanne, Laboratory CNPA, 2019-2020, licensed under the GNU
Lesser General Public License v3.0: <https://github.com/CyrilWaechter/BIMxBEM>. The ported code was rewritten for
numpy and OpenStudio and is distributed under the add-on's GPL-3.0-or-later license.

## OpenStudio

The `openstudio` Python wheels (version 3.11.0) in `wheels/` are redistributed
unmodified. Zonal is an independent project and is not affiliated with or
endorsed by the Alliance for Energy Innovation, the U.S. Department of Energy
or the OpenStudio project. `core/hvac/catalog.json` contains names and
descriptions from the OpenStudio data dictionary (IDD).

Source: [https://github.com/NREL/OpenStudio](https://github.com/NREL/OpenStudio)

```text
OpenStudio(R), Copyright (c) 2008-2026, Alliance for Energy Innovation, LLC.

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met:

(1) Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.

(2) Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution.

(3) Redistribution of this software, without modification, must refer to the software by the same designation. Redistribution of a modified version of this software (i) may not refer to the modified version by the same designation, or by any confusingly similar designation, and (ii) must refer to the underlying software originally provided by Alliance as “OpenStudio(R)”. Except to comply with the foregoing, the term “OpenStudio(R)”, or any confusingly similar designation may not be used to refer to any modified version of this software or any modified version of the underlying software originally provided by Alliance without the prior written consent of Alliance.

Neither the name of the copyright holder nor the names of any contributors may be used to endorse or promote products derived from this software without specific prior written permission from the respective party.

(4) The name of the copyright holder(s), any contributors, the United States Government, the United States Department of Energy, or any of their employees may not be used to endorse or promote products derived from this software without specific prior written permission from the respective party.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDER(S) AND ANY CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER(S), ANY CONTRIBUTORS, THE UNITED STATES GOVERNMENT, OR THE UNITED STATES DEPARTMENT OF ENERGY, NOR ANY OF THEIR EMPLOYEES, BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

The OpenStudio wheel also contains compiled third-party libraries. Their
licenses are listed in the OpenStudio repository (`LICENSE.md` and its
third-party license files); the wheel itself does not ship them as separate files.

## bpypolyskel

The Roof Builder (`core/geom/bpypolyskel/`) bundles bpypolyskel (prochitecture),
based on polyskel by Botffy and the straight skeleton algorithm of Felkel and Obdrzalek, licensed under
GPL-3.0: <https://github.com/prochitecture/bpypolyskel>. Modified for Zonal in
January 2027: unused code removed, errors with dormers and coincident nodes fixed (see the head of `bpypolyskel.py`).
