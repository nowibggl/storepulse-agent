.PHONY: install lint test eval-offline eval-live adk-web adk-run demo-sim demo-live tf-validate deploy-agent-engine

install:
	python3 -m pip install -e ".[dev]"

lint:
	ruff check storepulse_agent tests scripts

test:
	pytest -m "not integration" -v

eval-offline:
	pytest -m "eval and not integration" -v

eval-live:
	adk eval storepulse_agent evals/store_pulse.test.json --config_file_path=evals/test_config.json
	adk eval storepulse_agent evals/district_turnaround.test.json --config_file_path=evals/test_config.json

adk-web:
	adk web --port 8000

adk-run:
	adk run storepulse_agent

demo-sim:
	python3 scripts/run_demo.py --mode simulate

demo-live:
	python3 scripts/run_demo.py --mode live

tf-validate:
	cd infra/terraform && terraform init -backend=false && terraform fmt -check -recursive && terraform validate

deploy-agent-engine:
	bash scripts/deploy_agent_engine.sh
