.PHONY: run test evaluate check
run:
	python3 app.py

test:
	python3 -m unittest discover -s tests -v

evaluate:
	python3 evaluate.py --dataset data --k 5 --output outputs/evaluation.json --csv outputs/queries.csv

check: test
	python3 -m compileall -q app.py evaluate.py diagnose.py toolrex tests
	node --check static/app.js
	node --check tests/frontend_dom_test.js
