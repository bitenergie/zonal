# Reporting measure of the tests (test_export_measures.py)
class ZonalReporting < OpenStudio::Measure::ReportingMeasure
  def name = 'Zonal Reporting'
  def description = 'Reports nothing.'
  def modeler_description = ''
  def arguments(model) = OpenStudio::Measure::OSArgumentVector.new

  def run(runner, user_arguments)
    super(runner, user_arguments)
    true
  end
end

ZonalReporting.new.registerWithApplication
