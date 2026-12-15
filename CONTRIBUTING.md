### `CONTRIBUTING.md`

```markdown
# Contributing to gemcode

Thank you for helping improve **gemcode**! Because token efficiency and workspace safety are our core invariants, please follow the guidelines below when submitting changes.

---

## Development Setup

```bash
git clone https://github.com/your-org/gemcode.git
cd gemcode
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[dev]"