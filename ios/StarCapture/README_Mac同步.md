# StarCapture → Starfield Studio

这是集成进 Starfield Studio 仓库的 iPhone 采集端。使用现有 AVFoundation 主摄 RAW 工作栈；支持哪些 RAW 格式、ISO 和单帧曝光时长，均在连接真机后查询。没有假定某个 iPhone 型号的能力，也没有调用苹果相机 App 的私有夜景管线。

## 在 Mac 安装

1. 打开 `StarCapture.xcodeproj`，选择 StarCapture target → Signing & Capabilities → 你的 Apple Team。按需更改 Bundle Identifier。
2. 连接 iPhone，启用开发者模式，选择真机作为运行目标，Run。
3. 允许相机、局域网权限。只有启用姿态记录时才需要运动权限。
4. 先在 Mac 的 Starfield Studio 中新建会话。手机与 Mac 连接同一可信 Wi-Fi 或个人热点。
5. 打开手机的「Mac 实时同步 → 连接设置」，填写 Mac 的局域网地址（例如 `http://192.168.1.2:8765`）、配对密钥和会话 ID，保存并启用。不能填写 `localhost` 代替 Mac 地址：手机上的 localhost 是手机自己。
6. 拍摄一张测试 RAW。确认手机显示已同步、Mac 显示 iPhone 一帧，再启动完整序列。

## 工作方式

新增「USB（个人热点）」连接引导：iPhone 与 Canon 各用数据线接 Mac，手机开启个人热点；在 Mac 控制台选择 USB 并检测地址，填入 App。需要套餐支持个人热点。关闭两端 Wi-Fi 后试传，确认使用有线网络。切换连接不会自动修改旧上传队列，已有待传记录可用下述更正入口恢复。详见 [双 USB 步骤](../../docs/USB_SETUP.md)。

- 每张 DNG 先原子写入手机的 Captures 文件夹和帧记录，再排入持久化上传队列。
- 手机计算 SHA-256，使用 PUT 请求直接从文件传输，避免把一组 RAW 放入内存。Mac 必须校验 SHA-256 后才确认。
- 队列保存到 `MacSync/queue.json`；成功收到 2xx 后记录完成。超时/掉线采用 5–120 秒指数退避重试；再次打开 App 会继续。重发使用相同帧 ID；Mac 的哈希去重处理重复确认。
- 上传目的地址和会话 ID 在入队时固定，更换当前会话不会把已排队的数据放入新会话。配对密钥按服务器地址保存在系统钥匙串。
- 如果地址/会话 ID 填错导致队列持续失败，点击「暂停同步」并等待当前一张结束；修改连接设置中的地址、密钥和会话 ID，点击「更正待传照片的目标会话…」并确认。此操作原子保存更正后的队列后恢复同步，保留所有帧 ID、路径、拍摄时间、Light/Dark 和 RAW 类型；保存失败则恢复旧队列。已确认的照片不会移动。若旧服务器已收到照片但确认丢失，旧会话也可能留有该帧，正式实验应检查重复来源。
- 原始 DNG 始终保留在手机。上传失败不影响已经完成的本地保存。不要卸载 App；卸载会删除本机文件。
- 上传保留 Light / Dark 和 Bayer RAW / ProRAW 标记。Dark 帧供校准保存，不进入实时星空堆栈；Bayer 和 ProRAW 不应在同一研究组混合比较。详细曝光/ISO/对焦信息仍在手机的 `frames.jsonl`，正式实验请一起导出归档。
- 如果保存成功后 App 意外退出、尚未来得及排队，可以从「拍摄文件夹与 ZIP 导出」选择「将此组同步到当前 Mac 会话」。同一会话中已经排队/确认的文件不会重复排队。
- 保持 App 在前台且不要锁屏。当前版是前台采集与上传；系统后台执行和持续拍摄不作保证。
- 当前版同步文件，不是硬件同步快门。`captured_at` 传输的是记录的 request UTC，不能当作精确曝光起始时间。Canon 和 iPhone 的曝光时间差需要在 benchmark 中单独记录。

## 网络说明

App 支持局域网明文 HTTP 和使用正常受信任证书的 HTTPS。HTTP 仅允许私有 IPv4、链路本地、Tailscale 地址和 `.local` 名称；所有 HTTP 重定向均拒绝。因为 Mac 地址由用户动态填写，Info.plist 使用 `NSAllowsArbitraryLoads` 以兼容 iOS 的 IP 地址 ATS 行为；应用层限制目标地址。不要把 Mac 服务公开暴露到互联网，使用可信热点或加密私有网络。

Apple ATS 参考：
- https://developer.apple.com/documentation/bundleresources/information-property-list/nsapptransportsecurity/nsallowsarbitraryloads
- https://developer.apple.com/documentation/bundleresources/information-property-list/nsapptransportsecurity/nsallowslocalnetworking

## 验证范围

Windows 只能运行项目文件、plist 和 Swift 文件引用的结构检查：

```sh
python3 tools/check-project.py
```

在 Mac 上执行以下完整检查（需要 Xcode）：

```sh
bash tools/check-mac.sh
```

它运行 Swift 核心测试（包括队列持久化/地址校验）、plist 检查及未签名 iOS 编译。首次真机使用还须验证：允许局域网后能上传；关闭 Mac 网络后队列保留；恢复后自动传输；强制关闭重开后继续；错误密钥不会删除照片。此仓库没有声称已经完成真实 iPhone / R5 II 硬件测试。
