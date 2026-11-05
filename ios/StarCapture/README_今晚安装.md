# StarCapture：今晚安装与拍摄

这是供项目采集数据的原生 iPhone App 源码工程，不是已签名的 IPA。支持 iOS 17+，安装时应使用支持你手机当前 iOS 的 Xcode。没有第三方依赖，不需要服务器、Node、CocoaPods 或付费开发者账户才能在自己的手机上试用。

**当前验收状态：Windows 上已运行数据审计工具的测试；尚未运行 Xcode 编译、Swift 测试或 iPhone 真机测试。必须先在室内完成下面的验收，再带出去使用。**

## 1. 装到 iPhone

1. 将整个 `StarCapture` 文件夹或交付的 ZIP 复制到 Mac，在本地解压。不要只复制某个 Swift 文件。
2. 打开 **`StarCapture.xcodeproj`**。不要把 `Package.swift` 当作相机 App 工程打开；它只用于核心逻辑测试。
3. 在 Xcode 的 Settings → Apple Accounts 中登录你的 Apple 账户。
4. 点工程 → Targets → StarCapture → Signing & Capabilities，勾选 Automatically manage signing，Team 选择自己的 Personal Team。若 Bundle Identifier 已被占用，改为自己唯一的名称，例如 `com.yourname.StarCaptureTonight`。
5. 用数据线连接并解锁 iPhone，按提示信任电脑。顶部运行设备选择真实 iPhone，不要选择 Simulator。
6. 若提示 Developer Mode，按 Xcode 提示到 iPhone 的设置 → 隐私与安全 → 开发者模式开启并完成重启确认。首次准备设备可能需要等待。
7. 按 **⌘R**。允许相机权限。姿态记录默认关闭；需要时再开启并允许运动权限。

