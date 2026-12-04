# Contributing

Run source checks with `python -m compileall -q nais tools` and
`python bootstrap.py --help` before submitting changes. Run `python -m unittest discover -s tests -v`,
`python tools/check_portability.py`, and `python tools/check_wheel.py`.
Regression tests are tracked and run in CI. Keep fixtures synthetic and isolate
filesystem mutations in temporary projects. Never place credentials
or private study data in tests. Add platform behavior behind an adapter and include native CI
coverage. Mark compatibility claims as syntax-checked, locally tested, or live
verified. Preserve existing project/host settings on reconfiguration and removal.
Cluster implementations require the owner's site-specific procedures first.
