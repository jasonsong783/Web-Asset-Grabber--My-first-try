# Web Asset Grabber（网址媒体下载器）

一个用 Python 编写的跨平台媒体识别与下载工具：把网页或视频链接粘贴进来，程序会自动找出页面中的图片、音频、视频，支持预览、试看、自由勾选，并统一保存为适合电脑、手机、电视播放的格式：

- 图片 → `.jpg`
- 音频 → `.mp3`
- 视频 → `.mp4`

![电脑版界面](images/computer.png)
![手机版界面](images/mobile.jpg)

## 下载最新版

| 平台 | 安装包 | 版本 | 环境要求 |
| --- | --- | --- | --- |
| Windows 电脑版 | [网址媒体下载器.exe](./网址媒体下载器.exe) | v2.4 | Windows 10 / 11，无需安装 Python 或播放器，双击即可使用 |
| Android 手机版 | [网址媒体下载器-手机版.apk](./网址媒体下载器-手机版.apk) | v3.3（versionCode 4） | Android 7.0 及以上，64 位（arm64）手机 |

文件校验值见 [SHA256SUMS.txt](./SHA256SUMS.txt)。

### 电脑版使用

1. 双击 `网址媒体下载器.exe`（首次启动需要解包内置组件，等待 3~8 秒属正常）。
2. 粘贴网址；整段“标题 + 短链接”的分享文字也可直接粘贴，程序会自动提取真实链接。
3. 点“扫描网页”，扫描结果**默认全部不勾选**。
4. 点任意一行可在右侧预览：
   - 图片：缩略图
   - 视频：视频画面截图 + 时长 / 分辨率 / 编码
   - 音频：波形图 + 时长 / 码率
5. 可点“试看 / 试听”（视频只截取前 30 秒），确认后勾选文件并点“开始下载”。
6. 默认保存到 `桌面\网页下载`，可自行修改保存位置。
7. 默认会智能保留动图 GIF、透明图片和无损音频；如果希望所有文件完全保留原始格式，可勾选顶部“保留原格式（不转换）”。

### 手机版使用

1. 将 `网址媒体下载器-手机版.apk` 发送到手机并安装；如提示“未知来源应用”，允许本次安装即可。
2. 粘贴网址或整段分享文字，点“识别”。
3. 点任意一行打开预览，可“试看 / 试听”或直接勾选；支持“全部 / 图片 / 音频 / 视频”筛选，“全选”作用于当前筛选结果。
4. 点“开始下载”，下载过程可随时停止。
5. 保存位置：
   - 图片 → 系统相册，`Pictures/网址媒体下载器`
   - 视频 → 系统相册，`Movies/网址媒体下载器`
   - 音频 → `手机存储/Download/网址媒体下载器`
6. 识别或下载失败时，点状态栏右侧的“日志”查看具体原因。
7. “设置”里可勾选“保留原格式（不转换）”；默认会智能保留动图、透明图片和无损音频。

## 支持的网站

### 已在本机实测可用

- **B 站**：下载视频时自动合并画面与声音为 mp4，也可只下载音频并转为 mp3
- **QQ 音乐**：歌曲 → mp3，MV → mp4
- **酷狗音乐**：支持 `https://www.kugou.com/song/#编号`、`/mixsong/编号.html`、`#hash=...` 等链接
- **网易云音乐**：歌曲 → mp3
- **酷我音乐**：歌曲 → mp3
- **普通网页**：页面中的图片、背景图、音频、视频

### 已内置解析器，需满足网络 / 登录 / 地区条件

通用解析引擎内置了 1700+ 站点规则，包括：

YouTube、Instagram、X（Twitter）、TikTok、抖音、Facebook、Twitch、Vimeo、Dailymotion、优酷、爱奇艺、腾讯视频、微博、喜马拉雅、AcFun 等。

这类站点能否下载取决于：

- 当前网络能否访问该网站（YouTube / Instagram / X / TikTok 等在国内通常需要代理）
- 是否需要登录（抖音、X、Instagram 等通常需要）
- 内容是否属于会员专享、付费、版权限制、地区限制或已下架

### 目前不支持

- **咪咕音乐**：取流接口需要账号签名，程序会在日志中明确提示未获取到内容
- 会员专享、付费购买、版权或地区受限的内容

## 登录状态（Cookie）

### 电脑版

