# Constructivist AI Profile

**中文** | [English](README.en.md)

基于类构成主义几何色块风格的 GitHub 个人主页三幕循环动态 SVG 生成器与 GitHub Action。

角色形象基于 [ZipZipPipe (`lmy414/ai-chan-sheets`)](https://github.com/lmy414/ai-chan-sheets) 的 AI 拟人设定演绎，目前内置角色为 **`01_gemini`**。输出为单文件自包含 SVG（兼容 GitHub `<img>` 沙箱，无需外部脚本或字体请求），循环呈现三幕统计面板：全年贡献矩阵、代表自研仓库、语言占比与全局统计。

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

      - uses: Dsssyc/constructivist-ai-profile@main
        with:
          output: assets/constructivist_profile.svg
          # config: profile.toml
          # signature_output: dist/signature.svg,dist/signature.png # 可选：680x180 论坛三幕破框动态 SVG 签名（自动明暗双主题）与静态快照
          # signature_dark_output: dist/signature-dark.svg          # 可选：固定暗色版动态 SVG 签名
          # identity_signature_output: dist/signature-lite.svg      # 可选：<=200 KB 无动态数据 2.5D 三幕破框身份签名 SVG（626x174，零 <image> 标签，兼容论坛上传清洗）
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

在 `README.md` 中引用：

```markdown
<p align="center">
  <img src="./assets/constructivist_profile.svg" width="100%" alt="Constructivist Profile" />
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
python3 -m unittest discover -s tests -p "test_*.py" -v
```

## 许可证与致谢

- **代码**：[GPL-3.0](LICENSE)
- **角色图像资产**：衍生自 [ZipZipPipe (`lmy414/ai-chan-sheets`)](https://github.com/lmy414/ai-chan-sheets)，遵循 [CC BY-NC-SA 4.0](LICENSE-ASSETS.md)
- **内置字形轮廓**：[SIL OFL 1.1](assets/fonts/OFL.txt)
