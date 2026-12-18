.PHONY: setup data build test demo clean

setup:
	pip install -r requirements.txt

data:
	python scripts/generate_data.py --out data/raw

build: data
	python scripts/load_raw.py --batch 1
	python scripts/load_raw.py --batch 2
	python scripts/load_raw.py --batch 3
	dbt build

test:
	pytest -q

demo:
	python scripts/run_demo.py

clean:
	rm -rf warehouse target logs .pytest_cache
