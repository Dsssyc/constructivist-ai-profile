# Constructivist AI Profile

[简体中文](README.md) | **English**

A Neo-Constructivist 3-plate cyclic animated SVG generator and GitHub Action for GitHub profile READMEs.

Adapted from the AI-personification character designs by [ZipZipPipe (`lmy414/ai-chan-sheets`)](https://github.com/lmy414/ai-chan-sheets), currently shipping **`01_gemini`**. Outputs a single self-contained SVG (compatible with GitHub's `<img>` CSP sandbox with zero external scripts or web fonts) cycling across three telemetry plates: full-year contribution calendar, featured source repositories, and byte-weighted language spectrum with global metrics.

## Preview (`01_gemini` · Lorem Ipsum Sample Data)

<p align="center">
  <img src="./examples/01_gemini_profile.svg" width="100%" alt="01_gemini Constructivist Profile Showcase (Lorem Ipsum)" />
</p>

<p align="center">
  <img src="./examples/01_gemini_signature_lite.svg" width="626" alt="01_gemini Forum Identity Signature Showcase (Lorem Ipsum)" />
</p>

> Shown above with synthetic `lorem-ipsum` telemetry and README-compressed character rasters (all 78 animation frames and pure vector typography preserved at ~1.9 MiB); the GitHub Action outputs full-resolution 2K character layers by default.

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

      - name: Read remote output branch lease
        id: output_lease
        run: |
          set -euo pipefail
          remote_line="$(git ls-remote --heads origin refs/heads/output)"
          printf 'expected_sha=%s\n' "${remote_line%%[[:space:]]*}" >> "${GITHUB_OUTPUT}"

      - uses: Dsssyc/constructivist-ai-profile@main
        with:
          output: ${{ runner.temp }}/constructivist_profile.svg
          # config: profile.toml
          # signature_output: dist/signature.svg,dist/signature.png # Optional: 680x180 3-act pop-out animated signature SVG (auto light/dark) & static snapshot
          # signature_dark_output: dist/signature-dark.svg          # Optional: always-dark animated signature SVG
          # identity_signature_output: dist/signature-lite.svg      # Optional: <=200 KB (626x174, zero <image> tags) evergreen 2.5D 3-act animated identity signature
          # identity_signature_dark_output: dist/signature-lite-dark.svg

      - name: Publish SVG to parentless output branch
        env:
          EXPECTED_SHA: ${{ steps.output_lease.outputs.expected_sha }}
          SVG_PATH: ${{ runner.temp }}/constructivist_profile.svg
        run: |
          set -euo pipefail
          blob_sha="$(git hash-object -w "${SVG_PATH}")"
          tree_sha="$(printf '100644 blob %s\tconstructivist_profile.svg\n' "${blob_sha}" | git mktree)"
          commit_sha="$(
            GIT_AUTHOR_NAME="github-actions[bot]" \
            GIT_AUTHOR_EMAIL="41898282+github-actions[bot]@users.noreply.github.com" \
            GIT_COMMITTER_NAME="github-actions[bot]" \
            GIT_COMMITTER_EMAIL="41898282+github-actions[bot]@users.noreply.github.com" \
            git commit-tree "${tree_sha}" -m "chore: publish constructivist profile"
          )"
          git push --force-with-lease="refs/heads/output:${EXPECTED_SHA}" origin "${commit_sha}:refs/heads/output"
```

Embed in `README.md` (replace `<username>` with your GitHub handle; publishing to a single-commit parentless `output` branch keeps `main` free of generated blobs and daily bot commits):

```markdown
<p align="center">
  <img src="https://raw.githubusercontent.com/<username>/<username>/output/constructivist_profile.svg" width="100%" alt="Constructivist Profile" />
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
python3 scripts/build_readme_examples.py
python3 -m unittest discover -s tests -p "test_*.py" -v
```

## License & Attribution

- **Source Code**: [GPL-3.0](LICENSE)
- **Character Art Assets**: Adapted from [ZipZipPipe (`lmy414/ai-chan-sheets`)](https://github.com/lmy414/ai-chan-sheets) under [CC BY-NC-SA 4.0](LICENSE-ASSETS.md)
- **Vector Font Outlines**: [SIL OFL 1.1](assets/fonts/OFL.txt)
