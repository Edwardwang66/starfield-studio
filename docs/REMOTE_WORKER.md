# 可选的 5090 电脑连接

Mac 本机处理不依赖远程电脑。远程模式把每张原始照片传给 Windows 电脑，返回预览；点击导出时才下载线性 TIFF。iPhone 和 Canon 始终使用不同的处理序列。

**当前 CUDA 只加速加权累加。** RAW 解码、背景估计、星点检测及配准仍在 CPU 上执行。因此，这条连接已经可供后续更重的算法使用，但不能据此宣称现有算法在 5090 上更快。网络传输可能比 Mac 本机处理慢。CUDA 和真实设备的性能需要在实际机器上测量。

## 1. Windows 启动 worker

在仓库中包含 `pyproject.toml` 的目录运行，使用 Python 3.11–3.13：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
$env:STARFIELD_WORKER_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$env:STARFIELD_WORKER_DATA = "$env:LOCALAPPDATA\StarfieldWorker"
$env:STARFIELD_WORKER_MAX_SIDE = '2048'
$env:STARFIELD_WORKER_BACKEND = 'cpu'
.\.venv\Scripts\python.exe -m starfield.worker
```

保存 worker token，并将同一个值填入 Mac 的 `STARFIELD_REMOTE_TOKEN`。不要将 token 提交到仓库。重新启动 worker 时继续使用同一个 token；临时环境变量在关闭终端后不会保存。

要使用 CUDA，在这个虚拟环境中按 [PyTorch 官方安装选择器](https://pytorch.org/get-started/locally/)安装适配 Windows、NVIDIA 驱动和显卡架构的 CUDA 版本。然后验证实际的张量运算，而不只检查能否导入：

```powershell
.\.venv\Scripts\python.exe -c "import torch; assert torch.cuda.is_available(); x=torch.ones(1024,device='cuda'); print(torch.cuda.get_device_name(0), x.sum().item())"
$env:STARFIELD_WORKER_BACKEND = 'cuda'
.\.venv\Scripts\python.exe -m starfield.worker
```

`cuda` 模式在 CUDA 不可用时明确失败；`auto` 模式可退回 CPU，结果中的 `backend` 会显示实际执行位置。验证命令或首次处理若出现 GPU 架构不支持，应安装匹配的 PyTorch/驱动，或先使用 `cpu`。

## 2. Mac 连接到 Windows

推荐通过现有 SSH 服务或私人 VPN 连接。以下 SSH 示例要求 Windows 的 SSH 服务已配置好，而且 Mac 能通过局域网或私人 VPN 到达它。它不会替你安装 SSH 服务或修改路由器。

在 Mac 的一个终端保持以下连接：

```bash
ssh -N -L 8766:127.0.0.1:8766 windows_user@windows_host
```

在另一个 Mac 终端、项目目录中启动 Studio：

```bash
export STARFIELD_REMOTE_URL='http://127.0.0.1:8766'
read -s STARFIELD_REMOTE_TOKEN
export STARFIELD_REMOTE_TOKEN
.venv/bin/python -m starfield --host 0.0.0.0
```

执行 `read` 后粘贴 worker token 并回车，输入不会回显。Mac Studio 的访问 token 与远程 worker token 是两回事：手机填写的是 Mac Studio 启动时显示的访问 token。

Worker 默认只监听 `127.0.0.1:8766`。不要把此 HTTP 端口直接开放到公网。若使用私人 VPN 直接访问，可以给 `--host` 指定 Windows 的 VPN 地址；仅允许你的 Mac 访问。远程电脑需要开机且保持联网。

## 3. 验证、故障恢复与导出

先在 Mac 界面运行演示数据，确认手机和相机两栏分别生成预览，`backend` 与预期一致，然后导出 TIFF。演示数据只验证连接和算法管线，不证明实拍画质。

- 每次传输校验 SHA-256；重复重试不会重复累加同一张照片。
- 原始照片先保存到 Mac。网络中断后，照片会显示处理失败；连接恢复后在界面重试即可。
- Worker 保留收到的有效原片；重启或内存淘汰后，会按顺序重新构建该序列。重建时间随帧数增加。
- Worker 最多保留 4 个活跃序列在内存中。旧序列只从内存移除，磁盘原片保留；不同拍摄会话不会因此被限制为 4 次。
- 恢复过程中无法解码的原片会保留在 `rejected-on-restore` 目录，并在响应的 `restore_warnings` 中报告，不会阻止其他原片恢复。
- 点击导出才传回 float32 RGB TIFF。2048 × 2048 的 TIFF 约 50 MB；它可能需要较长时间。
- Worker 磁盘中的旧会话不会自动删除。确认 Mac 已保留所需原片后，可在 worker 停止时按实际需要清理专用数据目录。

## 算法与输出的边界

当前处理为：线性 RAW 解码 → 低阶背景平面估计 → 亮星质心与 RANSAC 几何配准 → 有效区域、噪声方差加权平均。未在单帧中检测到的暗星也参与全部像素的配准和累加；不使用 Canon 图像补全手机，也不生成星点。

默认预览和 TIFF 的最长边为 2048，最高可设为 4096；它们不是原片全分辨率重建。原片完整保留。RAW 支持取决于 LibRaw 对实际文件的支持；无法解码的 ProRAW 不会退而使用 DNG 中的嵌入预览冒充线性数据。PNG/JPEG 使用近似逆 sRGB，仅适合预览流程；外部 TIFF 按线性输入处理，需要用户确认编码。

同一序列应保持镜头、ISO、曝光和焦点固定。天空配准会移动前景，当前没有天空/前景分层、畸变标定、暗场标定、热像素模型或绝对测光校准。背景平面去除也可能改变真实的宽尺度天体结构。相机追平 benchmark、研究创新模块以及手机端独立处理仍需另行验证。
