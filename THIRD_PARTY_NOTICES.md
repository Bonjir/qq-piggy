# 第三方组件

## NapCat v4.18.42 Windows Node x64

- 作者与版权：Copyright © 2024 Mlikiowa；NapCat 项目及其贡献者。
- 原项目：`NapNeko/NapCatQQ`。
- 本包来源：[XingYunStar/NapCatQQ v4.18.42 归档发布](https://github.com/XingYunStar/NapCatQQ/releases/tag/v4.18.42)。
- 原始附件名：`NapCat.Shell.Windows.Node.zip`。
- 完整 ZIP SHA-256：`77397ac38d66f46383e48f08f35d5f9d37ec575c22069f62d6c600e73b4521ed`。
- 完整授权文本：[LICENSE.NapCat.txt](vendor/napcat/LICENSE.NapCat.txt)，取自归档仓库同一版本的 `LICENSE`。

该授权允许附带完整授权文本及明确来源、版权信息的再分发，禁止商业用途；其他条件请阅读完整文本。本仓库没有修改 NapCat 代码，只将原始发行 ZIP 按字节切为三个分卷。按清单顺序连接后可恢复逐字节相同的原始 ZIP。

分卷文件和 SHA-256 清单位于 `vendor/napcat/`。所有分卷都直接存储在 Git 仓库中，无需 Git LFS；GitHub 的 Download ZIP 包含这些文件。`bootstrap.py` 只从本地分卷解压，不访问上游下载地址。

## Node.js 和其他组件

原始 NapCat 发行包包含 Node.js、QQ/Tencent 原生组件、原生依赖及 npm 依赖。相关组件版权属于其各自作者，本仓库不改变其授权，也不将其声明为本项目原创代码。

- 随包 Node.js 的 `--version` 为 `v22.11.0`；对应授权及第三方声明保存在 [LICENSE.Node.txt](vendor/napcat/LICENSE.Node.txt)，来源为 [Node.js v22.11.0 LICENSE](https://github.com/nodejs/node/blob/v22.11.0/LICENSE)。
- npm 依赖自带的 LICENSE、版权和 README 文件原样保留在压缩包内，解压后位于 `napcat/napcat/node_modules/`。
- 不包含个人 QQ 账号配置、登录数据库、二维码或运行日志。首次使用生成的数据位于忽略的本机目录中。
