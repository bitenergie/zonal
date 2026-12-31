"""Runs one EnergyPlus measure on an .idf in the OpenStudio CLI, which has its own Python. Argument: the job as JSON."""

import importlib.util
import json
import sys
from pathlib import Path

import openstudio

job = json.loads(Path(sys.argv[-1]).read_text(encoding="utf-8"))
workspace = openstudio.Workspace.load(openstudio.toPath(job["idf"]), openstudio.IddFileType("EnergyPlus")).get()
workflow = openstudio.WorkflowJSON()
workflow.setWorkflowSteps([openstudio.MeasureStep(job["folder"])])
runner = openstudio.measure.OSRunner(workflow)
model = openstudio.model.Model.load(openstudio.toPath(job["osm"]))
if model.is_initialized():
    runner.setLastOpenStudioModel(model.get())
if job["epw"]:
    runner.setLastEpwFilePath(openstudio.toPath(job["epw"]))

sys.path.insert(0, str(Path(job["script"]).parent))
spec = importlib.util.spec_from_file_location("measure", job["script"])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
measure = getattr(module, job["class"])()
arguments = openstudio.measure.OSArgumentMap()
for argument in measure.arguments(workspace):
    if (value := job["arguments"].get(argument.name())) is not None:
        argument.setValue(value)
    arguments[argument.name()] = argument
done = measure.run(workspace, runner, arguments)
result = json.loads(runner.result().string())
result["step_result"] = "Fail" if done is False else runner.result().value().valueName()  # the JSON leaves it out
workspace.save(openstudio.toPath(job["idf"]), True)
Path(job["out"]).write_text(json.dumps(result), encoding="utf-8")
