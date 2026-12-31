# Runs one EnergyPlus measure on an .idf in the OpenStudio CLI (see core/measures_core.py). Argument: the job as JSON.
require 'openstudio'
require 'json'

job = JSON.parse(File.read(ARGV[0], encoding: 'UTF-8'))
workspace = OpenStudio::Workspace.load(OpenStudio.toPath(job['idf']), 'EnergyPlus'.to_IddFileType).get
workflow = OpenStudio::WorkflowJSON.new
steps = OpenStudio::WorkflowStepVector.new
steps << OpenStudio::MeasureStep.new(job['folder'])
workflow.setWorkflowSteps(steps)
runner = OpenStudio::Measure::OSRunner.new(workflow)
model = OpenStudio::Model::Model.load(OpenStudio.toPath(job['osm']))
runner.setLastOpenStudioModel(model.get) if model.is_initialized
runner.setLastEpwFilePath(OpenStudio.toPath(job['epw'])) unless job['epw'].empty?

load job['script']
measure = Object.const_get(job['class']).new
arguments = OpenStudio::Measure::OSArgumentMap.new
measure.arguments(workspace).each do |argument|
  value = job['arguments'][argument.name]
  argument.setValue(value) unless value.nil?
  arguments[argument.name] = argument
end
done = measure.run(workspace, runner, arguments)
result = JSON.parse(runner.result.string)
value = runner.result.value.valueName # the JSON leaves it out
result['step_result'] = done == false ? 'Fail' : value
workspace.save(OpenStudio.toPath(job['idf']), true)
File.write(job['out'], JSON.generate(result))
