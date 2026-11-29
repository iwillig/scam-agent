## Python testing

Use pytest. Run a focused test with `pipenv run pytest tests/path_to_test.py` and the offline suite with `just test` when appropriate. Use plain assertions, parametrization for related examples, and fixtures such as `tmp_path` and `monkeypatch` for isolation. Keep concrete regression tests and cover important boundaries. Do not require a property-testing library that the project does not declare.

Provider smoke tests are opt-in: `just test-live` requires `SCAM_LIVE_MODEL` and credentials. Do not run live tests or expose credentials without considering provider access and cost.
