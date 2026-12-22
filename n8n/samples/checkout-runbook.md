# Checkout latency runbook

When checkout latency exceeds the SLO, first check the deployment timeline, then
inspect API error rates and database connection saturation.

Roll back only after confirming the regression and notifying the incident lead.
Record the rollback time and the affected release in the incident channel.
