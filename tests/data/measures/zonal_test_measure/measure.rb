# Test measure of the Zonal add-on: assigns a construction to all walls and adds a plant loop.
class ZonalTestMeasure < OpenStudio::Measure::ModelMeasure
  def name
    return 'Zonal Test Measure'
  end

  def description
    return 'Assigns a copy of a construction to every wall.'
  end

  def modeler_description
    return 'Only for the tests.'
  end

  def arguments(model)
    args = OpenStudio::Measure::OSArgumentVector.new
    construction = OpenStudio::Measure.makeChoiceArgumentOfWorkspaceObjects('construction', 'OS_Construction'.to_IddObjectType, model, false)
    construction.setDisplayName('Construction')
    args << construction
    factor = OpenStudio::Measure::OSArgument.makeDoubleArgument('factor', true)
    factor.setDisplayName('Factor')
    factor.setUnits('m')
    args << factor
    count = OpenStudio::Measure::OSArgument.makeIntegerArgument('count', true)
    count.setDisplayName('Count')
    count.setDefaultValue(3)
    args << count
    flag = OpenStudio::Measure::OSArgument.makeBoolArgument('flag', true)
    flag.setDisplayName('Flag')
    flag.setDefaultValue(true)
    args << flag
    return args
  end

  def run(model, runner, user_arguments)
    super(model, runner, user_arguments)
    return false if !runner.validateUserArguments(arguments(model), user_arguments)
    factor = runner.getDoubleArgumentValue('factor', user_arguments)
    if factor < 0
      runner.registerError('Factor is negative')
      return false
    end
    if factor == 0
      runner.registerAsNotApplicable('Factor is zero')
      return true
    end
    chosen = runner.getOptionalWorkspaceObjectChoiceValue('construction', user_arguments, model)
    count = runner.getIntegerArgumentValue('count', user_arguments)
    flag = runner.getBoolArgumentValue('flag', user_arguments)
    runner.registerInfo("construction=#{chosen.empty? ? '' : chosen.get.nameString} factor=#{factor} count=#{count} flag=#{flag}")
    wall = OpenStudio::Model::Construction.new(model)
    wall.setName('Measure Wall')
    model.getSurfaces.each { |s| s.setConstruction(wall) if s.surfaceType == 'Wall' }
    OpenStudio::Model::PlantLoop.new(model)
    runner.registerFinalCondition('Walls changed')
    return true
  end
end

ZonalTestMeasure.new.registerWithApplication