1. 先在 Edge / Chrome / Firefox 中登录目标网站并打开内容，确认可以播放。
2. 建议先完全退出该浏览器，避免数据文件被占用。
3. 勾选程序顶部的“使用浏览器登录信息（需登录的站点）”，选择对应浏览器并确认提示。
4. 未勾选时程序不会读取浏览器数据；勾选后也只向目标站点域名发送匹配的 Cookie，跨站重定向会清除敏感请求头，不上传或另存。

### 手机版

1. 打开右上角“设置” → “登录状态（可选）”。
2. 填入登录网址（例如 `https://www.douyin.com/`），点“打开登录页面”。
3. 在应用内页面完成登录后点右上角“完成”，程序会自动填入 Cookie；也可以手动粘贴 Cookie。
4. 点“保存设置”后回到首页重新识别。Cookie 仅保存在本机，并且只会发送到原站点根域，不会发给第三方 CDN。

## 最新更新

### 电脑版 v2.4 / 手机版 v3.3（安全与稳定性加固）

- 修复 Cookie 范围问题：桌面版按目标域名过滤浏览器 Cookie；手机版 Cookie 只作用于原站点根域，不再拼进跨站 CDN 请求头
- 移除 TLS 证书错误后自动 `verify=False` 的不安全重试；证书错误会明确失败
- 手动跟随最多 5 次重定向，逐跳校验目标地址；跨站重定向时清除 Cookie、Authorization、Referer
- 默认拒绝 localhost、回环、私网、链路本地和云元数据地址，并拒绝 URL 内嵌账号密码
- 增加资源上限：网页 8 MB、CSS 3 MB、媒体条目 1000 条、单文件 4 GB、图片 1 亿像素
- 网页/样式表/媒体/缩略图读取均带大小边界并及时关闭连接；Range 探测使用流式响应，不再把整个文件读入内存
- FFmpeg 流媒体协议白名单移除 `file`，并拒绝请求头中的 CR/LF 注入
- 后台大小探测改为每线程独立 Session；下载线程的界面日志全部经主线程事件队列更新
- yt-dlp 只认可本次下载新生成且非 `.part` 的文件；临时 Cookie 文件随机命名、权限受限、用后删除
- 动图 GIF、透明 PNG/WebP、FLAC/WAV 等无损音频默认保留原格式；新增“保留原格式（不转换）”选项
- `--selftest`、`--previewtest`、`--dltest`、`--uicheck` 失败时返回非零退出码
- 仓库新增依赖清单、离线测试、GitHub Actions、Windows 构建脚本、第三方许可声明和完整 Android 源码

### 手机版 v3.2

### 手机版 v3.2

- 图片、视频直接写入系统相册（MediaStore / 媒体扫描），不再只放在 Download 文件夹
- 补齐 Android 版 FFmpeg 缺失的运行库：`libc++_shared.so`、`libcrypto.so.3`、`libandroid-support.so`、`libexpat.so.1`、`libandroid-posix-semaphore.so`，修复“画面与声音合并失败 / CANNOT LINK EXECUTABLE”错误
- 适配 Android 15 状态栏、挖孔屏、底部导航栏/手势区和输入法安全区域
- 自动从“标题 + 短链接”的整段分享文字中提取网址
- B 站短链与 412 拦截自动回退到专用解析接口
- 新增应用内登录页面、识别/下载日志、筛选与停止功能

### 电脑版 v2.3

- 自动从分享文字中提取真实链接
- B 站短链 / 412 自动回退
- 手机版 Pillow 不支持的 WebP / AVIF 等图片格式改由 FFmpeg 兜底转换，保证图片输出 `.jpg`

### 电脑版 v2.2 及之前

- 预览图片缩略图、视频截图、音频波形，支持前 30 秒试看/试听
- 扫描结果默认不勾选，增加“已选 N 项”提示
- B 站视频自动合并画面与声音；B 站、QQ 音乐、网易云、酷我、酷狗等站点专用解析
- 内置 yt-dlp 通用解析引擎，支持 YouTube、Instagram、X 等 1700+ 站点

## 仓库文件

