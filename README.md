# Constructivist AI Profile

**中文** | [English](README.en.md)

基于类构成主义几何色块风格的 GitHub 个人主页三幕循环动态 SVG 生成器与 GitHub Action。

角色形象基于 [ZipZipPipe (`lmy414/ai-chan-sheets`)](https://github.com/lmy414/ai-chan-sheets) 的 AI 拟人设定演绎，目前内置角色为 **`01_gemini`**。输出为单文件自包含 SVG（兼容 GitHub `<img>` 沙箱，无需外部脚本或字体请求），循环呈现三幕统计面板：全年贡献矩阵、代表自研仓库、语言占比与全局统计。

## 效果预览（`01_gemini` · Lorem Ipsum 示例数据）

**1. 主页三幕全量看板（`1040 × 430`）**

<p align="center">
  <img src="./examples/01_gemini_profile.svg" width="100%" alt="01_gemini Constructivist Profile Showcase (Lorem Ipsum)" />
</p>

**2. 每日动态数据全卡漫游论坛签名（`680 × 180`，外链 / GitHub Pages 托管，粒子块碰撞冲散与磁吸拼装）**

<p align="center">
  <img src="./examples/01_gemini_signature.svg" width="680" alt="01_gemini Dynamic Forum Signature Showcase (Lorem Ipsum)" />
</p>

**3. 无动态数据免洗漫游身份签名 Lite（`626 × 142`，`<= 200 KB` 零 `<image>` 标签，支持论坛直传）**

<p align="center">
  <img src="./examples/01_gemini_signature_lite.svg" width="626" alt="01_gemini Forum Identity Signature Showcase (Lorem Ipsum)" />
</p>

> 上方预览使用乱数假文（`lorem-ipsum`）并以 `quality = 25` 生成（完整保留全部帧与纯矢量字形）；实际 Action 默认以 `quality = 50` 输出（约半体积、`< 5 MB` 兼容 GitHub Camo 代理），也可设为 `100` 直出无损 2K 角色图层。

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
          # quality: 50                                              # 可选：20..100（默认 50，约半体积且 <5 MB 过 Camo；100 为原始 2K；25 为约 2 MB 轻量档）
          # signature_output: dist/signature.svg,dist/signature.png  # 可选：680x180 论坛三幕全卡漫游动态数据 SVG 签名与静态快照
          # signature_dark_output: dist/signature-dark.svg          # 可选：固定暗色版动态 SVG 签名
          # identity_signature_output: dist/signature-lite.svg      # 可选：<=200 KB 无动态数据 2.5D 三幕破框身份签名 SVG（626x142，零 <image> 标签，兼容论坛上传清洗）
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
  "DISTRIBUTED SYSTEMS  //  COMPILERS",
  "OPEN SOURCE  //  ARCHITECTURE",
]
character = "01_gemini"
quality = 50 # 20..100（默认 50；100 直出 2K 原图；25 轻量压缩）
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
