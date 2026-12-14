.PHONY: test demo sweep gate
test:
	python3 -m unittest discover -s tests -v

demo:
	python3 -m siliconlens report examples/portfolio.json

sweep:
	python3 -m examples.prepare

gate:
	python3 -m siliconlens report examples/portfolio.json --gate
