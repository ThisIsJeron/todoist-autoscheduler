# Contributing

Issues and pull requests are welcome.

The code is plain Python 3.11+ with no dependencies. The tests need no network, no Todoist account and no calendar:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
```

For a change in scheduling behaviour, add a test that fails without it, and update [docs/scheduling-rules.md](docs/scheduling-rules.md) so the docs keep saying what the code does. Keep test data made up: no real task titles, IDs, email addresses or calendar IDs.
