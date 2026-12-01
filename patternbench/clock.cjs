// Demo scenario time is fixed; scheduling and performance timers remain real.
const OriginalDate = Date;
const scenario = OriginalDate.parse(process.env.DEMO_SCENARIO_TIME || '2030-07-12T09:00:00Z');
class ScenarioDate extends OriginalDate {
  constructor(...args) { super(...(args.length ? args : [scenario])); }
  static now() { return scenario; }
}
global.Date = ScenarioDate;
