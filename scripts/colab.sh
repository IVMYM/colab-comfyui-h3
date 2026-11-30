#!/usr/bin/env bash
# Usage: ./scripts/colab.sh <colab-subcommand-and-args...>
# Wrapper for google-colab-cli with a dedicated config file and assign-retry defaults.
# Set COLAB_CLI_CONFIG to your session JSON (see README). Example:
#   export COLAB_CLI_CONFIG="${HOME}/.config/colab-cli/comfy-h3-metro.json"
set -euo pipefail
CONFIG="${COLAB_CLI_CONFIG:-${HOME}/.config/colab-cli/comfy-h3.json}"
if [ ! -f "$CONFIG" ]; then
  echo "Missing Colab CLI config: $CONFIG" >&2
  echo "Create it with: colab config create --name <session> --write-config $CONFIG" >&2
  exit 1
fi
export COLAB_CLI_ASSIGN_RETRIES="${COLAB_CLI_ASSIGN_RETRIES:-0}"
exec colab --config "$CONFIG" "$@"
