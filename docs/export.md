# 导出与更新 GIF

仓库里的 `dist/*.gif` 由 `export.py` 从本机 QQ 客户端的表情资源生成。

## 依赖

- [uv](https://docs.astral.sh/uv/)（脚本用 PEP 723 声明，无第三方 Python 依赖）
- [ffmpeg](https://ffmpeg.org/download.html)（负责 APNG → GIF 转换）

## 用法

在仓库根目录：

```bash
uv run export.py
```

脚本按以下顺序定位源目录，取表情目录最多的一处：

1. `--src` 指定的目录
2. `CQFACE_SRC` 环境变量
3. 各平台默认位置：
   - Linux：`~/.config/QQ/nt_qq_*/`、`~/.local/share/QQ/`、`~/Documents/Tencent Files/`
   - macOS：`~/Library/Containers/com.tencent.qq/Data/Library/Application Support/QQ/`、`~/Library/Application Support/QQ/`
   - Windows：`%APPDATA%\Tencent\QQ`、`%LOCALAPPDATA%\Tencent\QQ`、`~/Documents/Tencent Files/`

最终指向形如 `nt_data/Emoji/BaseEmojiSyastems/EmojiSystermResource/` 的目录，
其中每个数字子目录对应一个表情，动画在 `<id>/apng/<id>.png`，静图在 `<id>/png/<id>.png`。

常用参数：

```bash
uv run export.py --ranges 419-470,500   # 只处理指定 ID
uv run export.py --force                # 重建与源不一致的已有 GIF
uv run export.py --dry-run              # 只打印计划，不写文件、不需要 ffmpeg
uv run export.py --index-only           # 只重建 dist/index.json，不访问源目录
uv run export.py --src /path/to/dir --out /tmp/check   # 指定源/输出目录
```

## 增量规则

脚本用 `manifest.json`（放在仓库根目录，不随 `dist/` 发布；用 `--out` 时写到该目录）
记录每个表情源文件的 sha256、转换参数版本以及产物帧数、时长、字节数。

一次运行时，每个表情按以下顺序判定：

- 产物帧数、总时长与源一致，且源文件 sha256 与 manifest 记录一致：无变化，跳过
- 产物帧数、总时长与源一致，但源文件已变（QQ 更新了画面）：默认跳过并提示，加 `--force` 重建
- 产物与源不一致：默认跳过并提示，加 `--force` 重建
- 源为静态 PNG，而 dist 中已有同名动画（如 `42.gif`）：保留原动画，加 `--force` 才覆盖
- dist 中的同名文件不是 GIF（如 `214.gif` 实际是 PNG 素材）：保留，加 `--force` 才覆盖

首次运行（没有 manifest）时，已与源一致的文件会直接采纳为无变化，只补生成缺失的表情。

dist 中本地 QQ 已不存在的表情不会被删除，避免破坏外部已引用的链接。

每次运行结束会写 `dist/index.json`，记录每个表情的尺寸、帧数、总时长与字节数；
源文件来自 APNG 的会带 `source` 字段，内容实为 PNG 的会带 `format: png`。
索引内容无变化时不会重写时间戳。

## 转换参数

```text
palettegen=stats_mode=diff:reserve_transparent=1
paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle
```

- 帧时长直接沿用 APNG 的 `fcTL` 延迟，不做固定帧率重采样，保留原动画的停顿
- `reserve_transparent` 保留透明通道，与 QQ 内的显示效果一致
- 修改上述参数后需要递增 `export.py` 中的 `PARAMS_VERSION`；版本变化会使已有 manifest
  条目失效，下次运行会在 `--force` 时按新参数重建（不加 `--force` 只提示）

## 与旧流程的区别

此前的做法是从 QQ 数据目录复制 APNG 到 `_export_png`，再上传到
[conv.krnl64.win](https://conv.krnl64.win/)（[ntkrnl64/krnlconvert](https://github.com/ntkrnl64/krnlconvert)）
在线转换后下载 ZIP。现在脚本在本地用 ffmpeg 完成同样的转换，不再需要手工上传。
