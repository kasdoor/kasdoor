
.DEFAULT_GOAL := all

# Image configuration
REGISTRY ?= ghcr.io/kmdoor
IMG ?= kmdoor
IMG_TAG ?= $(shell git --no-pager log -1 --format="%ad" --date=format:"%Y%m%d")-$(shell git describe --tags --always --dirty --abbrev=6)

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

