# Use of AI log

## 2026-12-21 — Establish assignment documentation workflow

### Relevant user prompts

The student requested that the project's instructions require both a decisions log and an AI-use log to be updated at every commit, in accordance with deliverables (i) and (ii). The student explicitly authorized creating `AGENTS.md`, committing and pushing the changes, and later requested another attempt after adjusting the Windows sandbox configuration.

### Tasks performed by AI

- Read `take_home_assignment_2026-27.pdf` to confirm the short-paper and AI-disclosure requirements.
- Drafted and created `AGENTS.md`, `DECISIONS.md` and `USE_OF_AI.md` with the requested documentation workflow.
- Investigated Windows Codex sandbox errors after terminal and filesystem operations failed; researched the documented MXC sandbox option and guided the student through changing the setting. The student applied the configuration change and independently verified the repository status in PowerShell.
- No dataset analysis, econometric estimation, numerical results or research conclusions were generated for the assignment in this entry.

### Relevant troubleshooting queries

- `Codex Windows sandbox CreateProcessWithLogonW failed 1920 3 Codex app Windows fix openai`
- `site:developers.openai.com codex Windows sandbox troubleshooting elevated unelevated Windows Codex`

### Verification and limitations

The sandbox configuration change allowed file-editing calls to succeed, but the terminal launcher still reports that the bundled PowerShell executable is an MSIX-packaged app incompatible with the MXC container. Git commit and push cannot be claimed until verified.
