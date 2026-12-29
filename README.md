# Constructivist AI Profile

**中文** | [English](README.en.md)

基于类构成主义几何色块风格的 GitHub 个人主页三幕循环动态 SVG 生成器与 GitHub Action。

角色形象基于 [ZipZipPipe (`lmy414/ai-chan-sheets`)](https://github.com/lmy414/ai-chan-sheets) 的 AI 拟人设定演绎，目前内置角色为 **`01_gemini`**。输出为单文件自包含 SVG（兼容 GitHub `<img>` 沙箱，无需外部脚本或字体请求），循环呈现三幕统计面板：全年贡献矩阵、代表自研仓库、语言占比与全局统计。

## 效果预览（`01_gemini` · Lorem Ipsum 示例数据）

<p align="center">
  <img src="./examples/01_gemini_profile.svg" width="100%" alt="01_gemini Constructivist Profile Showcase (Lorem Ipsum)" />
</p>

<p align="center">
  <img src="./examples/01_gemini_signature_lite.svg" width="626" alt="01_gemini Forum Identity Signature Showcase (Lorem Ipsum)" />
</p>

> 上方预览使用乱数假文（`lorem-ipsum`）与 README 展示压缩栅格（完整保留全部 78 帧动画与纯矢量字形，约 1.9 MiB）；实际 Action 默认输出全分辨率 2K 角色图层。

## 快速使用（GitHub Action）

在你的同名主页仓库 `<username>/<username>` 中新建 `.github/workflows/profile.yml`：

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
          # signature_output: dist/signature.svg,dist/signature.png # 可选：680x180 论坛三幕破框动态 SVG 签名（自动明暗双主题）与静态快照
          # signature_dark_output: dist/signature-dark.svg          # 可选：固定暗色版动态 SVG 签名
          # identity_signature_output: dist/signature-lite.svg      # 可选：<=200 KB 无动态数据 2.5D 三幕破框身份签名 SVG（626x174，零 <image> 标签，兼容论坛上传清洗）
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

在 `README.md` 中引用（将 `<username>` 替换为你的 GitHub 用户名；单提交无父 `output` 分支让 `main` 分支保持零生成物、零机器人刷屏）：

```markdown
<p align="center">
  <img src="https://raw.githubusercontent.com/<username>/<username>/output/constructivist_profile.svg" width="100%" alt="Constructivist Profile" />
</p>
```

## 可选个性化配置（`profile.toml`）

不提供配置文件即可直接按 GitHub 公开数据生成；如需自定义第一幕徽标或领域色带，可在主页仓库放置 `profile.toml`：

```toml
wordmark_svg = "brand/wordmark.svg" # 支持 {{PRIMARY}}、{{ACCENT}} 主题色占位符
ribbons = [
  "SPATIAL COMPUTING  //  FLOW VISUALIZATION",
  "MULTI-AGENT SYSTEMS  //  GRAPHICS",
]
character = "01_gemini"
```

## 本地运行

```bash
python3 scripts/render_profile.py --owner octocat --output dist/profile.svg
python3 scripts/build_readme_examples.py
python3 -m unittest discover -s tests -p "test_*.py" -v
```

## 许可证与致谢

- **代码**：[GPL-3.0](LICENSE)
- **角色图像资产**：衍生自 [ZipZipPipe (`lmy414/ai-chan-sheets`)](https://github.com/lmy414/ai-chan-sheets)，遵循 [CC BY-NC-SA 4.0](LICENSE-ASSETS.md)
- **内置字形轮廓**：[SIL OFL 1.1](assets/fonts/OFL.txt)
