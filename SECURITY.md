# Security policy

## Reporting a vulnerability

Please report vulnerabilities privately through GitHub's **Report a vulnerability** button on the repository's Security tab, not in a public issue. Include steps to reproduce with made-up data. You should get a reply within a week.

## Supported versions

Only the latest release receives fixes.

## Scope

Senate handles private conversation history. The design and the risks it guards against are in [docs/threat-model.md](docs/threat-model.md). In short, version 0.1:

- makes no network requests and stores no credentials;
- reads export archives in memory, without extracting them;
- writes only inside its own data folder, plus the `CLAUDE.md` file you name with `senate link`;
- never writes inside Claude Code's `projects` folder.

Never attach real exports, chats, HAR files or cookies to an issue.
