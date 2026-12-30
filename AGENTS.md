# MarketMetrics project instructions

All six MarketMetrics chats must use **Superpowers and Ponytail on every task**, including questions, reviews and handoffs. Start with Superpowers to select and follow the relevant workflow. Apply Ponytail to choose the smallest complete solution and reuse existing project patterns. Verify the outcome before reporting completion. If either plugin is unavailable, tell the owner which is missing and how you will proceed.

Start with the [roadmap](docs/roadmap.md), [approved decisions](docs/decisions.md) and [six-chat workflow](docs/feature-development-workflow.md). Read the relevant brief and [verification evidence](docs/verification.md). Roadmap Organisation alone updates feature status. Check branch, revision and working tree before work. Preserve other changes and agree on shared files before parallel work.

Require explicit owner approval for implementation and separate explicit acceptance after independent verification. Confirm Git and deployment authority for each operation. **Pushes to main run validation only.** Manual dispatch on main can deploy and migrate production after validation passes. Check the [production guide](DEPLOYMENT.md) and [workflow](.github/workflows/deploy-production.yml) first.

Read the [project guide](README.md), [API routes](app/api/routes/), [frontend client](frontend/src/lib/api.ts), [frontend notes](frontend/README.md), [models](app/orm_models/) and [migrations](migrations/versions/) as relevant. Match checks to the change using the [verification guide](docs/verification.md). Use disposable data for tests. Keep secrets, tokens and personal data out of commits, logs and handoffs. Preserve private PostgreSQL access and the educational scope of financial outputs.

Send only the targeted milestone handoffs in the workflow. Record missing receipts on the roadmap. A file edit alone establishes no delivery.
