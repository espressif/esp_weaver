# ESP-Weaver Integration

[English](README.md) | 简体中文

ESP-Weaver 是面向 Home Assistant 的集成组件，用于在 Home Assistant 中控制和管理基于乐鑫（Espressif）ESP32、ESP32-S3、ESP32-C 系列芯片的 IoT 智能设备。设备通过 ESP 本地控制协议在局域网内直接接入。

> [!NOTE]
> 「Weaver」取自织巢鸟——一种能将零散草叶编织成精密巢穴的鸟类。ESP-Weaver 的设计理念与此相似：将网络中分散的 ESP 设备整合为一体，在 Home Assistant 中构建紧密互联的智能家居系统。

## 目录

- [功能特性](#功能特性)
- [安装](#安装)
- [设备固件](#设备固件)
- [设备配置](#设备配置)
- [设备 Profile](#设备-profile)
- [已知限制](#已知限制)
- [故障排查](#故障排查)
- [架构设计](#架构设计)
- [参考文档](#参考文档)

## 功能特性

### 本地控制

- **本地通信**：全部数据交互在局域网内完成
- **自动发现**：基于 mDNS/Zeroconf 协议自动发现并识别网络内的 ESP 设备
- **状态轮询**：每 60 秒经 HTTP 读取一次设备状态，写入出错时立即再读一次；固件不会向 Home Assistant 主动推送，因此在 ESP RainMaker Apps 或设备上所做的更改约一分钟内才会显示
- **安全模式**：支持 ESP Local Control Sec0（不加密）、Sec1（PoP + AES-CTR）与 Sec2（SRP6a + AES-GCM）
- **自动重连**：连接中断后自动重建，设备重新在网络上广播自身时立即重连；短暂中断期间实体保持可用，期间发出的操作仍会送达
- **RainMaker Neo**：运行 ESP RainMaker Neo 固件并启用本地控制的设备，发现和添加方式相同；集成按设备广播的 mDNS 服务区分两者

### 通用

- **实体支持**：覆盖 25 个 Home Assistant 平台，从灯与传感器到扫地机与报警面板

> [!NOTE]
> ESP-Weaver 仅支持**本地控制**：设备经局域网连接，固件须带本地控制。

### 支持的实体类型

集成根据设备上报的配置信息自动创建对应的 Home Assistant 实体：

| 平台 | 典型设备与参数 |
|------|----------------|
| **light** | 开关、亮度、色调/饱和度、色温、灯光效果 |
| **switch** | 开关、插座、插头 |
| **sensor** | 温湿度、气压、电量、IMU 手势、交互输入 |
| **binary_sensor** | 门窗状态、运动、震动、触摸 |
| **number** | 可调阈值与上报间隔 |
| **select** | 取值来自固定候选列表的参数 |
| **text** | 自由文本参数，例如时区 |
| **button** | 触发一次动作的参数，例如重启 |
| **lock** | 门锁，以及车库门上的锁 |
| **fan** | 风速、风向 |
| **cover** | 按位置控制的窗帘与车库门 |
| **climate** | 空调与恒温器 |
| **media_player** | 扬声器与电视 |
| **humidifier** | 目标湿度、模式、实测湿度 |
| **water_heater** | 目标水温、运行模式 |
| **valve** | 开、关，或一个开度 |
| **siren** | 鸣响与静音 |
| **vacuum** | 工作状态、吸力档位、电量 |
| **lawn_mower** | 割草、暂停、回坞 |
| **remote** | 电源与当前情景 |
| **alarm_control_panel** | 布防状态与各类报警探测 |
| **event** | 一次性事件，例如按键 |
| **date**、**time**、**datetime** | 由参数结构决定的时间设定点 |

设备生成哪些实体，由添加时为它选定的产品 profile（即界面中的「产品配置文件」）决定。乐鑫内置了 RainMaker 标准物模型与 ESP-Weaver 扩展类型的 profile；其他产品的 profile 放入 `<配置目录>/esp_weaver/`
或发布到 profile 仓库即可选用。

## 安装

> **环境要求**：
> - Home Assistant ≥ 2026.11.0（指核心版本；OS、Supervised、Container、Core 各安装方式均可）
> - Python ≥ 3.14.2

通过 Home Assistant 自带的 Marketplace 安装最为简便（方式一）。低于 2026.11.0 的 Home Assistant 由 ESP-Weaver 0.0.3 支持，之后的版本不再支持。

### 方式一：Marketplace

[![在你的 Home Assistant 实例中打开 Marketplace 中的该存储库](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=espressif&repository=esp_weaver&category=integration)

或手动添加：

1. 进入 **设置** → **Marketplace**。首次打开时勾选 **I understand the risks and agree**，点击 **继续**
2. 点击 **从链接添加**，在 **GitHub 链接** 中填入 `https://github.com/espressif/esp_weaver`，点击 **添加**
3. 首次通过链接添加存储库时，Home Assistant 会要求连接 GitHub 账号：按 **Connect GitHub** 页面的提示打开给出的网址，登录 GitHub 并输入代码
4. 在列表中打开 **ESP-Weaver**，点击 **安装**，在确认窗口中再点击一次 **安装**
5. 点击 **设置** 即可添加第一台设备。首次安装不需要重启；更新版本后 Marketplace 会提示重启

### 方式二：HACS 安装

1. 确保已安装 [HACS](https://hacs.xyz/)
2. 点击左侧边栏 **HACS**，进入 Home Assistant Community Store
3. 点击右上角菜单（⋮）→ **自定义存储库**
4. 在弹出窗口中：
   - **存储库**：输入 `https://github.com/espressif/esp_weaver`
   - **类型**：选择 **集成**
5. 点击 **添加**
6. 返回 HACS 主页，搜索 **ESP-Weaver** 并点击 **下载**
7. 重启 Home Assistant

### 方式三：Samba 共享（Home Assistant OS/Supervised）

适用于树莓派等 Home Assistant OS 或 Supervised 安装环境。此类环境没有常规终端，Samba 是最直接的文件访问方式。

#### 步骤 1：安装 Samba Share 应用

1. 进入 **设置** → **应用** → **应用商店**
2. 搜索 `Samba share` 并安装
3. 在应用配置中设置用户名和密码，两者不可留空
4. 启动应用

#### 步骤 2：连接 Samba 共享

在文件管理器中输入以下地址：

| 操作系统 | 连接地址 |
|:---------|:---------|
| Windows | `\\homeassistant.local` 或 `\\<IP 地址>` |
| macOS | `smb://homeassistant.local/config` 或 `smb://<IP 地址>/config` |
| Linux | `smb://homeassistant.local/config` 或 `smb://<IP 地址>/config` |

连接时需输入 Samba Share 应用中设置的**用户名**和**密码**。

> [!TIP]
> - 若 `homeassistant.local` 无法连接，请改用 Home Assistant 的 IP 地址
> - IP 地址可在 **设置** → **系统** → **网络** 或路由器管理页面中查看
> - **macOS**：在 Finder 中按 `⌘+K` 打开「连接服务器」
> - **Linux**：在文件管理器中按 `Ctrl+L` 显示地址栏，或点击侧边栏的「其他位置」

#### 步骤 3：复制集成文件

以下两步在**自己的电脑**上完成，再经 Samba 共享将文件复制到 Home Assistant：

1. 克隆仓库：`git clone https://github.com/espressif/esp_weaver.git`
2. 将仓库中的 `custom_components/esp_weaver` 目录复制到 Samba 共享 `config` 下的
   `custom_components/`，该目录不存在时新建

最终目录结构：

```
config/
└── custom_components/
    └── esp_weaver/
        ├── __init__.py
        ├── manifest.json
        └── ...
```

#### 步骤 4：重启 Home Assistant

### 方式四：脚本安装（Core/Container，或已安装 SSH 应用）

适用于可通过 SSH 或终端访问配置目录的环境。Home Assistant OS 默认不提供常规终端，请改用方式一、方式二或方式三。

```bash
# 克隆仓库
git clone https://github.com/espressif/esp_weaver.git
cd esp_weaver

# 运行安装脚本，将 /config 替换为实际的 Home Assistant 配置路径
./install.sh /config
```

常用配置路径：
| 安装类型 | 配置路径 |
|----------|----------|
| Home Assistant Core | `~/.homeassistant` |
| Home Assistant Container | 宿主机上映射到容器 `/config` 的目录 |
| Home Assistant Supervised | `/usr/share/hassio/homeassistant` |
| Home Assistant OS（需 SSH 应用） | `/config` |

安装完成后，重启 Home Assistant。

### 卸载集成

1. 进入 **设置** → **设备与服务** → **ESP-Weaver**
2. 对每个设备，打开其菜单（⋮）并选择 **删除**
3. 删除配置目录下的 `custom_components/esp_weaver`（或在 Marketplace、HACS 中卸载）
4. 重启 Home Assistant

您放在 `<配置目录>/esp_weaver/` 中的 profile 不会被删除；若不再需要，请一并删除该目录。

## 设备固件

### 本地控制固件

本地控制模式要求设备运行启用了本地控制的 ESP RainMaker 固件（`CONFIG_ESP_RMAKER_LOCAL_CTRL_AUTO_ENABLE`，RainMaker 中默认关闭；未启用该选项的固件不会广播本地控制）。[esp-rainmaker](https://github.com/espressif/esp-rainmaker) 的示例（包括 `led_light`）已在 `sdkconfig.defaults` 中启用该选项，且使用标准 RainMaker API（即[《开发产品 Profile：从固件到 Home Assistant》](docs/developing_a_product_profile_zh.md)中使用的 `esp_rmaker_*` 调用）编写。

运行 [ESP RainMaker Neo](https://github.com/espressif/esp-rainmaker-neo-firmware) 固件的设备同样支持，前提是固件已启动 Neo 的本地控制服务；此时设备广播 `_esp_rmaker_ctrl._tcp`，添加步骤相同。下面几节介绍的是经典 ESP RainMaker 的示例。

#### 支持的芯片（本地控制）

| ESP32 | ESP32-C2 | ESP32-C3 | ESP32-C5 | ESP32-C6 | ESP32-C61 | ESP32-S3 |
| ----- | -------- | -------- | -------- | -------- | --------- | -------- |
|   ✓   |    ✓     |    ✓     |    ✓     |    ✓     |     ✓     |    ✓     |

#### 获取固件

```bash
# 克隆仓库
git clone https://github.com/espressif/esp-rainmaker.git
cd esp-rainmaker/examples/led_light
```

#### 可用示例

仓库提供以下开箱即用的示例项目：

| 示例 | 描述 |
|------|------|
| `led_light` | 智能灯光，支持电源开关、亮度、色相与饱和度调节 |
| `switch` | 开关设备 |
| `fan` | 带调速的风扇 |
| `temperature_sensor` | 温度传感器 |
| `multi_device` | 一个节点上多个设备 |

其他 RainMaker 示例与固件同理，只要启用了本地控制即可；标准设备类型已由内置 profile 覆盖。

#### 设置型号

内置 profile 对应型号为 `*` 的设备。示例没有设置型号，结果因固件而异：

- **带 `model` mDNS TXT 记录的固件**将工程名（`led_light`）作为型号广播，不会列在内置产品下。在示例的 `app_main()` 中添加一行，位置在 `esp_rmaker_node_init()` 之后、`esp_rmaker_start()` 之前：

  ```c
  esp_rmaker_node_add_model(node, "*");
  ```

- **不带 `model` TXT 记录的固件**不广播型号，无需改动，列为 `其他设备-<n>`。

您自己的产品应设置自己的型号，并提供对应的 profile，见[《开发产品 Profile：从固件到 Home Assistant》](docs/developing_a_product_profile_zh.md)。

#### 编译与烧录

这些示例均为标准的 ESP RainMaker 示例，按 [esp-rainmaker](https://github.com/espressif/esp-rainmaker) 仓库的说明使用 ESP-IDF 编译并烧录即可。每个示例的 `sdkconfig.defaults` 已启用本地控制。

## 设备配置

### 添加设备

1. 进入 **设置** → **设备与服务** → **添加集成**
2. 搜索并选择 **ESP-Weaver**
3. 上传您自己的 profile，或跳过这一步，然后选择设备的厂商和产品；示例固件选择**乐鑫**，再选以设备类型命名的产品（`led_light` 对应 `灯泡-*`）。将 profile 发布到仓库的方法见 [docs/device_profiles_in_detail_zh.md](docs/device_profiles_in_detail_zh.md#发布到仓库)

### 本地控制配置

1. 集成通过 mDNS 自动发现局域网内的 ESP 设备
2. 从列表中选择目标设备。广播的型号与上一步所选产品一致的设备，每行形如
   `<产品>-<型号>-<n>`；没有广播型号的固件（不带 `model` TXT 记录的
   ESP RainMaker 或 ESP RainMaker Neo 固件）排在其后，显示为 `其他设备-<n>`。列表不显示设备所用的 SDK；集成根据设备广播的 mDNS 服务自行判断，并用所选产品中对应该 SDK 的 profile
   与设备核对。设备由哪些设备类型组成，连接后逐个实体核对
3. 若设备要求 PoP（带 PoP 的 Sec1，或 Sec2），输入设备的 PoP。PoP 可在 ESP RainMaker Apps 的节点详情页查看。不需要 PoP 的设备会跳过这一步

### 选择产品

连接设备之前，流程将先要求选择该设备的**产品**，分两步进行：先选择厂商，再选择该厂商的产品。找到的每一份文件都列出，不预选任何一项；同一产品内容完全相同的几份副本合并为一行，内容不同的版本各列一行，并标明来源（「内置」「自定义文件」「已保存」）。列表如何汇总和标注，见指南的[添加设备时选择](docs/device_profiles_in_detail_zh.md#添加设备时选择)。

设备连接后即绑定到所选产品。所选产品将为该设备创建多少个实体、哪些实体不会被创建、该产品未声明的设备类型，在打开调试日志后写入日志（见[故障排查](#故障排查)中的「详细日志」）。若设备在握手之后、这一步之前停止响应，流程结束并说明原因，不添加设备；设备在线后重新添加即可。

## 设备 Profile

设备上报自身具备哪些参数，profile 则定义这些参数在 Home Assistant 中对应什么。该映射层以数据而非代码形式实现，因此支持一款新设备只需编写 YAML，无需修改集成代码。

### 一台设备一个产品

一份 profile 就是一个**产品**：一个 YAML 文件，在 `vendor` 与 `product` 之下声明该产品上报的全部设备类型。每台设备只绑定一个产品：连接前先选厂商、再选产品，连接后与设备核对，随后按该文件和内置的十个 RainMaker 公共服务解析。文件之间不合并、不覆盖、不回退：以用户所选的产品为准。

列表由三个来源汇总而成：您的文件夹（`<配置目录>/esp_weaver/`）、内置文件（来自 `esp-weaver-profiles` PyPI 包）以及此前绑定时留存的缓存。一台设备属于哪个产品由它的 `model` 判定；设备上报的设备类型随后逐个实体解析，产品声明了而设备没有上报的类型不会创建任何实体。列表如何汇总、标注和判定，见指南的[添加设备时选择](docs/device_profiles_in_detail_zh.md#添加设备时选择)。

### 内置产品

乐鑫内置了 35 份用于 ESP RainMaker 设备的文件，每种有实际用途的已知设备类型一份、文件名即类型名（19 种 RainMaker 标准设备类型和 16 种扩展类型）。同样的 35 种类型另有一套，用于 ESP RainMaker Neo 设备（两种 SDK 对部分参数的上报不同），文件名和产品 ID 与前一套相同，仅以目录区分。产品列表中每种类型只有一行：集成根据设备广播的 mDNS
服务判断设备所用的 SDK，并使用所选设备对应 SDK 的文件。这些文件以 `esp-weaver-profiles` 包的形式随集成安装，内容可在 profile 仓库的 [`vendors/espressif/`](https://github.com/espressif/esp-weaver-profiles/tree/main/vendors/espressif) 下查看（`classic/` 与 `neo/` 两个目录）。`esp.device.other` 与 `esp.device.thread-br` 没有实体映射，因此不提供；使用前者的真实产品需要自己的 profile。每份内置文件只声明一种类型，因此有多种类型的节点（例如 esp-rainmaker 的 `multi_device` 示例）需要一份同时声明这几种类型的 profile，内置文件中不提供此类组合文件，须将对应类型的定义块合并至一份自定义 profile（见下文）。按设备类型复制定义块的方法见[开发指南](docs/developing_a_product_profile_zh.md#编写步骤)。

此外还内置一份 `service_layer.yaml`，不在产品文件之中，由集成所依赖的 `aioespweaver` 库提供。它是服务层：RainMaker 标准服务（时区、重启、恢复出厂等）的映射，两种 SDK 的所有产品共用。它不是产品，不出现在产品列表中；产品 profile 不必声明这些服务。

例外是 `date`、`time`、`datetime`：三者并非设备类型，而是由参数结构决定的实体——某个字符串参数承载的内容是日期时，该参数即对应 date 实体——需由固件开发者在 profile 中指定参数。

### 编写产品 profile

编写分为三步：从对应类型的内置文件中，将节点上报的每种设备类型的
`- type:` 块复制到一份文件；对照固件修改这些块；将文件放入
`<配置目录>/esp_weaver/`，下次添加设备或打开设备的**配置**对话框时即可选用。详细步骤见[开发产品 Profile：从固件到 Home Assistant](docs/developing_a_product_profile_zh.md#编写步骤)。

编写前须注意以下三条规则：

- `type`、`name` 与 `param` 均为精确匹配，区分大小写；不一致时不报错，对应实体静默缺失。
- **一份产品 profile 须声明该节点的全部设备类型**，不会从其他文件补全。
- `key` 一经使用不应修改，否则实体被替换、历史数据丢失。

文件顶部还需添加 `vendor`、`product`、`model`，以及显示名 `vendor_label`、`product_label` 和它们的多语言译名 `vendor_labels`、`product_labels`。该目录位于集成目录之外，升级 ESP-Weaver 不会覆盖。放入文件有三种方式：经
Samba、SSH 或文件编辑器应用复制；在**添加集成** → **ESP-Weaver** 第一步上传；或向
`esp_weaver.reload` 传入 `url`，由集成下载。

### 更新

添加设备时，集成会保存一份所选产品的文件内容，设备此后一直按这份内容工作。因此，编辑文件或升级 `esp-weaver-profiles` 包，都不会自动改变已添加的设备。当某个产品的当前内容与绑定它的设备不一致时，「修复」中出现一条更新提示，确认后对该产品的全部设备一起应用；单台设备改用其他产品时，在其**配置**对话框中操作。`esp_weaver.reload` 重新读取目录、刷新上述提示并重载全部设备；该动作仅管理员可用。修改后如何生效及常见易错点，见指南的[修改后如何生效](docs/device_profiles_in_detail_zh.md#修改后如何生效)。

加载失败的 profile 在「修复」中报告，而不会导致设置失败；绑定到它的设备保留绑定时的内容。

### 更详细的指南

以下两份指南分别面向编写与查阅：[开发产品 Profile：从固件到 Home Assistant](docs/developing_a_product_profile_zh.md) 面向固件开发者，涵盖从固件声明、第一份可用的 profile 到首次联调的完整过程；[设备 Profile 详细说明](docs/device_profiles_in_detail_zh.md) 说明列表的汇总与选择、修改后如何生效、各字段修改对已有实体的影响、多台设备与多份文件、发布到仓库、按现象定位问题，以及完整的字段参考。

另有两份文档以同一个示例贯穿始终：[ESP-Weaver 用户指南：将 RainMaker 设备接入 Home Assistant](docs/esp_weaver_user_guide_zh.md)逐步把一块运行 `led_light` 示例的开发板接入 Home Assistant；[ESP-Weaver：产品 Profile 与固件映射](docs/esp_weaver_product_profile_and_firmware_mapping_zh.md)说明该示例的
profile 各部分分别对应固件中的哪些代码。

## 已知限制

- **只通过 mDNS 发现设备。** 设备从集成在局域网上发现的列表（`_esp_local_ctrl._tcp.local.`，ESP RainMaker Neo 为 `_esp_rmaker_ctrl._tcp.local.`）中添加，不提供填写 IP 地址或主机名的输入项。Home Assistant 与设备须在同一网段，或在网段之间转发 mDNS。
- **一台设备一个产品。** 每台设备只绑定一份 profile。上报多种设备类型的节点需要一份同时声明这几种类型的 profile；内置产品每份只声明一种类型。
- **匹配是精确的。** profile 中的设备类型名和参数名必须与固件上报的写法一致，不做猜测，也不回退到其他文件。
- **只有固件上报的参数才存在。** 设备没有上报参数的实体不会创建；打开调试日志后，添加设备时日志会列出它们。
- **状态通过轮询获取，而非推送。** 两种本地控制协议都不会将状态变化通知 Home Assistant。从 Home Assistant 发出的操作立即下发；在 ESP RainMaker Apps 或设备上所做的更改要到下一次轮询才能看到，最长约一分钟。编写依赖设备状态的自动化时需要考虑这一延迟。
- **一台设备一个本地控制会话。** 设备同一时刻只保留一个会话。ESP RainMaker Apps 在局域网内控制设备时会占用这个会话，Home Assistant 在下一次操作或轮询时重新建立。期间实体保持可用，操作仍会送达，只是比平时晚 1～2 秒。
- **仅支持本地控制。** 设备只经局域网控制，固件须启用本地控制；不提供云端控制。
- **不提供固件更新与 RainMaker 场景。** 设备页会显示当前运行的固件版本，但安装固件以及存储在设备上的场景仍由 ESP RainMaker Apps 负责；场景请使用 Home Assistant 自带的场景。

## 故障排查

**未找到设备。** 设备没有在 Home Assistant 能接收到的范围内广播
`_esp_local_ctrl._tcp`（ESP RainMaker Neo 为 `_esp_rmaker_ctrl._tcp`）。请确认固件已启用本地控制，设备已连接 Wi-Fi，并与 Home
Assistant 在同一网段（或网段间转发了 mDNS）。设备启动后等待数秒，再打开**添加集成**。

**发现的设备均已添加。** 网络上每台设备都已有条目。如需为某台设备更换产品，请打开其**配置**对话框，而不是重新添加。

**发现 N 台尚未添加的设备，但没有与所选产品匹配的设备。** 设备广播的型号与所选产品声明的型号不一致。带
`model` TXT 记录的固件没有设置型号时，广播的是工程名，见[设置型号](#设置型号)。

**PoP 无效 / 请输入设备 PoP。** 设备运行 Sec1 或 Sec2，所填 PoP 与该设备的 PoP 不符。PoP 显示在 ESP RainMaker Apps 的节点详情页，不是 Wi-Fi 密码。

**设备在连接设置期间没有响应** 或 **未提供完成添加所需的信息。** 已发现设备，但设备没有及时响应。此时不会添加任何设备；请等待数秒后重新添加。

**设备显示「正在重试设置」。** Home Assistant 启动或重新加载该设备时，设备没有响应。Home Assistant 会以递增间隔自动重试（最长间隔十分钟），设备响应后实体即恢复。设备重新上电后不必等到下一次重试：它通过 mDNS 广播自身时就会立即完成设置。期间 IP 地址变化时，新地址从 mDNS 获取。

**设备工作过一段时间后变为不可用。** 集成每 60 秒轮询一次，所以设备断电或断开
Wi-Fi 后，要到下一次轮询或操作时才被发现，最长约一分钟。此后实体再保持可用 5 秒（只需重建会话的情况在这段时间内就能恢复），仍无法连接时才显示为不可用。集成随后持续重连：先立即重连一次，再间隔 1、2、4、8、16、30 秒重试，此后每次轮询再重复一轮。设备重新接入网络时会通过 mDNS 广播自身，集成收到后立即重连，通常数秒内恢复；IP 地址变化时，新地址从 mDNS 获取。长期不可用的设备通常已离线，或重启后本地控制没有运行。

**操作 1～2 秒后才生效，或状态短暂跳变一次。** 会话此前被占用（通常是同一局域网内的
ESP RainMaker Apps），集成先重建会话再发送操作。见[已知限制](#已知限制)。

**设置失败，或设备没有任何实体。** 「设置失败」表示设备绑定的产品内容已不在存储中，或设备没有绑定；集成页面会显示原因，解决办法是删除设备后重新添加。设备没有实体，是因为它上报的设备类型在所绑定的产品中没有声明；日志中含 `no profile declares` 的一行会指出是哪个类型。两种情况在 profile 指南的[故障排查](docs/device_profiles_in_detail_zh.md#故障排查)一节有详细说明。

**写入被拒绝或失败。** 错误信息会区分是设备拒绝了该值（参数在固件中只读，或数值超出范围）还是设备不可达。两种情况下都会立即读回设备的实际状态。设备不可达时，集成按上文所述重连；连接中断 5 秒后仍无法连接，实体才显示为不可用。

**详细日志。** 如需打开调试日志，可在 ESP-Weaver 集成页面（**设置** → **设备与服务** → **ESP-Weaver**）点击 **启用调试日志**，或进入 **设置** → **工具** → **动作**，调用 `logger.set_level` 并同时填入
`custom_components.esp_weaver: debug` 与 `aioespweaver: debug`，立即生效；写入 `configuration.yaml` 的
`logger:` 段则永久生效。设备页面的诊断下载（**⋮** → **下载诊断信息**）包含节点上报的结构和所绑定的 profile，报告问题时请附上该文件。

## 架构设计

本集成采用分层架构，遵循单一职责原则。Coordinator 以下的各层由不依赖 Home Assistant 的 [`aioespweaver`](https://pypi.org/project/aioespweaver/) 库实现，由集成声明依赖并由 Home Assistant 自动安装：

```
┌─────────────────────────────────────────────────────────────┐
│                    Home Assistant Core                       │
├─────────────────────────────────────────────────────────────┤
│  平台: light.py, sensor.py, binary_sensor.py, ...           │
├─────────────────────────────────────────────────────────────┤
│  coordinator.py (ESPDataUpdateCoordinator)                  │
│  └── 数据更新、可用性检查、重连逻辑                          │
├─────────────────────────────────────────────────────────────┤
│  aioespweaver.client.device_api (ESPWeaverApi)              │
│  └── 主 API 协调器，委托到各管理器                           │
├─────────────────────────────────────────────────────────────┤
│  aioespweaver.client.client (ESPLocalCtrlClient)            │
│  └── ESP Local Control 协议                                 │
│  aioespweaver.client.neo_client (RMakerNeoClient)           │
│  └── ESP RainMaker Neo 本地控制协议                         │
├─────────────────────────────────────────────────────────────┤
│  aioespweaver.managers (管理器类)                           │
│  ├── DeviceRegistry      - 设备状态注册表                    │
│  ├── AvailabilityManager - 可用性检测                        │
│  ├── ConnectionManager   - 连接生命周期                      │
│  ├── PropertyManager     - 属性读写和消息处理                │
│  └── DeviceDiscoveryManager - 实体发现                       │
└─────────────────────────────────────────────────────────────┘
```

### 核心组件

| 组件 | 文件 | 职责 |
|------|------|------|
| **Coordinator** | `coordinator.py` | 数据轮询、可用性检查、连接监控 |
| **Entity Base** | `entity.py` | 实体基类；可用性跟随 Coordinator |
| **ESPWeaverApi** | `aioespweaver.client.device_api` | 顶层 API 协调器 |
| **DeviceRegistry** | `aioespweaver.managers.device_registry` | 集中管理设备状态 |
| **ConnectionManager** | `aioespweaver.managers.connection_manager` | 连接建立、重连逻辑 |
| **PropertyManager** | `aioespweaver.managers.property_manager` | 属性操作、事件分发 |
| **DeviceDiscoveryManager** | `aioespweaver.managers.entity_discovery` | 配置解析、实体发现 |
| **ESPLocalCtrlClient** | `aioespweaver.client.client` | 协议层本地设备通信 |
| **RMakerNeoClient** | `aioespweaver.client.neo_client` | ESP RainMaker Neo 设备的协议层通信：使用其专用端点，逐个请求读写 |


## 参考文档

| 资源 | 链接 |
|------|------|
| ESP-Weaver 固件示例 | [esp-rainmaker 的 `led_light`](https://github.com/espressif/esp-rainmaker/tree/master/examples/led_light) |
| ESP RainMaker | [github.com/espressif/esp-rainmaker](https://github.com/espressif/esp-rainmaker) |
| ESP RainMaker Neo | [github.com/espressif/esp-rainmaker-neo-firmware](https://github.com/espressif/esp-rainmaker-neo-firmware) |
| ESP-Weaver Profiles | [github.com/espressif/esp-weaver-profiles](https://github.com/espressif/esp-weaver-profiles) |
| ESP Local Control | [ESP-IDF 编程指南](https://docs.espressif.com/projects/esp-idf/zh_CN/latest/esp32/api-reference/protocols/esp_local_ctrl.html) |
| Home Assistant 开发 | [developers.home-assistant.io](https://developers.home-assistant.io/) |
