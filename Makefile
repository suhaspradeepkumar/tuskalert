.PHONY: install test lint local-fake local docker-build docker-run tf-init tf-plan tf-apply tf-destroy upload report

install:            ## install test tools
	pip install -r worker/requirements-dev.txt

test:               ## run all tests
	cd worker && pytest -v

lint:
	cd worker && ruff check .

local-fake:         ## try the flow with no model (decides from file names)
	cd worker && DETECTOR=fake python -m tuskalert.local ../photos --out ../out

docker-build:       ## build the worker image (about 3 GB, first build takes a while)
	docker build -t tuskalert-worker worker

local:              ## run the real model on ./photos inside Docker, boxed images go to ./out
	docker run --rm -v "$(PWD)/photos:/photos:ro" -v "$(PWD)/out:/out" \
	  -e TELEGRAM_BOT_TOKEN -e TELEGRAM_CHAT_ID --user root \
	  tuskalert-worker python -m tuskalert.local /photos --out /out $(if $(SEND),--send,)

tf-init:
	cd infra && terraform init

tf-plan:
	cd infra && terraform plan

tf-apply:
	cd infra && terraform apply

tf-destroy:         ## delete everything in AWS when you're done demoing
	cd infra && terraform destroy

upload:             ## make upload COUNT=300
	python scripts/upload_images.py --bucket $$(cd infra && terraform output -raw bucket) --folder photos --count $(or $(COUNT),0)

report:
	python scripts/report.py
