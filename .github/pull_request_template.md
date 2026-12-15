## Summary

Describe the problem and the change in one or two sentences.

## Changes

- 

## Testing

List the commands you ran and their results.

```text
ruff check backend
python -m pytest
python -m pytest -c backend/pyproject.toml drivers/*/tests
cd frontend && npm run build
```

## Screenshots

For UI changes, attach screenshots or a short recording captured with synthetic
demo data only.

## Checklist

- [ ] The change is scoped to one concern and has a descriptive Conventional Commits title.
- [ ] Tests were added or updated where behavior changed.
- [ ] Relevant documentation was updated.
- [ ] `ruff`, backend tests, driver tests and `npm run build` pass locally.
- [ ] The diff contains no secrets, tokens, private keys, internal hostnames, IP addresses, account names or customer data.
- [ ] New behavior is described truthfully; planned or unimplemented capabilities are not presented as available.
- [ ] The contribution is compatible with the Apache-2.0 license.
