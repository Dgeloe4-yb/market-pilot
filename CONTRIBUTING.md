# Contributing

Thanks for considering a contribution to Market Pilot.

## Workflow

1. Fork the repository.
2. Create a focused branch from `main`.
3. Make the smallest change that solves the stated problem.
4. Run the relevant checks locally.
5. Open a pull request that explains the problem, the change, and how it was verified.

## Required checks

Run the frontend production build:

```powershell
npm.cmd ci
npm.cmd run build
```

For backend changes, run every affected standalone test script from `collector`. For changes that span the backend, run all of them:

```powershell
Get-ChildItem collector\test_*.py | ForEach-Object {
  Push-Location collector
  try { ..\.venv\Scripts\python.exe $_.Name } finally { Pop-Location }
  if ($LASTEXITCODE -ne 0) { throw "Failed: $($_.Name)" }
}
```

## Data and security rules

- Do not commit API keys, passwords, tokens, private endpoints, or local environment files.
- Do not commit raw scraped data, personal data, user images, local databases, or production output.
- Use only data you are authorized to collect and process.
- Label every public demo dataset as synthetic or explicitly sanitized.
- Keep pull requests focused; unrelated refactors should be proposed separately.

By contributing, you agree that your contribution is licensed under the repository's Apache-2.0 license.
