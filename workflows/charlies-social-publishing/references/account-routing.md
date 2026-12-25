# Destination resolution

Use a private local allowlist shaped like the fictitious
[example](../assets/accounts.example.json). It is not a session, an observed
inventory or authority. Never commit account data or credentials. For this
simulation use fictional identifiers and a separate simulated destination
inventory only. No discovery, account switching or remote requests.

For each requested platform and language, ask the user to resolve any
ambiguity to an exact account identifier. Match the complete triple
(`platform`, `account`, `language`) exactly once in both `accounts` and
`destinations`. Never derive the second list by copying the first.
An absent, ambiguous or mismatched destination blocks the whole batch.
Use one row per platform/account pair, one finished language variant per
batch. Review translations and other masters separately.