免费 Personal Team 的安装签名通常需在 7 天后重新构建安装。这不影响今晚使用。[Apple 账户说明](https://developer.apple.com/help/account/basics/about-your-developer-account) · [真机运行](https://developer.apple.com/documentation/Xcode/running-your-app-on-simulated-or-physical-devices) · [Developer Mode](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device)

可先在 Mac 终端进入本文件所在目录，运行：

```bash
bash tools/check-mac.sh
```

它运行核心逻辑测试、plist 检查和不签名的 iOS 构建。通过后仍须用 Xcode 的 Team 签名和真机运行。若报 `xcode-select` 指向 CommandLineTools，请在 Xcode → Settings → Locations 中选择已安装 Xcode 的 Command Line Tools；若设备系统版本不受支持，需要更新相应 Xcode。

## 2. 出门前必须试一次

- **单张：** 保持默认 Bayer RAW，选择 1 张，延时 0 秒。确认界面显示保存 1 张。
- **文件：** 打开“文件 → 我的 iPhone → StarCapture → Captures”，检查对应文件夹存在 `frame_0001.dng`、`frames.jsonl` 和 `session.json`。用 Mac 的 RAW 查看工具打开 DNG，检查图片和 EXIF，不能只看后缀。
- **连拍：** 选择 16 张，确认实际得到 16 个不同的 DNG，曝光与 ISO 没有意外漂移。
- **停止：** 再开始一组，中途点击停止，确认当前帧写完后结束，之前文件仍在。
- **切后台：** 在测试组中切到其他 App，确认该组结束并保留已保存的文件。回到 App 后手动开始新组。
- **导出：** 打开“拍摄文件夹与 ZIP 导出”，导出一组 ZIP 到“文件”或 AirDrop，解压核对原图和日志。打包需要额外存储空间，原始文件夹不会被删除。
- **可选姿态：** 单独先测试一次权限与 `motion.csv`。姿态记录失败可关闭后重拍；拍摄星空的最小版本不依赖 IMU。

如果只列出 ProRAW，说明当前相机配置没有暴露 Bayer RAW；App 不会自动换 JPEG。ProRAW 是含计算摄影处理的 DNG，必须在实验中独立标记。

## 3. 今晚的第一组建议

下面是试拍起点，不是对 iPhone 18 Pro Max 最优参数的测量结论。

1. 固定三脚架，选星点明显、没有大面积强灯光的天空，擦净主摄镜片。
2. 选择 Bayer RAW（设备实际提供时）。曝光先用约 1 秒或设备允许的更短上限，ISO 先试 800，再按实拍调整。界面显示的“硬件范围”才是此配置的单张曝光能力，原生夜景的倒计时不能直接套用。
3. 点击“应用参数到预览”，用亮星和 3× 预览精调对焦，再拍一张检查。滑块 1.0 并不保证准确无穷远。预览放大不会改变拍摄视野。
4. 先拍 16 张试验，再拍 32 张正式序列；启动延时 5 秒、保存后间隔 0.5 秒。每张写好才拍下一张，因此总时长并非“帧数 × 曝光”。
5. 在同一组中保持设置不变，保留所有原图。初期勿以“看起来更亮”代替对焦、过曝和噪声检查。本版记录实际光圈但不提供光圈控制。
6. 同一取景交替拍苹果原生 Night mode Auto / Max 与自定义 RAW 组，记录开始、结束及出图时间。切换 App 会结束当前组，先等它保存完。
7. 使用 Canon 24 mm 拍对应参考；焦距、光圈、ISO、曝光各自记录，并保留 RAW。
8. 条件允许时，在相近温度下遮光拍一组 Dark：参数保持一致、选 Dark 标签，并确保遮光材料不透光、手不压镜头。不要把黑色天空照片当作暗场。

开始拍摄后不要锁屏或切后台。App 会在拍摄期间防止自动息屏，但不能阻止系统相机中断。出现错误时保留文件夹；不要卸载 App 来“重置”，卸载会删除它的本机数据。

## 4. 文件含义与数据检查

```text
Captures/<UTC时间>_light_sky01_<唯一编号>/
  session.json       # 参数、相机能力、计划张数、状态和已记录张数
  frames.jsonl       # 每个保存成功的帧一条记录，含原始照片 metadata
  frame_0001.dng     # 独立请求获得的原始照片
  frame_0002.dng
  motion.csv         # 仅在启用且可用时生成
```

`completed` 表示正常完成，`stopped` 表示主动停止，`failed` 表示出错；`running` 留在旧文件夹里通常表示进程未能写完结束记录。DNG、逐帧记录、会话计数分别写入；突发退出可能留下未登记的 DNG，因此提供审计工具检查，而不丢弃这些文件。

在 Mac 或 Windows 上，用 Python 3 检查**解压后的单组目录**：

```bash
python3 tools/audit_capture.py "/path/to/session-folder"
```

它检查帧数、文件大小、TIFF 头、遗漏文件、未完成状态和部分曝光元数据。它不是 RAW 像素解码器，也不能证明照片对焦正确。`warnings` 中的曝光差异值得先检查；若 RAW 元数据结构不同，工具可能要求手动核对 EXIF。

时间字段是本次运行内的相对时间，分别来自相机会话时钟、主机时钟和 Core Motion；各零点邻近但未经精密标定。UTC 请求／回调时间不是曝光起点。相对姿态采用 `xArbitraryZVertical`，没有绝对天球定向，不能直接当作星空姿态真值。

## 5. 当前范围与已知限制

- 此版本负责采集与记录，**没有实现星空配准、堆栈、暗星恢复或苹果 Night mode**。
- 只使用物理后置主摄，固定 1×；竖屏操作。提供手动曝光、ISO、镜头位置及白平衡锁定；不保证能关闭系统 OIS 或所有底层处理。
- 支持何种 RAW、单张最大曝光及输出分辨率，由实际相机配置返回。不会把累计拍摄时间冒充单张长曝光。
- 不含账户、网络传输、相册访问或云端处理。文件仅在你主动分享时导出。
- 遇到超时或系统中断不会自动续拍或覆盖旧组；若“重新准备相机”无效，结束并重新打开 App。先检查已保存文件。
- 没有提供大图实时查看或自动清理功能。可用“文件”App 或 Mac 查看、备份和管理数据。
- 源码在 Windows 编写，真正的 iOS 编译、相机参数行为和持续拍摄稳定性尚待你的 Mac/iPhone 验证。工程中没有伪造测量结果。

实现依据：[Apple RAW 捕获](https://developer.apple.com/documentation/avfoundation/capturing-photos-in-raw-and-apple-proraw-formats)、[ZIP 快照导出](https://developer.apple.com/documentation/foundation/nsfilecoordinator/readingoptions/foruploading)。
