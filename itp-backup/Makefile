.PHONY: test lint format install clean

test:
	PYTHONPATH=src python3 -m unittest discover -s tests -t . -v

lint:
	ruff check src tests

format:
	ruff check --fix src tests

install:
	sudo ./install.sh

clean:
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
