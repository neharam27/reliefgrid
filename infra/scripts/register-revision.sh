#!/usr/bin/env bash
# Registers a new revision of an ECS task definition that is identical to the newest one except
# for the image, and prints the new revision's ARN.
#
#   register-revision.sh FAMILY IMAGE
#
# Terraform owns everything about a task definition except which build it runs; this is how CD
# changes that, and how a rollback is made (docs/runbook.md).
set -euo pipefail

family=${1:?task definition family}
image=${2:?image}

definition=$(aws ecs describe-task-definition --task-definition "$family" --query taskDefinition --output json)

# Without a revision number, describe returns the newest active one. Strip what ECS fills in.
registered=$(
  jq --arg image "$image" '
    del(.taskDefinitionArn, .revision, .status, .requiresAttributes, .compatibilities,
        .registeredAt, .registeredBy)
    | .containerDefinitions[0].image = $image
  ' <<<"$definition"
)

aws ecs register-task-definition --cli-input-json "$registered" \
  --query taskDefinition.taskDefinitionArn --output text
