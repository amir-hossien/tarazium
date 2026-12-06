#!/usr/bin/env bash
set -euo pipefail

tools_dir=$(mktemp -d "${RUNNER_TEMP:-/tmp}/tarazium-security.XXXXXX")
cd "$tools_dir"

install_tool() {
  local tool=$1 url=$2 sha256=$3
  curl --fail --silent --show-error --location --retry 3 "$url" --output "$tool.tar.gz"
  printf '%s  %s.tar.gz\n' "$sha256" "$tool" | sha256sum --check
  tar -xzf "$tool.tar.gz" "$tool"
}

install_tool gitleaks \
  https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz \
  551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb
install_tool trivy \
  https://github.com/aquasecurity/trivy/releases/download/v0.77.0/trivy_0.77.0_Linux-64bit.tar.gz \
  c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6

printf '%s\n' "$tools_dir" >> "${GITHUB_PATH:?Set GITHUB_PATH to the runner path file}"
