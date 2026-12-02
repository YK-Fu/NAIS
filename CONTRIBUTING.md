# Contributing

Run source checks with `python -m compileall -q nais tools` and
`python bootstrap.py --help` before submitting changes. Run the local unittest
suite when available; `tests/` is not distributed in this repository. Keep fixtures
local and isolate filesystem mutations in temporary projects. Never place credentials
or private study data in tests. Add platform behavior behind an adapter and include native CI
coverage. Mark compatibility claims as syntax-checked, locally tested, or live
verified. Preserve existing project/host settings on reconfiguration and removal.
Cluster implementations require the owner's site-specific procedures first.
