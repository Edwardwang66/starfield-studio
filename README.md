# Starfield Studio

**Simplest workflow: one folder, two devices.** The default English home screen now scans a shared EOS Utility / iPhone import folder. Choose one photo from each device, then **Align & save pair** to preserve originals and export aligned/cropped training candidates. No phone app or direct USB control is required. Native HEIC import is supported; rerun `Setup Mac.command` after updating. [Three-step guide and output layout](docs/SIMPLE_CAPTURE_PAIRS.md).

**Native Camera / USB recovery:** StarCapture is optional: import native iPhone Night mode photos from your Mac. Canon USB `-53` errors now include an EOS Utility folder-sync shortcut and better diagnostics; capture no longer opens an extra summary connection first. See [native capture and USB recovery](docs/NATIVE_CAMERA_WORKFLOW.md).

**Common-view setup:** After connecting both devices, take one reference per device and use **Align & crop reference pair**. Includes shared crops, overlay inspection, geometry JSON and reconnection invalidation. Rerun `Setup Mac.command` after updating. See [common-view alignment](docs/COMMON_VIEW_ALIGNMENT.md).

**2026-11-13: English app update.** Mac and iPhone interfaces are now English. The research workspace adds bounded-memory sigma-clipped fusion and a benchmark preparation report with explicit P0–P3 implementation status. See the [English setup and research workflow](docs/ENGLISH_RESEARCH_WORKFLOW.md).

**2026-11-12 更新：** Canon 明确选择 USB 端口并验证控制权；iPhone 增加握手/独立心跳及照片回执校验；新增实验分组和手机经典方法研究工作台。Mac 与 iOS 均需更新，详见 [更新、连接排错与研究工作流](docs/DEVICE_RESEARCH_UPDATE.md)。

在 Apple Silicon MacBook Pro 上使用的星空采集控制台：Canon EOS R5 Mark II USB 接入、iPhone RAW 无线传输、两路独立实时堆栈，以及可选的家中 RTX 5090 计算连接。

