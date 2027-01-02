#!/usr/bin/env bash
# Create a fresh, standalone review fixture. Run this from the pack checkout.
set -euo pipefail
mkdir "${1:?pass a new fixture directory}"
cd "$1"
git init -q -b main
git config user.name 'Super Board Fixture'
git config user.email fixture@example.invalid
git config core.hooksPath /dev/null
printf 'printf "subtotal=42\\n"\n' > total.sh
printf 'test "$(sh total.sh)" = "subtotal=42"\n' > verify.sh
git add total.sh verify.sh
git commit -qm 'Seed the review fixture'
git switch -qc review
printf 'printf "total=42\\n"\n' > total.sh
cat > verify.sh <<'TEST'
set -eu
test "$(sh total.sh)" = "total=42"
printf 'PASS: receipt total key and amount\n'
TEST
git add total.sh verify.sh
git commit -qm 'Report the receipt total'
