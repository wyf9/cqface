# cqface

QQ 超级表情（CQFace）GIF 资源存档。

- 站点：<https://cqface.p.wyf9.top/>，资源位于 `/dist/<face_id>.gif`
- 内容：`dist/` 下按表情 ID 命名的 GIF 文件，与 NextBridge 的 `db/cqface-gif/` 保持一致
- 索引：`dist/index.json` 记录每个表情的尺寸、帧数、总时长与字节数
- 用例：NextBridge 在渲染 QQ 合并转发消息时，用 `forward_render_cqface_gif`
  指向本仓库的部署地址来引用表情图片

## 本地预览

```sh
python3 -m http.server 8000
# 打开 http://localhost:8000/dist/1.gif
```

## 部署

通过 GitHub Pages 发布 `dist/` 目录，访问域名为 `cqface.p.wyf9.top`。

## 更新

表情资源源自 QQ 客户端的 `nt_data/Emoji/BaseEmojiSyastems/EmojiSystermResource/`。
导出脚本会自动定位该目录，把本地已有表情的 APNG 转换成 GIF 写入 `dist/`：

```sh
uv run export.py
```

需要 uv 与 ffmpeg。增量规则、参数与各平台路径见 [docs/export.md](docs/export.md)。

也可以手动把 GIF 覆盖到 `dist/` 下，文件名为纯数字表情 ID；随后运行
`uv run export.py --index-only` 刷新 `dist/index.json`（不需要本机有 QQ 表情目录）。
