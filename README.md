# cqface

QQ 超级表情（CQFace）GIF 资源存档。

- 站点：<https://cqface.p.wyf9.top/>，资源位于 `/dist/<face_id>.gif`
- 内容：`dist/` 下按表情 ID 命名的 GIF 文件，与 NextBridge 的 `db/cqface-gif/` 保持一致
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

表情资源源自 QQ 客户端，新增/替换 GIF 后直接覆盖 `dist/` 下同名文件即可，
文件名为纯数字表情 ID，不需要额外的索引文件。