| 文件 | 说明 |
| --- | --- |
| [网址媒体下载器.exe](./网址媒体下载器.exe) | Windows 电脑版可执行程序（单文件，内置 Python / yt-dlp / FFmpeg） |
| [网址媒体下载器-手机版.apk](./网址媒体下载器-手机版.apk) | Android 手机版安装包（原生界面 + Chaquopy Python 3.13 + Android FFmpeg） |
| [网址媒体下载器-源码.py](./网址媒体下载器-源码.py) | 电脑版 / 手机端共用的解析下载核心源码 |
| [使用说明.txt](./使用说明.txt) | 电脑版详细说明 |
| [手机版使用说明.txt](./手机版使用说明.txt) | 手机版详细说明 |
| [SHA256SUMS.txt](./SHA256SUMS.txt) | 发布文件 SHA-256 校验值 |
| [requirements.txt](./requirements.txt) / [requirements-dev.txt](./requirements-dev.txt) | 源码运行与开发/测试依赖 |
| [tests/test_security.py](./tests/test_security.py) | Cookie 域隔离、重定向清头、内网拒绝、资源上限、格式保持等离线测试 |
| [android/](./android/) | Android 手机版完整源码与运行库准备脚本 |
| [scripts/build_windows.ps1](./scripts/build_windows.ps1) | Windows 源码测试与 PyInstaller 打包脚本 |
| [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md) | FFmpeg、yt-dlp、Chaquopy 等第三方组件许可说明 |
| [LICENSE](./LICENSE) | MIT 许可证 |

## 安全与隐私设计

- **TLS**：始终校验证书，不自动降级为不安全连接
- **Cookie**：按目标站点域筛选；跨站重定向清除 `Cookie` / `Authorization` / `Referer`
- **SSRF 防护**：默认只允许公网 http/https，拒绝本机、内网、链路本地、元数据地址及 URL 凭据
- **资源边界**：网页、CSS、媒体条目、单文件大小和图片像素均有上限
- **FFmpeg**：流媒体输入不允许 `file` 协议，请求头禁止换行注入
- **并发**：大小探测使用独立会话；界面更新统一经主线程队列
- **自检**：失败场景返回非零退出码，可用于 CI 或脚本判断

## 验证情况

- 电脑版 v2.4 已通过内置自检：链接识别、资源扫描、下载与格式保持正常；界面自检通过
- 手机版 v3.3 已通过 Gradle Release 构建与 APK v2 签名验证
- 手机版内置的 Android FFmpeg 已完成共享库依赖闭合检查（76 个可达依赖库全部可解析）
- 手机端桥接逻辑已用真实网址验证扫描、图片/视频/音频预览、试看片段、下载与格式转换
- `tests/test_security.py` 的 10 项离线测试全部通过，覆盖 Cookie 域隔离、TLS/重定向策略、内网拒绝、超限文件关闭响应、动图/透明图/无损音频保持
- 网站接口和页面结构会不定期调整；若个别站点失败，请附上应用内“日志”内容反馈

## 技术栈

- **桌面界面**：Python 3.13 + Tkinter
- **手机界面**：原生 Android Java UI + Chaquopy（内嵌 CPython 3.13）
- **网页解析**：requests、BeautifulSoup、站点专用 API + yt-dlp（1700+ 站点解析器）
- **图片处理**：Pillow；无法直接解码的格式（如 WebP / AVIF）由 FFmpeg 兜底转 `.jpg`
- **音视频处理**：FFmpeg（桌面版 7.1；手机版为 Android arm64 预编译库）
- **打包**：Windows 用 PyInstaller 单文件；Android 用 Gradle + Chaquopy + Android SDK 35
- **测试与 CI**：pytest / unittest 离线安全测试，GitHub Actions 自动运行

## 从源码构建与测试

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
.\scripts\build_windows.ps1
```

Android 工程位于 [android/](./android/)，构建步骤和 Keystore 环境变量见 [android/README.md](./android/README.md)。

## 已知限制

- 手机版目前仅提供 `arm64-v8a`（64 位 ARM）版本，适合绝大多数 Android 7.0+ 手机
- 国外网站需要手机/电脑网络本身可访问；国内网络环境通常需要代理
- 登录后的会员专享、付费、版权或地区受限内容无法绕过网站授权
- 网页由前端脚本动态生成、且没有任何可解析接口时，可能无法列出资源
- 视频与音频转换依赖 FFmpeg，超长视频的合并/转码耗时取决于手机性能
- 通用站点解析由 yt-dlp 完成，其内部网络请求受 yt-dlp 自身策略管理；本程序对入口 URL、直链和自带下载路径执行安全校验

## 使用须知

请只下载你有权保存的内容（自己的素材、公开免费资源或已获授权文件），遵守目标网站的使用条款与版权规定。B 站、抖音、腾讯视频、爱奇艺、QQ 音乐、网易云音乐、YouTube、Instagram、X 等网站内容版权归各自权利人所有，请勿用于侵权传播或商业用途。

## License

[MIT](./LICENSE) © 2026 jasonsong783
