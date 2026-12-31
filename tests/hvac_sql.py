"""A small `eplusout.sql` with the tables of EnergyPlus that the results of the systems are read from."""

import sqlite3


def make_sql(path, series, sizes=(), steps=3, frequency="Hourly", minutes=60, run_period=True):
    """Write a file.

    Args:
        path: Where to.
        series: (variable, key, unit) -> values, one for each step.
        sizes: Rows (object, description, value, unit).
        steps: Number of intervals of the run period; two warmup steps and a design day come before.
        frequency: Reporting frequency of all series.
        minutes: Length of an interval.
        run_period: False leaves only the design day, with the same values.
    """
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE ComponentSizes (CompType TEXT, CompName TEXT, Description TEXT, Value REAL, Units TEXT);
        CREATE TABLE ReportDataDictionary (ReportDataDictionaryIndex INTEGER PRIMARY KEY, IsMeter INTEGER,
            KeyValue TEXT, Name TEXT, ReportingFrequency TEXT, Units TEXT);
        CREATE TABLE EnvironmentPeriods (EnvironmentPeriodIndex INTEGER PRIMARY KEY, EnvironmentType INTEGER);
        CREATE TABLE Time (TimeIndex INTEGER PRIMARY KEY, Month INTEGER, Day INTEGER, Hour INTEGER, Minute INTEGER,
            Interval INTEGER, EnvironmentPeriodIndex INTEGER, WarmupFlag INTEGER);
        CREATE TABLE ReportData (ReportDataIndex INTEGER PRIMARY KEY, TimeIndex INTEGER,
            ReportDataDictionaryIndex INTEGER, Value REAL);
    """)
    db.executemany("INSERT INTO ComponentSizes VALUES ('', ?, ?, ?, ?)", sizes)
    db.executemany("INSERT INTO EnvironmentPeriods VALUES (?, ?)", [(1, 1), *([(2, 3)] if run_period else [])])
    db.execute("INSERT INTO ReportDataDictionary VALUES (1, 1, '', 'Electricity:Facility', ?, 'J')", (frequency,))
    times = [(1, 7, 21, 1, 0, minutes, 1, 1), (2, 7, 21, 2, 0, minutes, 1, 1)]
    times += [(3 + i, 7, 21, i + 1, 0, minutes, 1, 0) for i in range(steps)]
    if run_period:
        times += [(100 + steps + i, 1, 1 + i // 24, i % 24 + 1, 0, minutes, 2, 0) for i in range(steps)]
    db.executemany("INSERT INTO Time VALUES (?, ?, ?, ?, ?, ?, ?, ?)", times)
    first = 100 + steps if run_period else 3
    for i, ((variable, key, unit), values) in enumerate(series.items(), 10):
        db.execute("INSERT INTO ReportDataDictionary VALUES (?, 0, ?, ?, ?, ?)", (i, key, variable, frequency, unit))
        rows = [(1, i, -99.0), (2, i, -99.0), *((first + n, i, v) for n, v in enumerate(values))]
        db.executemany("INSERT INTO ReportData (TimeIndex, ReportDataDictionaryIndex, Value) VALUES (?, ?, ?)", rows)
    db.commit()
    db.close()
    return str(path)


def node(name, temperatures, flows):
    """Temperature and flow of an OpenStudio node."""
    return {
        ("System Node Temperature", name, "C"): temperatures,
        ("System Node Mass Flow Rate", name, "kg/s"): flows,
    }


HEATING_SERIES = {  # of `hvac_factory.heating` with the names of `NAMES`
    ("Plant Supply Side Outlet Temperature", "HOT WATER", "C"): [80, 81, 82],
    ("Plant Supply Side Heating Demand Rate", "HOT WATER", "W"): [3000, 2000, 1000],
    ("Plant Supply Side Cooling Demand Rate", "HOT WATER", "W"): [0, 0, 0],
    ("Boiler Heating Rate", "FIRST", "W"): [2000, 0, 1000],
    ("Boiler NaturalGas Rate", "FIRST", "W"): [2500, 0, 1250],
    ("Boiler Heating Rate", "SECOND", "W"): [500, 500, 500],
    ("Boiler Electricity Rate", "SECOND", "W"): [600, 600, 600],
    ("Baseboard Total Heating Rate", "RADIATOR ROOM 1", "W"): [100, 700, 300],
    ("Baseboard Total Heating Rate", "RADIATOR ROOM 2", "W"): [800, 100, 300],
    ("Zone Mean Air Temperature", "ROOM 1", "C"): [20, 21, 22],
    ("Zone Mean Air Temperature", "ROOM 2", "C"): [19, 20, 21],
    **node("FIRST OUTLET", [80, 20, 81], [0.1, 0, 0.2]),
}
NAMES = {"loop": "Hot Water", "b1": "First", "b2": "Second", "base": "Radiator"}
