# 给任意 session 的 GLB 预览提示词

> 2026-11-14 起，本段已收编进流程文档，**新 session 不需要再单独粘贴**：
> `AGENTS.md` §5.2 / `docs/195` §3.7（step 8）/ `docs/155` Phase E / `docs/173` §5 交付定义。
> 本文件保留作细则与手工兜底（换机器、换端口、服务异常时看这里）。

```
【GLB 局域网预览 · 固定入口】

本机已有一个常驻的静态 GLB 预览服务，任何 session 生成 GLB 后都用它给用户看，不要自己另起 web 服务。

1) 确认服务活着（缺省端口 8911，静态根 = 仓库根 /Volumes/flash/Game Dev/plant-param-system）
   cd "/Volumes/flash/Game Dev/plant-param-system" && ./tools/glb_preview.sh status
   未运行就起：
   ./tools/glb_preview.sh start
   端口被占：PORT=8912 ./tools/glb_preview.sh start

2) 拼链接（GLB 必须在仓库根之下，可用软链）
   ./tools/glb_preview.sh url exports/<你的目录>/<你的文件>.glb
   输出形如 http://192.168.10.6:8911/web/glb_preview/index.html?model=../../exports/<目录>/<文件>.glb

3) 参数
   ?model=<相对 web/glb_preview/ 的路径>   ← 必须是相对页面，通常 ../../exports/...
   ?mode=tex | plain | wire                材质 / 白模 / 线框
   ?bg=#ececec | #2b2b2b | #ffffff | #000000
   ?spin=1                                 自动旋转
   ?manifest=<可选>                        植物 quad 资产的 manifest（仅 quad_viewer 用，通用页忽略）

4) 页面能力（无需额外开发）
   左栏：三角/顶点/网格数/贴图数/包围盒(m)/NORMAL 有无/COLOR_0 有无
   拖放本地 .glb 直接看（不经服务器）
   自动隐藏材质名为 floor 的地面网格；缺 NORMAL 自动 computeVertexNormals；
   transparent+map 自动降级成 alphaTest=0.45（避免 quad 卡半透明排序闪烁）

5) 出图验证（本机 Chrome 无头 + 软渲染，fps 显示 0 属正常）
   "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --no-sandbox \
     --enable-webgl --enable-unsafe-swiftshader --window-size=1500,950 --virtual-time-budget=40000 \
     --screenshot=/tmp/<名字>.png "<上面的链接，把 192.168.10.6 换 127.0.0.1>"
   截图 >5MiB 时先 sips -Z 1100 到 /tmp 再 Read。

6) 交付措辞
   把链接直接给用户（局域网内手机/平板可开），不要只说"我截了个图"。
   若资产是 quad 卡线（叶/花都是贴片），额外说明 alphaMode 已按 cutout 处理。
```

## 服务文件
- 服务脚本：`tools/glb_preview.sh`（start / stop / status / url）
- 页面：`web/glb_preview/index.html`
- PID / 日志：`.run/glb_preview.pid` / `.run/glb_preview.log`
- 依赖（three r160 addons）：`web/vendor/`（已就位，无需重下）

## 换端口 / 换机器
- `PORT=8912 ./tools/glb_preview.sh start`：换端口。
- 局域网 IP 由 `ipconfig getifaddr en0` 取；换网络后重跑 `status` 会打印新地址。
