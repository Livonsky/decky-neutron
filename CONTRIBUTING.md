# Contributing

## Report a bug

Open an issue with:

- Plugin version, Decky Loader version and SteamOS version.
- What you did, what you expected and what happened.
- Whether Elite Dangerous and the plugin panel were open.
- A screenshot for layout problems, or a short relevant log excerpt for backend problems.

Remove commander names, account identifiers, local paths and other private details from logs before sharing them. Never include passwords, tokens or complete personal journals.

## Develop locally

1. Fork and clone the repository.
2. Install dependencies with `pnpm install --frozen-lockfile`.
3. Create a branch for your change.
4. Run `pnpm run typecheck`, `python3 -m unittest discover -s tests -v` and `pnpm run build`.
5. Use `pnpm run package` to create an installable ZIP.
6. Describe the problem, the resulting behavior and the checks performed in your pull request.

Changes to gamepad focus, on-screen keyboard activation, clipboard behavior or layout need Steam Deck checks. A successful TypeScript build does not verify those interactions.

Keep build outputs, credentials and personal game fixtures out of commits. Keep deployment backups outside Decky's `plugins` directory.

## Module data and attribution

New FSD constants need a traceable source. Do not infer unsupported module statistics from their names. Preserve upstream licenses and update the data-source documentation when changing the bundled catalogue.
