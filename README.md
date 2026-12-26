# OnePlus 11 (`salami`) macOS 27.3 — 脱敏公开 CI 构建仓库

本目录用于推送到一个**新建的 GitHub 公开仓库（Public）**，利用免费的标准 `macos-26` runner（**\$0**）完成必须依赖 macOS（Xcode 26.x + `aea` + `hdiutil`）的构建步骤。

> [!CAUTION]
> **严禁提交任何私有数据或二进制文件到公开仓库！**
> 每次推送前请先运行 `python3 scripts/check-sanitized.py`。
> 本目录**不包含**：手机分区备份、`a740_zap.mbn` 等闭源 GPU 固件、Apple IPSW、序列号、IMEI、ECID、Wi-Fi/登录密码或任何本地路径。

## 包含内容

- `.github/workflows/build-macos.yml`：两种模式：
  - **`full`**（默认）：构建 `data.dbr`（逻辑容量默认 `150 GiB`，适配 `172.81 GiB` 的 `unixnu` 分区）、`kernel.macho`、`payload.img`、`SILICIUM_UEFI.fd` 和 `boot.img`（不上传 16 GiB 的 `OS`/`SystemOS` 完整镜像）。
  - **`seed-only`**：快速生成可复用的 ~20 MB 空白/占位账户 APFS 数据卷种子 `data.dbr`，下载回本地后可长期复用。
- `overlay/`：脱敏后的 `salami` macOS 27.3 覆盖配置：
  - `board.toml`（`unixnu` 独立分区、`usb=1 usb-ss=0 ethernet=1 wifi=0 window-auto=1`、`data_gib = 150`）
  - `configs/salami_macos_defconfig`
  - `dts/salami.dts`
  - `drivers/QcomDwc3/QcomDwc3.cpp`（单流 SMMU 匹配）
  - `drivers/ShengUfs/RootLayout.h` 与 `package/SourceStorage.cpp`（仅查找 `unixnu`，绝不回退 Android `userdata`）
- `inputs.json`：锁定所有上游仓库的精确提交哈希。
- `scripts/apply-overlay.py`：在 runner 上校验哈希、套用 overlay、清理公开 `salami.dtb` 的旧 `initrd` 属性并打上 `mu-silicium-salami.patch`。
- `scripts/check-sanitized.py`：自动化隐私与二进制检查脚本。

## 使用步骤（约 3 分钟配置）

1. 在本地先跑一次隐私扫描：
   ```powershell
   py -3 scripts/check-sanitized.py
   ```
2. 在 GitHub 上创建一个**全新的空公开仓库（Public）**（不要勾选 README / License / .gitignore）。
3. 在本目录初始化并推送：
   ```powershell
   git init -b main
   git add .
   git commit -m "Initial sanitized OnePlus 11 macOS 27.3 CI workflow"
   git remote add origin https://github.com/<你的用户名>/<你的仓库名>.git
   git push -u origin main
   ```
4. （强烈建议）在仓库 **Settings → Secrets and variables → Actions** 中添加（即使公开仓库，Secrets 也是加密隐藏的）：
   - `UNIXNU_LAB_PASSWORD`：首次登录 macOS 的密码（若不设置则使用公开默认 `password`，**首次登录后务必立即修改**）。
   - `UNIXNU_UNIQUE_CHIP_ID`：可选，8 位十六进制平台种子（不设置则使用默认 `00000001`）。
5. 打开仓库 **Actions → OnePlus 11 macOS 27.3 (Sanitized Public CI) → Run workflow**，选择 `full` 或 `seed-only`。
6. 完成后下载 Artifact 到本地镜像目录（例如 `08-Images/`），核对 `SHA256SUMS.txt`。

## 重要说明

- 本仓库在公开 CI 中**不会**使用你本地从 PHB110 提取的 GPU 固件（`a740_zap.mbn` 等），而是沿用上游 `UniXNU` 的公开 `adreno-inputs.json` 引脚完成编译。实机启动前仍需在本地核对国行 PHB110 的 GPU 固件差异。
- `boot.img` / `payload.img` / `data.dbr` 产出后，仍需在本地组装或核对 `sda15`（`unixnu`）的 `SHNGROOT` 根镜像，**切勿直接写入 Android `userdata`（`sda14`）**。
- 首次运行为适配性实验，若某一步 CI 日志报错（如 `salami` 依赖的私有类符号表或 `bootimg` 参数），把失败日志发回即可针对性修补。
