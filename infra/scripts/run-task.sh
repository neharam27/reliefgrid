#!/usr/bin/env bash
# Runs a one-off Fargate task, waits for it, and fails (showing its log) unless it exited with 0.
#
#   run-task.sh CLUSTER SERVICE TASK_DEFINITION LOG_GROUP [COMMAND WORD...]
#
# SERVICE is any service in the cluster: its subnets and security group are borrowed, so this
# script needs no network settings. The command words, if given, replace the image's command.
set -euo pipefail

cluster=${1:?cluster}
service=${2:?service whose network settings to borrow}
task_definition=${3:?task definition}
log_group=${4:?log group}
shift 4

network=$(aws ecs describe-services --cluster "$cluster" --services "$service" \
  --query 'services[0].networkConfiguration' --output json)

overrides=()
if [ "$#" -gt 0 ]; then
  container=$(aws ecs describe-task-definition --task-definition "$task_definition" \
    --query 'taskDefinition.containerDefinitions[0].name' --output text)
  words=$(printf '%s\n' "$@" | jq -R . | jq -s .)
  overrides=(--overrides "$(jq -n --arg name "$container" --argjson command "$words" \
    '{containerOverrides: [{name: $name, command: $command}]}')")
fi

started=$(aws ecs run-task --cluster "$cluster" --launch-type FARGATE \
  --task-definition "$task_definition" --network-configuration "$network" \
  "${overrides[@]}" --output json)

task_arn=$(jq -r '.tasks[0].taskArn // empty' <<<"$started")
if [ -z "$task_arn" ]; then
  echo "ECS did not start the task:" >&2
  jq '.failures' <<<"$started" >&2
  exit 1
fi
echo "Started ${task_arn##*/}"

aws ecs wait tasks-stopped --cluster "$cluster" --tasks "$task_arn"

finished=$(aws ecs describe-tasks --cluster "$cluster" --tasks "$task_arn" --output json)
code=$(jq -r '.tasks[0].containers[0].exitCode // "none"' <<<"$finished")

container_name=$(jq -r '.tasks[0].containers[0].name' <<<"$finished")
stream="${container_name}/${container_name}/${task_arn##*/}"
aws logs get-log-events --log-group-name "$log_group" --log-stream-name "$stream" \
  --limit 100 --query 'events[].message' --output text 2>/dev/null | tr '\t' '\n' || true

if [ "$code" != "0" ]; then
  echo "The task exited with: $code" >&2
  jq -r '.tasks[0].stoppedReason' <<<"$finished" >&2
  exit 1
fi
echo "The task finished."
