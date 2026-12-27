# Constructivist AI Profile

[简体中文](README.md) | **English**

A Neo-Constructivist 3-plate cyclic animated SVG generator and GitHub Action for GitHub profile READMEs.

Adapted from the AI-personification character designs by [ZipZipPipe (`lmy414/ai-chan-sheets`)](https://github.com/lmy414/ai-chan-sheets), currently shipping **`01_gemini`**. Outputs a single self-contained SVG (compatible with GitHub's `<img>` CSP sandbox with zero external scripts or web fonts) cycling across three telemetry plates: full-year contribution calendar, featured source repositories, and byte-weighted language spectrum with global metrics.

## Quick Start (GitHub Action)

Create `.github/workflows/profile.yml` in your `<username>/<username>` repository:

```yaml
name: Daily Constructivist Profile

on:
  schedule:
    - cron: "0 0 * * *"
  workflow_dispatch:
  push:
    branches: [main]
    paths:
      - "profile.toml"
      - "brand/**"
      - ".github/workflows/profile.yml"

permissions:
  contents: write

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - uses: Dsssyc/constructivist-ai-profile@main
        with:
          output: assets/constructivist_profile.svg
          # config: profile.toml
          # signature_output: dist/signature.svg,dist/signature.png # Optional: 680x180 3-act pop-out animated signature SVG (auto light/dark) & static snapshot
          # signature_dark_output: dist/signature-dark.svg          # Optional: always-dark animated signature SVG
          # identity_signature_output: dist/signature-lite.svg      # Optional: <=200 KB (626x174, zero <image> tags) evergreen 2.5D 3-act animated identity signature
          # identity_signature_dark_output: dist/signature-lite-dark.svg

      - name: Commit updated SVG
        run: |
          if [[ -n "$(git status --porcelain -- assets/constructivist_profile.svg)" ]]; then
            git config user.name "github-actions[bot]"
            git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
            git add assets/constructivist_profile.svg
            git commit -m "chore: update constructivist profile [skip ci]"
            git push
          fi
```

Embed in `README.md`:

```markdown
<p align="center">
  <img src="./assets/constructivist_profile.svg" width="100%" alt="Constructivist Profile" />
</p>
```

## Optional Customization (`profile.toml`)

Works out of the box without configuration. Add `profile.toml` to customize the Plate I wordmark or domain ribbons:

```toml
wordmark_svg = "brand/wordmark.svg" # Supports {{PRIMARY}} and {{ACCENT}} tokens
ribbons = [
  "SPATIAL COMPUTING  //  FLOW VISUALIZATION",
  "MULTI-AGENT SYSTEMS  //  GRAPHICS",
]
character = "01_gemini"
```

## Local CLI

```bash
python3 scripts/render_profile.py --owner octocat --output dist/profile.svg
python3 -m unittest discover -s tests -p "test_*.py" -v
```

## License & Attribution

- **Source Code**: [GPL-3.0](LICENSE)
- **Character Art Assets**: Adapted from [ZipZipPipe (`lmy414/ai-chan-sheets`)](https://github.com/lmy414/ai-chan-sheets) under [CC BY-NC-SA 4.0](LICENSE-ASSETS.md)
- **Vector Font Outlines**: [SIL OFL 1.1](assets/fonts/OFL.txt)
