
.DEFAULT_GOAL := all

# Image configuration
REGISTRY ?= ghcr.io/kmdoor
IMG ?= kmdoor
IMG_TAG ?= $(shell git --no-pager log -1 --format="%ad" --date=format:"%Y%m%d")-$(shell git describe --tags --always --dirty --abbrev=6)
NAMESPACE ?= kmdoor
APP ?= kmdoor
HOST ?= test.com

# Go installation path
ifeq (,$(shell go env GOBIN))
GOBIN = $(shell go env GOPATH)/bin
else
GOBIN = $(shell go env GOBIN)
endif

SHELL = /usr/bin/env bash -o pipefail
.SHELLFLAGS = -ec

.PHONY: all
all: backend

##@ General

.PHONY: help
help: ## Display this help.
	@awk 'BEGIN {FS = ":.*##"; printf "\nUsage:\n  make \033[36m<target>\033[0m\n"} /^[a-zA-Z_0-9-]+:.*?##/ { printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2 } /^##@/ { printf "\n\033[1m%s\033[0m\n", substr($$0, 5) } ' $(MAKEFILE_LIST)

##@ Development

.PHONY: ut
ut: ## Run unit tests.
	go test -v -cover -coverprofile=coverage.out ./...
	go tool cover -func=coverage.out

##@ Build

.PHONY: backend
backend: ## Build Kasdoor backend binary.
	mkdir -p bin
	go build -o bin/kasdoor .

.PHONY: backend-vendor
backend-vendor: ## Build Kasdoor backend binary using vendor.
	mkdir -p bin
	go build -mod=vendor -o bin/kasdoor .

.PHONY: run
run: ## Run Kasdoor locally.
	go run ./main.go

.PHONY: docker-build
docker-build: ## Build Docker image.
	docker build -t ${REGISTRY}/${IMG}:${IMG_TAG} .

.PHONY: docker-push
docker-push: ## Push Docker image.
	docker push ${REGISTRY}/${IMG}:${IMG_TAG}

##@ Deployment

.PHONY: deploy
deploy: ## Deploy Kasdoor to Kubernetes.
	helm upgrade --install ${APP} manifests/casdoor --create-namespace --set ingress.enabled=true \
	--set "ingress.hosts[0].host=${HOST},ingress.hosts[0].paths[0].path=/,ingress.hosts[0].paths[0].pathType=ImplementationSpecific" \
	--set image.tag=${IMG_TAG} --set image.repository=${REGISTRY} --set image.name=${IMG} --version ${IMG_TAG} -n ${NAMESPACE}

.PHONY: dry-run
dry-run: ## Dry run for Helm install.
	helm upgrade --install ${APP} manifests/casdoor --set ingress.enabled=true \
	--set "ingress.hosts[0].host=${HOST},ingress.hosts[0].paths[0].path=/,ingress.hosts[0].paths[0].pathType=ImplementationSpecific" \
	--set "ingress.hosts[0].paths[0].pathType=ImplementationSpecific" \
	--set image.tag=${IMG_TAG} --set image.repository=${REGISTRY} --set image.name=${IMG} --version ${IMG_TAG} -n ${NAMESPACE} --dry-run

.PHONY: undeploy
undeploy: ## Undeploy Kasdoor from Kubernetes.
	helm delete ${APP} -n ${NAMESPACE}

.PHONY: clean
clean: ## Remove local build artifacts.
	rm -rf bin