**这是可运行的首版工程系统。桌面测试已通过 macOS / Linux，iPhone 工程已通过 Swift 测试和未签名 Xcode 编译；iPhone / R5 II 真机联调仍需在你的设备上完成。** [构建验证记录](https://github.com/Edwardwang66/starfield-studio/actions/runs/41973661590)。不承诺设备快门硬同步，不将 Canon 图像混入 iPhone 成片，也不宣称已经追平相机。

## Mac 安装（第一次需联网）

```bash
git clone https://github.com/Edwardwang66/starfield-studio.git
cd starfield-studio
bash "Setup Mac.command"
bash "Start Studio.command"
```

私有仓库需要使用自己的 GitHub 登录；也可在 GitHub 的 Code 菜单选择 Download ZIP，解压后在该目录执行后两条命令。安装脚本使用 Python 3.12；已有 Homebrew 时会安装缺少的 Python 和 gphoto2。没有 Homebrew 时，先从 Python 官网安装 Python 3.12；Canon 也可用 EOS Utility 文件夹模式，无需 gphoto2。

打开 `http://127.0.0.1:8765`，输入启动窗口打印的访问令牌。安装后可双击 `Start Studio.command`。关闭服务用启动窗口中的 Control-C。数据默认保存在 `~/.starfield-studio`，与代码分开，更新代码不会删除照片。

**先点“演示”检查双路预览和导出。** 演示会新建明确标记的模拟会话；模拟图不能用于实验结果。

## 今晚的连接步骤

**新增双 USB 选项：** Canon 和 iPhone 可各用一根数据线连接 Mac。控制台「查看手机连接信息」选择「USB 数据线（个人热点）」并检测 Mac USB 地址，再填入手机。需要手机支持并开启个人热点；详细步骤见 [双 USB 连接](docs/USB_SETUP.md)。原 Wi-Fi 方式保留。

1. 两台设备各自上三脚架。Mac 与 iPhone 接同一个可信 Wi-Fi / 热点。无互联网也能本地运行。Mac 允许 Python 接受局域网连接；不要做路由器公网端口转发。
2. Canon 用数据 USB 线接 Mac，设置静态照片、手动曝光、手动对焦及 **RAW-only**。在控制台探测相机并开始拍摄。曝光时间 / ISO 在相机上设置；UI 的间隔是每次下载结束之后的等待时间。
3. USB 探测或拍摄失败时，停止 Studio 的 Canon USB 采集，启动 Canon 官方 EOS Utility，把自动下载目录设为一个独立文件夹，再在控制台监听该目录。两种方式不能同时占用相机。监听只导入启动后新完成的文件，已有文件可拖入 UI。先做 1 张验证，确保 R5 II 的 CR3 能被当前 LibRaw 解码。
4. 在 Mac 的 Xcode 打开 `ios/StarCapture/StarCapture.xcodeproj`，选择自己的签名团队和 iPhone，按 Run 安装。细节见 [iPhone 安装与同步](ios/StarCapture/README_Mac同步.md)。在 App 内启用 Mac 同步，填写控制台显示的 Mac 局域网地址、访问令牌和会话 ID；允许相机与本地网络权限。
5. 先拍 2 张短曝光验证传输，再启动正式 RAW 序列。iPhone 必须保持 App 前台；断网后保留 DNG 和上传队列，恢复后重试。应用只使用设备实际开放的 RAW / 曝光能力，不依赖机型名称或假设私有 Apple 夜景接口。
6. 预览随每张完成的照片更新；这不是视频 Live View。两路分别配准与合成，可导出 PNG 预览和 float32 RGB TIFF。原始照片、时间、SHA-256、RAW 模式和处理状态保留在会话目录。

## 已实现的处理

- RAW 通过 LibRaw 解码为线性 RGB，亮星质心匹配 + RANSAC 几何配准，背景平面校正，有效区域与噪声加权累计；单张不可配准时拒绝并显示原因。
- 默认最长边 2048 像素，适合现场渐进预览；可用 `python -m starfield --max-side 4096` 提高。**导出的 TIFF 也是这个工作分辨率，并非全分辨率研究重建。** 完整分辨率原始文件始终保留。
- 每次上传校验 SHA-256、原子保存，重复上传不重复计入；损坏照片不会破坏已有堆栈。重启后从原始照片重建当前会话。
- 暗场只作为校准原始文件保存，不参与亮场堆栈；当前版本尚未自动应用暗场模型。固定镜头、ISO、曝光、白平衡与 RAW 模式；改变设置时新建会话。自动曝光归一化、混合镜头 / 分辨率融合、前景分离和自动质量测光不在首版内。
- 手机延迟上传仍保存到原会话，不混入当前会话；在历史会话菜单重新打开即可重建。失败帧可重试。重置合成保留原始照片；重置前必须停止采集并等队列清空。

## 5090 计算连接（可选）

见 [远程工作站配置](docs/REMOTE_WORKER.md)。默认全部在 Mac CPU 上运行；不需要远程连接。远程模式由独立 worker 负责同一套处理，Mac 保留原始数据，只拉取小预览，完整 TIFF 按需下载。

CUDA 只加速累计部分，RAW 解码、星点配准和背景拟合仍在 CPU；是否更快取决于网络与实际数据。不能把“能用 5090”等同于完成性能加速验证。远程断线时原始文件照常保存，错误帧可重试；需要完全离线处理时取消远程环境变量并重启，自动从本地原片重建。

## 研究边界与实验记录

当前算法是传统、可解释的现场基线，不是 proposal 中尚待验证的创新算法。没有用星表生成暗星、没有训练网络，也没有利用 Canon 像素补全手机。

比较时拍同一片天空，记录相同总采集时间、等效视野与输出分辨率；保留 iPhone 单帧、原生夜景和本系统堆栈，以及 Canon 单帧 / 等时堆栈。相机与手机时间戳来自不同设备时钟，尚未校准；不要将其用于毫秒级同步测量。最终还需独立评测暗星检出率 / 假星率、PSF、背景噪声和亮度偏差，不能只看预览图平滑程度。

## 验证与故障排查

```bash
.venv/bin/python -m pytest -q
node --test tests/test_ui.cjs  # 可选；仅 UI 单元测试需要 Node
cd ios/StarCapture
bash tools/check-mac.sh       # 需要 Xcode；包含 iOS 编译检查
```

Python 测试包含配准 / 旋转、边界有效性、合成降噪与微弱星点、认证、校验、断点重传去重、会话恢复和远程传输。真实 Mac 构建、Apple 局域网权限、R5 II USB 兼容性与手机 RAW 解码仍需部署时验证。当前没有测得硬件运行速度、功耗或相机追平结果。

常见问题：

- 手机显示网络失败：使用 Mac 的局域网 IP，不能填 `127.0.0.1`；检查两设备网络隔离、防火墙与本地网络权限。HTTP 只允许可信私人局域网；外网用加密隧道。
- Canon 占用 / 无法识别：退出 EOS Utility 后再试 gphoto2，或反过来停止 gphoto2 后用 EOS Utility 文件夹模式。
- RAW 不支持：原始文件仍安全保存，错误会显示。不要把嵌入 JPEG 当 RAW 替代；保留样本，在更新 LibRaw 后重试。
- 上传积压：队列最多 128 张待处理、每张 256 MiB、每会话 4096 张。降低工作分辨率 / 拍摄频率，或换更快连接；不要关闭 iPhone 前台。
- 队列中少星 / 模糊帧被拒绝：重新检查对焦、曝光、天空遮挡。手动导入仅支持 DNG、CR3、CR2、TIFF、PNG、JPEG。

所有内容在用户设备和指定私有仓库内；没有遥测或公共云图像处理。使用 NumPy、OpenCV、LibRaw/rawpy、FastAPI 等依赖；没有复制 astroalign / HDR+ / ASTERIS 代码，科研比较中的这些项目需另行安装并遵守各自许可证。
## 背景校正 benchmark

现有照片的离线研究框架已加入：不校正、平面、二次曲面、平滑 RBF，输出对比图、背景图、局部放大、指标 CSV 和可离线查看的 HTML 报告。参见 [运行与实验说明](benchmarks/README.md) 和 [首轮报告](docs/benchmarks/pilot-20261105/index.html)。它独立于实时采集，不修改原始照片。
