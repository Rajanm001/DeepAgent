install:
	uv pip install --system -e .[dev]

run:
	python main.py

lint:
	ruff check .

test:
	pytest
