# ResolveAI V1 release checklist

**Release decision — Ready with documented limitations.** The local synthetic demo is ready for a private GitHub push when the owner authorizes it. Make the repository public after reviewing the private Actions result, staged contents and licensing choice.

## Release audit and verification

- Fixed a container CI blocker. The approval persistence smoke script contained literal plus characters in two curl commands. It now uses shell continuations. The credential-signature step also fails on scanner errors. Application workflow code was unchanged.
- Reviewed source, package pins, demo configuration, documentation, runtime exclusions and results. Command-line progress output belongs to evaluation and seeding commands. A separate dependency vulnerability audit is configured in CI. No packages were removed during release preparation.
- Updated the README and interview guidance to distinguish deterministic, exposed live development and historical held-out results. Added four reproducible demos and a sanitized evaluation summary. Historical runtime artifacts remain intact locally.
- Ruff reported **All checks passed!**. Dependency verification reported **No broken requirements found.** Pytest reported **47 passed, 1 deselected in 32.97s**. The deselected case is the credential-gated Gemini integration. The full suite included the existing Streamlit interaction test.
- FastAPI returned **HTTP 200** at `/health` with synthetic mock mode and BM25. Streamlit returned **HTTP 200** at `/_stcore/health`. The four demos were exercised against the running API. VPN, approved lockout and clarified VPN resolved. The email outage escalated as P1. [Demo script](DEMO.md)
- The final scan verified all 111 publication paths and found zero common credential or workstation-path signature matches. It excluded the CI signature definitions from pattern matching. The public demo bearer tokens are intentionally documented. [Demo security boundaries](../SECURITY.md)
- All checked relative Markdown file links resolve. The workflow YAML parsed, and all ten CI shell blocks passed a local Git Bash syntax check. This is static validation. The GitHub jobs are pending their first run.

Local verification commands:

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q -o faulthandler_timeout=75
```

Start the services as shown in the [README](../README.md#9-setup--run-instructions-windows-powershell). Use `Invoke-WebRequest http://127.0.0.1:8000/health` and `Invoke-WebRequest http://127.0.0.1:8501/_stcore/health`, then follow the [demo script](DEMO.md). Linux dependency installation, vulnerability auditing, Docker building, non-root checks, and checkpoint persistence across a container restart are configured in [ResolveAI CI](../.github/workflows/ci.yml). Docker was unavailable locally and GitHub Actions has yet to run. Gemini, full-browser recording, and any live held-out evaluation were outside this release verification.

## Publication contents

The exact initial staging allowlist is [PUBLICATION_FILES.txt](PUBLICATION_FILES.txt). It includes the application, synthetic fixtures and knowledge documents, tests, dependency files, CI, documentation and [sanitized release results](../evaluation/RELEASE_RESULTS.md).

Keep these local:

- `.env`, other secret files, local Streamlit secrets, keys and private configuration. The example environment file is included.
- Virtual environments, caches, model weights, vector indexes, IDE settings and temporary files.
- Local databases, SQLite journals/WAL and checkpoint/approval-delivery databases.
- All evaluation work directories, logs and raw traces, including `evaluation/local_runs/` and the generated legacy dashboard files `evaluation/results_latest.json`, `evaluation/results_latest.csv` and `evaluation/per_scenario_latest.csv`. Run the offline evaluator locally to regenerate the dashboard inputs if desired.

## GitHub setup

Recommended repository name is **resolveai**. Suggested description is “Local synthetic IT service desk with LangGraph workflows, scoped diagnostics, human approval, and verified remediation.” Suggested topics are `agentic-ai`, `langgraph`, `fastapi`, `streamlit`, `human-in-the-loop`, `itsm`, `rag`, `sqlite`, and `ollama`.

MIT is a short permissive option for broad reuse. Apache-2.0 is also permissive and includes an explicit contributor patent grant and additional notice requirements. Check ownership and any third-party terms before adopting either. The owner retains the license decision. [MIT terms](https://choosealicense.com/licenses/mit/) · [Apache-2.0 terms](https://choosealicense.com/licenses/apache-2.0/) · [GitHub licensing guide](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)

The following commands are for the repository owner to run after authorizing Git writes. Use PowerShell from the project root with Git and GitHub CLI installed. If you choose a license, create its file and explicitly stage it after reviewing it.

```powershell
git init -b main
git --literal-pathspecs add --pathspec-from-file=docs/PUBLICATION_FILES.txt
git status --short
git diff --cached --name-only
git diff --cached --stat
git diff --cached --check
git diff --cached
# Proceed after verifying the staged files and the intended Git author identity.
git commit -m "Prepare ResolveAI V1 portfolio release"
```

```powershell
gh auth login --hostname github.com --git-protocol https
gh auth setup-git
$repo = 'YOUR-GITHUB-USERNAME/resolveai'
gh repo create $repo --private --source=. --remote=origin --description 'Local synthetic IT service desk with LangGraph workflows, scoped diagnostics, human approval, and verified remediation.'
git remote -v
git push -u origin main
gh repo edit $repo --add-topic agentic-ai,langgraph,fastapi,streamlit,human-in-the-loop,itsm,rag,sqlite,ollama
gh run list --repo $repo --workflow ci.yml --branch main --limit 10
$runId = Read-Host 'Enter the run ID for the pushed commit'
gh run watch $runId --repo $repo --exit-status
gh run view $runId --repo $repo --json headSha,conclusion,jobs
```

Confirm the run's SHA matches `git rev-parse HEAD` and both jobs succeeded. Inspect logs with `gh run view $runId --repo $repo --log`, including failed or retried runs. GitHub makes Actions history and logs visible when a private repository becomes public. Review repository metadata and choose whether to apply an open-source license before changing visibility. [GitHub CLI repository creation](https://cli.github.com/manual/gh_repo_create) · [Watch a workflow run](https://cli.github.com/manual/gh_run_watch) · [Visibility consequences](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility)

```powershell
# Run only after successful private verification and an explicit visibility decision.
gh repo edit $repo --visibility public --accept-visibility-change-consequences
gh repo view $repo --json nameWithOwner,visibility,url
```

## Portfolio recording and resume

Follow the [four-minute recording script](DEMO.md). Start with the mock/synthetic mode banner. Show the VPN read-back result, a reviewer decision, the resumed clarification and P1 outage escalation. Keep historical or live aggregate results separate from the recorded mock demo.

- Built a synthetic IT service desk using FastAPI, Streamlit, LangGraph and SQLite checkpoints, with scoped diagnostics, clarification and verified remediation.
- Implemented hash-bound human approvals, restart reconciliation and idempotent governance recording validated by crash-injection and concurrent-process tests.
- Evaluated deterministic and live Llama3 workflows and benchmarked BM25, MiniLM and hybrid retrieval using explicit evidence and policy metrics.
