#!/bin/bash
# Test the Anthropic SDK in AWS Lambda through Zappa.

script_dir="$(cd "$(dirname "$0")" && pwd)" || exit 1
cd "$script_dir/../../zappa" || exit 1

zappa invoke dev "$(cat "$script_dir/test_lambda_insights.py")" --raw
