"""EnergyPlus measure of the tests (test_export_measures.py): adds an output variable."""

import openstudio


class ZonalEplusPython(openstudio.measure.EnergyPlusMeasure):
    def name(self):
        return "Zonal EnergyPlus Python"

    def description(self):
        return "Adds an output variable."

    def modeler_description(self):
        return ""

    def arguments(self, workspace):
        return openstudio.measure.OSArgumentVector()

    def run(self, workspace, runner, user_arguments):
        super().run(workspace, runner, user_arguments)
        text = "Output:Variable,*,Zone Air Temperature From Measure,Hourly;"
        workspace.addObject(openstudio.IdfObject.load(text).get())
        return True


ZonalEplusPython().registerWithApplication()
