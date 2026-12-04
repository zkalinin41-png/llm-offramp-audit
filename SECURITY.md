# Security

## Supported use

`llm-offramp-audit` runs on your machine. The default and `--demo` paths do not open a network connection. `--live` sends the redacted sample to the base URL you configure. Review `redacted.jsonl` before you do that.

## Reporting a vulnerability

Open a private security advisory on this GitHub repository, or email the maintainer listed on the repository. Please include the version and a short description. Do not include live API keys or real customer prompts in the report.

## What this tool does not promise

- The redactor matches common emails, phone numbers, and key-shaped strings. It will miss other personal data. It is not anonymization and not a GDPR compliance step.
- A spend cap is enforced in this process before each live call, using list prices in `pricing.yaml`. A provider can still bill differently. The cap is not a contract with the provider.
- Starter router configs contain `os.environ/...` references, not key values. Do not paste keys into them.
- Dependencies are installed from PyPI when you choose to install. This repository does not vendor them.

## Secrets in the tree

CI and tests must stay offline. If a real credential lands in a commit, rotate it. Do not open a public issue that contains the secret.
