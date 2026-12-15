---

### 4. `.github/ISSUE_TEMPLATE/feature_request.md`

```markdown
---
name: Feature Request
about: Propose a new capability, UX improvement, or token-optimization idea
title: "[Feature]: "
labels: ["enhancement"]
assignees: []
---

### Problem Statement
Describe the workflow friction, missing capability, or token-efficiency gap you encountered.

### Proposed Solution
Describe how you envision this working in `gemcode` (CLI flags, TUI behavior, config options, etc.).

### Token-Budget & Scope Alignment
`gemcode` keeps its total tool-calling schema under **1,500 tokens** and system prompt under **600 tokens** so it runs smoothly within Gemini API Free Tier limits.
- [ ] This proposal does not bloat tool schemas or prompt overhead unnecessarily.
- [ ] If proposing a tool change, existing tools (`run_shell`, `patch_file`, etc.) cannot cleanly cover this use case.

### Alternatives Considered
Any workarounds or alternative designs you considered.

### Willingness to Contribute
- [ ] I would like to open a pull request to implement this feature.