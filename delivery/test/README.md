# Test scripts

Standalone checks belong here. Run component test suites from their existing locations.

The Lambda insights smoke test targets the Zappa `dev` stage, which currently serves production. It is a legacy script that imports the former `app.insights.tools` module and needs updating to the current coaching adapter before use.
