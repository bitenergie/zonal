# EnergyPlus measure of the tests (test_export_measures.py): writes a comment into the building name
class ZonalEplusRuby < OpenStudio::Measure::EnergyPlusMeasure
  def name = 'Zonal EnergyPlus Ruby'
  def description = 'Renames the building.'
  def modeler_description = ''

  def arguments(workspace)
    args = OpenStudio::Measure::OSArgumentVector.new
    text = OpenStudio::Measure::OSArgument.makeStringArgument('text', true)
    text.setDisplayName('Text')
    args << text
    number = OpenStudio::Measure::OSArgument.makeDoubleArgument('number', true)
    number.setDisplayName('Number')
    number.setDefaultValue(1.5)
    args << number
    args
  end

  def run(workspace, runner, user_arguments)
    super(workspace, runner, user_arguments)
    return false unless runner.validateUserArguments(arguments(workspace), user_arguments)
    text = runner.getStringArgumentValue('text', user_arguments)
    if text == 'fail'
      runner.registerError('told to fail')
      return false
    end
    if text == 'skip'
      runner.registerAsNotApplicable('told to skip')
      return true
    end
    runner.registerWarning('no model') unless runner.lastOpenStudioModel.is_initialized
    File.write('note.txt', text)
    number = runner.getDoubleArgumentValue('number', user_arguments)
    workspace.getObjectsByType('Building'.to_IddObjectType).each { |b| b.setString(0, "#{text} #{number}") }
    true
  end
end

ZonalEplusRuby.new.registerWithApplication
