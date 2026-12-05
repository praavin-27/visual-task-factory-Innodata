PY ?= python3

.PHONY: demo status test
demo:
	$(PY) -m vtf demo --seed 42
status:
	$(PY) -m vtf status
test:
	$(PY) -m pytest -q

.PHONY: charts build ladder
ladder:
	$(PY) -m vtf ladder --seed 42
build:
	$(PY) -m vtf build --seed 42
charts:
	$(PY) -m vtf charts --seed 42 --per-kind 2 --out out/charts
