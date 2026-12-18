# ESP-Weaver 用户指南：将 RainMaker 设备接入 Home Assistant

[English](esp_weaver_user_guide.md)

[ESP-Weaver](https://github.com/espressif/esp_weaver) 是乐鑫开发的 Home Assistant 集成，用于把 ESP RainMaker 和 ESP RainMaker Neo 设备接入 Home Assistant。只要设备固件开启了本地控制，ESP-Weaver 就可以在局域网内发现并连接设备，把设备的参数映射为 `light`、`switch`、`sensor` 等标准实体。已经开启本地控制的固件不需要修改，Home Assistant 中也不需要登录 RainMaker 账号。

本文面向有一定开发经验、希望亲自试用 ESP-Weaver 的读者：使用过开发板，能读懂串口日志，已有 Home Assistant 或愿意自行搭建。全文以一块开发板和乐鑫的 `led_light` 示例固件（ESP RainMaker）演示整个流程，固件在网页上烧录，不需要搭建 ESP-IDF 环境。完成后，您会在 Home Assistant 中得到一个可以开关、调光、调色的灯，以及重启、时区等配套实体。ESP RainMaker Neo 设备的添加步骤相同，差别见[下一步](#下一步)。

其他内容请阅读对应的文档：

- 全部安装方式、支持的实体类型和已知限制：[README](../README_zh.md)；
- 使自己的产品支持 ESP-Weaver：[ESP-Weaver：产品 Profile 与固件映射](esp_weaver_product_profile_and_firmware_mapping_zh.md)和[开发产品 Profile：从固件到 Home Assistant](developing_a_product_profile_zh.md)；
- 集成如何处理 profile 的全部细节：[设备 Profile 详细说明](device_profiles_in_detail_zh.md)。

## 整体流程

![从烧录到实体的整体流程：评估中心网页烧录 led_light、ESP RainMaker Apps 配网、Home Assistant 安装 ESP-Weaver 并添加设备、得到实体](figures/esp-weaver-user-guide-overview-zh.png)

图中的 8 个编号是具体操作，本文把它们归为六步，前三步在设备侧，后三步在 Home Assistant 中：

| 步骤 | 操作位置 | 完成后的结果 |
|---|---|---|
| [第一步：烧录 led_light 固件](#第一步烧录-led_light-固件) | 电脑浏览器（评估中心网页） | 开发板运行 `led_light` 固件，控制台显示配网二维码 |
| [第二步：为开发板配网](#第二步为开发板配网) | ESP RainMaker Apps | 开发板已连接 Wi-Fi，App 中出现设备 `Light` |
| [第三步：记下本地控制 PoP](#第三步记下本地控制-pop) | 电脑浏览器（网页控制台） | 得到一个 8 个字符的 PoP |
| [第四步：安装 ESP-Weaver](#第四步安装-esp-weaver) | Home Assistant | 集成列表中可以搜索到 ESP-Weaver |
| [第五步：添加设备](#第五步添加设备) | Home Assistant | 设备 `Light` 出现在 ESP-Weaver 集成页中 |
| [第六步：验证实体](#第六步验证实体) | Home Assistant | 能在 Home Assistant 中控制开发板上的灯 |

流程背后的机制只有三点，了解这些机制有助于排查问题：

1. 开发板连接 Wi-Fi 后启动本地控制服务：通过 mDNS 广播 `_esp_local_ctrl._tcp`，并在 8080 端口提供 HTTP 接口。
2. ESP-Weaver 通过 mDNS 发现设备，用本地控制 PoP 与设备完成安全握手，然后读取设备上报的节点配置和参数。
3. ESP-Weaver 按您在向导中选择的产品配置（profile，一份描述「设备参数对应哪些实体」的 YAML 文件）创建实体。

## 准备工作

| 项目 | 要求 |
|---|---|
| 开发板 | ESP32、ESP32-C3、ESP32-C6 或 ESP32-S3 开发板一块，USB 数据线一根。评估中心为这几种开发板提供预编译固件；建议选用带板载 RGB LED 的开发板，便于直接观察灯的变化。ESP-Weaver 支持的全部芯片见 [README](../README_zh.md#设备固件) |
| 电脑 | 安装 Chrome 或 Edge 浏览器。网页烧录依赖 Web Serial，其他浏览器无法使用 |
| App | ESP RainMaker Apps，用于为开发板配网。评估中心页面右侧的「ESP RainMaker Home App」面板提供网页版和手机版：网页版直接在页面中运行，不需要安装；手机版在「手机 App」页签中下载（分全球版和中国版）。两者都需要注册并登录 ESP RainMaker 账号 |
| Home Assistant | 2025.12.5 或更新版本，OS、Container 等各种安装方式均可 |
| 网络 | 一个 2.4 GHz 的 Wi-Fi（评估中心的配网说明要求使用 2.4 GHz）。Home Assistant 与开发板必须位于同一个局域网网段，原因见下文 |

### 还没有 Home Assistant 时

**推荐使用树莓派。** 准备一块树莓派 4 或 5（内存 2 GB 及以上）、配套电源、一张 32 GB 及以上的 microSD 卡和一根网线，在电脑上用 [Raspberry Pi Imager](https://www.raspberrypi.com/software/) 把 Home Assistant OS 写入 microSD 卡，然后用网线把树莓派接到开发板所用 Wi-Fi 的那台路由器上。详细步骤见[官方的树莓派安装指南](https://www.home-assistant.io/installation/raspberrypi)。这样 Home Assistant 直接接在局域网中，不需要额外的网络设置。

如果希望自行搭建，也可以在电脑（例如 Linux 主机）上运行 Home Assistant，安装方法见 [Home Assistant 官方安装指南](https://www.home-assistant.io/installation/)。这种方式容易在网络配置上遇到问题，常用的两种做法各有一项网络设置必须正确：

- **在虚拟机中运行 Home Assistant OS**（VirtualBox、KVM 等）：虚拟机的网卡必须设置为**桥接模式**。
- **在 Docker 中运行 Home Assistant Container**（Linux 主机）：容器必须使用 `--network=host` 启动，官方给出的 `docker run` 命令已包含该参数。

原因是 ESP-Weaver 只通过 mDNS 发现设备，没有手动填写 IP 地址的入口，而 mDNS 广播无法穿过虚拟机的 NAT 网络或 Docker 的默认桥接网络。同样地，路由器开启了 AP 隔离、开发板连接的是访客网络，或者 Home Assistant 与开发板分属不同的 VLAN 时，Home Assistant 也无法收到设备的广播。

## 第一步：烧录 led_light 固件

1. 用电脑的 Chrome 或 Edge 浏览器打开 [ESP RainMaker 评估中心的「灯」示例页](https://evaluation.rainmaker.espressif.com/zh/specs?id=RainMaker_led_light)，找到「烧录并体验」区域。部署方式保持默认的公共部署。
2. **连接**：用 USB 线连接开发板和电脑，点击 **连接**，在浏览器弹出的列表中选择开发板对应的串口。连接成功后，控制台上方会显示识别到的芯片型号（例如 `ESP32C6`）。
3. **烧录**：点击 **烧录设备**，再选择 **擦除并烧录**，等待约一分钟。固件由网页提供，不需要自己编译。
4. **复位**：点击 **复位**，或按下开发板上的复位键。开发板重启后，控制台中会显示一个配网二维码和一行以 `QRCODE:` 开头的日志，这行日志中 `pop` 的值是配网 PoP，下一步会用到。

页面下方的控制台就是开发板的串口监视器。**请保持这个页面打开**，第三步要从控制台日志中读取本地控制 PoP。

## 第二步：为开发板配网

这一步对应评估中心页面上的「配对」，用 ESP RainMaker Apps 完成。下面以手机版为例；使用页面右侧的网页版时，按页面上的引导操作即可。

1. 在评估中心页面右侧的「ESP RainMaker Home App」面板中切换到 **手机 App** 页签，按页面给出的方式在手机上安装 App。
2. 打开 App，注册并登录账号。
3. 开启手机蓝牙，在 App 中点击 **+**，用以下任一方式连接开发板：
   - 选择 **Scan QR Code**，扫描控制台中显示的二维码；
   - 选择 **Bluetooth**，在列表中选择控制台日志中显示的、名称以 `PROV_` 开头的设备，然后输入第一步中 `QRCODE:` 日志行中的配网 PoP。
4. 按提示选择 2.4 GHz 的 Wi-Fi 并输入密码，等待配网完成。

配网成功后，App 的设备列表中会出现一个名为 `Light` 的设备。在 App 中点击它的开关，开发板上的 LED 会随之亮灭。

## 第三步：记下本地控制 PoP

开发板连接 Wi-Fi 后，控制台中会出现一行以 `esp_rmaker_param: Reporting params (init)` 开头的日志：

```text
I (12751) esp_rmaker_param: Reporting params (init): {"Light":{"Name":"Light","Power":true,"Brightness":25,"Hue":180,"Saturation":100},"Time":{"TZ":"Asia/Shanghai","TZ-POSIX":"CST-8"},"Schedule":{"Schedules":[]},"Scenes":{"Scenes":[]},"System":{"Reboot":false,"Factory-Reset":false,"Wi-Fi-Reset":false},"Local Control":{"POP":"a1b2c3d4","Type":2}}
```

这一行是设备上报的全部参数。末尾 `"Local Control"` 中 `POP` 的值（示例中为 `a1b2c3d4`）就是本地控制 PoP，请记录该值。`Type` 是本地控制使用的安全类型，不需要记录。

关于本地控制 PoP，需要了解三点：

- 它由固件在首次启用本地控制时随机生成并保存在设备中，重启后不变，恢复出厂设置后会重新生成。
- 每次开发板启动并连接 Wi-Fi 后，这行日志都会再输出一次。日志被清空或滚动过去时，复位开发板即可重新看到。
- ESP RainMaker Apps 的节点详情页显示的是同一个值。无法查看串口日志时（例如成品设备），可在该页面查看。

> [!IMPORTANT]
> 一台 RainMaker 设备有两个 PoP：配网 PoP（配网二维码和 `QRCODE:` 日志行中的 `pop`，只在配网时使用）和本地控制 PoP（`"Local Control"` 中的 `POP`）。ESP-Weaver 需要的是后者，填入配网 PoP 会提示 PoP 无效。

### 可选：确认设备已在局域网内广播

如果想在进入 Home Assistant 之前先确认设备侧已经就绪，可以在与开发板位于同一局域网的电脑上查询 mDNS 服务：

```bash
# Linux（需要安装 avahi-utils）
avahi-browse -rt _esp_local_ctrl._tcp

# macOS
dns-sd -B _esp_local_ctrl._tcp
```

正常情况下能看到一条 `_esp_local_ctrl._tcp` 服务记录，实例名是设备的节点 ID；`avahi-browse` 还会显示端口 `8080` 和 TXT 记录中的 `node_id`。TXT 记录中是否还有 `model` 一项，决定了设备在[第五步的设备列表](#4-选择设备)中如何显示。如果此处查询不到服务记录，Home Assistant 同样无法发现设备，请先按[设备列表中没有设备](#设备列表中没有设备)排查。

## 第四步：安装 ESP-Weaver

ESP-Weaver 是自定义集成，目前不在 Marketplace 的默认目录中，需要通过仓库地址添加：

```text
https://github.com/espressif/esp_weaver
```

推荐通过 Home Assistant 内置的 Marketplace 安装。Marketplace 从 Home Assistant 2026.11 开始提供，版本号可在 **设置** → **关于 Home Assistant** 中查看。安装时，Home Assistant 主机需要能够访问 GitHub。

### 通过 Marketplace 安装

Marketplace 的部分页面在中文界面下仍显示英文，下面的页面和按钮名称按中文界面的实际显示书写。

1. 进入 **设置** → **Marketplace**。首次打开时会出现「在从 Marketplace 安装之前」的风险提示，勾选 **I understand the risks and agree**，点击 **继续**。
2. 点击右上角的 **从链接添加**。

   ![Marketplace 页面：右上角的「从链接添加」按钮](figures/ui_png/ui-marketplace-add-from-link-zh.png)

3. 在「GitHub 链接」中填入上面的仓库地址，点击 **添加**。

   ![「从 GitHub 链接添加」对话框：在「GitHub 链接」中填入 ESP-Weaver 的仓库地址](figures/ui_png/ui-marketplace-add-from-link-dialog-zh.png)

4. 首次添加自定义仓库时，页面会要求连接 GitHub 账号：
   1. 先出现 **Connect GitHub** 说明页（英文），点击 **Continue**。
   2. 下一页给出网址 `https://github.com/login/device` 和一串代码。在浏览器中打开该网址，登录 GitHub，按提示输入代码并完成授权。
   3. GitHub 显示授权成功后，回到 Home Assistant。页面提示 **Reconfiguration was successful** 时，点击 **关闭**。
5. 列表中出现 **ESP-Weaver** 后，打开它。详情页显示「未安装」，并给出可安装的版本，点击 **安装**。
6. 确认窗口提示「您需自行承担安装风险」，再点击一次 **安装**。
7. 安装完成后，点击详情页右下角的 **设置**，即可打开[第五步](#第五步添加设备)的添加向导。也可以稍后在 **设置** → **设备与服务** → **添加集成** 中搜索 ESP-Weaver 再打开向导。

### 其他安装方式

Home Assistant 低于 2026.11 时没有 Marketplace，可以先升级 Home Assistant，或者采用下面的方式：

- **手动安装**：把仓库中的 `custom_components/esp_weaver` 目录复制到 Home Assistant 配置目录下的 `custom_components/` 中，然后重启 Home Assistant。详细说明和安装脚本见 [README 的「安装」一节](../README_zh.md#安装)。
- **HACS**：已经在使用 [HACS](https://hacs.xyz/docs/use/) 时，也可以在 HACS 中以自定义存储库的方式添加上面的仓库地址，下载 ESP-Weaver 后重启 Home Assistant。

要确认安装是否成功，请进入 **设置** → **设备与服务** → **添加集成**，搜索 `ESP-Weaver`；能搜索到，说明集成已加载。

## 第五步：添加设备

进入 **设置** → **设备与服务** → **添加集成**，搜索并选择 **ESP-Weaver**，打开添加向导。向导共 5 页，`led_light` 示例在各页的操作如下：

| 页面 | 页面上的标题 | `led_light` 示例的操作 |
|---|---|---|
| 1. 上传产品配置文件 | 添加 ESP-Weaver 设备 | 不上传，直接点击 **下一步** |
| 2. 选择厂商 | 选择厂商 | 选择 **乐鑫** |
| 3. 选择产品 | 选择 乐鑫 产品 | 选择 **灯泡-\*** |
| 4. 选择设备 | 选择设备 | 选择 **Other device-1** |
| 5. 输入 PoP | 输入设备所有权凭证（PoP） | 输入第三步记下的本地控制 PoP |

从第 2 页开始，每一页底部都有一个 **操作** 下拉框，默认是 **下一步**，保持默认并点击 **提交** 即进入下一页；需要返回修改时，把它改成 **上一步** 再点击 **提交**。

### 1. 上传产品配置文件

这一页用于上传自己编写的产品配置文件（`.yaml` 或 `.yml`）。`led_light` 示例使用 ESP-Weaver 内置的产品配置，不需要上传，直接点击 **下一步**。

![添加向导第 1 页：上传产品配置文件](figures/ui_png/ui-wizard-upload-profile-zh.png)

### 2. 选择厂商

产品配置按厂商分组，这一页只是为了筛选下一页的产品列表，不涉及登录或绑定账号。选择 **乐鑫**。

![添加向导第 2 页：选择厂商](figures/ui_png/ui-wizard-select-vendor-zh.png)

### 3. 选择产品

选择 **灯泡-\***。

![添加向导第 3 页：选择产品](figures/ui_png/ui-wizard-select-product-zh.png)

这一页有两处容易选错或误解：

- **选「灯泡」，不要选「灯」。** 两者是不同的 RainMaker 设备类型。`led_light` 固件声明的设备类型是 `esp.device.lightbulb`，对应「灯泡」。产品配置按设备类型精确匹配，选择「灯」时设备仍然可以添加，但不会有灯光实体，只有重启、时区等配套实体。
- **产品名后面的 `-*` 是该产品对应的设备型号。** 这里的 `*` 是一个普通的型号字符串，不是通配符：乐鑫内置的产品配置都写 `*`，对应型号为 `*` 的设备；厂商为具体产品编写的配置会在这里写明自己的型号，例如 `F1`。

同一产品存在多个来源的版本时，名称旁会标注 **内置**、**自定义文件**、**已保存** 或 **在线**。在线产品列表来自 GitHub，Home Assistant 无法访问 GitHub 时，内置产品仍然可用。

### 4. 选择设备

ESP-Weaver 在局域网中查找已开启本地控制且尚未添加的设备，并把它们分成两类列出：

- 通过 mDNS 广播了型号且型号与所选产品一致的设备，显示为「产品名-型号-编号」，例如 `Lightbulb-*-1`；
- 没有广播型号的设备，显示为 `Other device-1`、`Other device-2`。

广播了型号但型号与所选产品不一致的设备不会出现在列表中。

设备是否广播型号取决于固件，`led_light` 示例有三种情况：

| 固件 | mDNS TXT 记录中的 `model` | 在「灯泡-\*」下的显示 |
|---|---|---|
| 评估中心提供的预编译固件 | 没有这一项 | **Other device-1**，可以添加 |
| 自行编译的带 `model` TXT 记录的固件，并在代码中把型号设为 `*` | `*` | **Lightbulb-\*-1**，可以添加 |
| 自行编译的带 `model` TXT 记录的固件，但没有设置型号 | 工程名 `led_light` | 不列出，向导提示没有与所选产品匹配的设备 |

按本文操作时，您的开发板显示为 **Other device-1**，选择它即可。这是正常现象，不代表所选产品不匹配。第三种情况的处理方法见[下一步](#下一步)。

![添加向导第 4 页：设备列表同时列出已广播型号的 Lightbulb-*-1 和未广播型号的 Other device-1](figures/ui_png/ui-wizard-device-list-other-device-zh.png)

列表中的名称不包含节点 ID 或 IP 地址。局域网内有多台未添加的设备时，建议先让其他设备断电，只保留待添加的这一台。

### 5. 输入 PoP

输入第三步记下的本地控制 PoP，点击 **提交**。页面上的说明指向 ESP RainMaker Apps 的节点详情页，该页面显示的值与控制台日志中的值相同。固件未启用安全验证时，向导会自动跳过这一页。

![添加向导第 5 页：输入本地控制 PoP](figures/ui_png/ui-wizard-enter-pop-zh.png)

PoP 正确时，ESP-Weaver 完成安全握手、读取设备信息并创建实体，随后进入最后一页「命名和分配」。在这里可以修改设备名称，并为设备选择所在的区域，然后点击 **完成**。

![添加设备的最后一页「命名和分配」：设备名称为 Light，区域选择卧室](figures/ui_png/ui-wizard-name-and-assign-zh.png)

## 第六步：验证实体

进入 **设置** → **设备与服务** → **ESP-Weaver**，点击设备 `Light`，打开设备页。

`led_light` 示例会创建 6 个实体：

| 实体 | 实体 ID（示例） | 说明 |
|---|---|---|
| 灯泡 | `light.wo_shi_light_lightbulb` | 开关、亮度、颜色 |
| 重启 | `button.wo_shi_light_reboot` | 重启开发板 |
| Wi-Fi 重置 | `button.wo_shi_light_wi_fi_reset` | 清除 Wi-Fi 配置，之后需要重新配网 |
| 恢复出厂 | `button.wo_shi_light_factory_reset` | 恢复出厂设置，见下方警告 |
| 时区 | `text.wo_shi_light_timezone` | 设备时区 |
| 时区 (POSIX) | `text.wo_shi_light_timezone_posix` | POSIX 格式的设备时区 |

实体 ID 由区域名、设备名和实体名组成。上表以设备名为固件默认的 `Light`、设备所在区域为「卧室」为例，`wo_shi` 是「卧室」的拼音；这两项都在「命名和分配」页中设置。区域不同时这一段随之变化；没有为设备选择区域，或者 Home Assistant 版本较早时，实体 ID 中没有区域名，例如 `light.light_lightbulb`。实际的实体 ID 可以点击实体，在其设置的「实体标识符」中查看。下文示例中的实体 ID 请替换为您自己的。

> [!WARNING]
> 请谨慎点击 **恢复出厂**。恢复出厂会清除开发板的配网信息，本地控制 PoP 也会重新生成。之后需要重新配网、重新读取 PoP，并在 Home Assistant 中删除原设备后重新添加。

可以用下面三种方式确认设备已正常连接：

1. **在界面上控制**：在设备页的「控制」区域点击灯泡的开关，开发板上的 LED 应立即亮灭；点击灯泡名称，可以调节亮度和颜色。开发板没有板载 LED 时，可以查看网页控制台中是否出现以 `Received write request via` 开头的日志。
2. **调用动作**：进入 **设置** → **工具** → **动作**，切换到 YAML 模式，执行：

   ```yaml
   action: light.turn_on
   target:
     entity_id: light.wo_shi_light_lightbulb
   data:
     brightness_pct: 60
     hs_color: [200, 80]
   ```

   开发板上的 LED 应变为蓝色。
3. **反向同步**：在 ESP RainMaker Apps 中关闭这盏灯，Home Assistant 中的状态会在一分钟内变为关闭。延迟的原因见[状态更新方式](#状态更新方式)。

验证通过后，就可以像使用其他 Home Assistant 实体一样使用它，例如加入仪表盘，或编写自动化：

```yaml
alias: 日落开灯
triggers:
  - trigger: sun
    event: sunset
actions:
  - action: light.turn_on
    target:
      entity_id: light.wo_shi_light_lightbulb
```

## 工作方式与限制

### 本地通信

设备的发现、控制和状态读取都在局域网内完成。互联网断开时，只要 Home Assistant 与设备之间的局域网仍然可用，就可以继续控制设备。

ESP-Weaver 不替代 ESP RainMaker Apps：设备仍然连接着 RainMaker 云，App 中的远程控制可以照常使用。固件升级和 RainMaker 场景不在 ESP-Weaver 的范围内，仍需在 RainMaker 侧完成。

### 状态更新方式

RainMaker 固件不会主动向 Home Assistant 推送状态，ESP-Weaver 通过轮询获取，每 60 秒读取一次。因此：

- 从 Home Assistant 发出的控制指令会立即下发到设备；设备拒绝或没有收到指令时，Home Assistant 会报错，并立即读回设备的真实状态；
- 通过 ESP RainMaker Apps、设备按键等其他途径造成的状态变化，最长需要约一分钟才会反映到 Home Assistant 中。编写依赖设备状态的自动化时需要考虑这一延迟。

### 与 ESP RainMaker Apps 同时使用

设备同一时刻只保留一个本地控制会话。手机与设备在同一局域网时，ESP RainMaker Apps 会通过本地控制操作设备，这会取代 Home Assistant 的会话；Home Assistant 在下一次操作或轮询时重新建立会话。两者都可以照常使用，ESP-Weaver 对此的处理是：

- 会话被取代期间，实体保持可用，不会短暂变为「不可用」；
- 此时从 Home Assistant 发出的操作不会丢失：ESP-Weaver 先重建会话再发送，从点击到生效需要 1～2 秒，界面上的状态可能在此期间短暂跳变一次；
- 会话重建不成功时，操作报错；实体不会因此立即变为不可用，连接中断 5 秒后仍无法连接时才显示为不可用。

### 离线与重连

| 情形 | 表现 |
|---|---|
| 设备断电或断网 | ESP-Weaver 在下一次轮询或操作时发现，因此最迟约一分钟；发现后再等 5 秒仍未连接成功，实体显示为不可用 |
| 连接短暂中断，5 秒内恢复 | 实体一直保持可用，状态历史中不会出现「不可用」 |
| 设备重新上线 | 设备重新连接 Wi-Fi 后会在局域网内广播自己，ESP-Weaver 收到后立即重连，实体通常在几秒内恢复可用 |
| 设备长时间离线 | ESP-Weaver 持续重试：发现断线后先立即重连一次，失败后间隔 1、2、4、8、16、30 秒重试，此后每次轮询再重复一轮 |
| 设备的 IP 地址变化 | ESP-Weaver 通过 mDNS 获取新地址，不需要人工处理 |

### 更换产品配置

设备添加后仍可以改用另一份产品配置，例如您修改并上传了自己的产品配置文件。进入 **设置** → **设备与服务** → **ESP-Weaver**，在该设备对应的条目行点击齿轮图标（**配置**），重新选择厂商和产品。这个入口在 ESP-Weaver 集成页，不在设备页。更换产品会重新创建该设备的实体，新旧产品中都有的实体保留实体 ID 和历史记录。

![ESP-Weaver 集成页：设备条目行右侧的齿轮图标即「配置」入口](figures/ui_png/ui-integration-entry-configure-zh.png)

![点击齿轮后的「更换产品」对话框，显示当前产品并重新选择厂商](figures/ui_png/ui-change-product-zh.png)

对添加时广播过型号的设备，所选产品的型号与设备上报的型号不一致时，会显示「产品不匹配」页，列出所选产品和设备型号。此时产品不会更改：点击 **提交** 可以重新选择，关闭对话框则保留当前产品。以 Other device 添加的设备不核对型号。截图中的产品「灯泡 A1」是为演示上传的自定义配置。

![「产品不匹配」页：显示所选产品与设备型号，产品未更改](figures/ui_png/ui-product-mismatch-zh.png)

### 产品配置更新

设备绑定的是添加时的产品配置版本。产品配置有新版本时，Home Assistant 会在 **设置** → **系统** → **修复** 中显示一条以产品名开头的提示，例如「灯泡 有可用的产品更新」。打开后列出使用该产品的全部设备，以及每台设备更新前后的实体数量；确认后才会应用到这些设备。

## 故障排查

### 网页上点击「连接」后看不到串口

- 确认使用的是 Chrome 或 Edge 浏览器。
- 确认 USB 线是数据线，而不是只能充电的线。
- 关闭其他正在占用该串口的程序，例如串口终端、IDE 的串口监视器、`idf.py monitor`。
- Linux 下确认当前用户有权限访问串口设备（通常需要加入 `dialout` 组）。

### 控制台中找不到带 `POP` 的日志行

- 这一行只在开发板连接 Wi-Fi 之后输出。配网未完成时不会出现，请先完成[第二步](#第二步为开发板配网)。
- 日志被清空或滚动过去时，点击页面上的 **复位**，开发板重新连接 Wi-Fi 后会再次输出。
- 在控制台中查找 `Reporting params` 或 `Local Control` 可以快速定位。

### 找不到 ESP-Weaver 集成

- 手动安装或通过 HACS 安装后，必须重启 Home Assistant。
- 确认 Home Assistant 版本不低于 2025.12.5。
- 手动安装时，确认目录结构是 `<配置目录>/custom_components/esp_weaver/manifest.json`，没有多余的嵌套目录。
- 在 Marketplace 中添加仓库失败时，确认 Home Assistant 主机可以访问 GitHub，也可以在 Marketplace 页面右上角菜单的 **下载源** 中切换下载源。

### 产品列表中没有对应产品

- 确认上一页选择的厂商是 **乐鑫**。
- `led_light` 示例使用内置产品「灯泡-\*」，不依赖网络。厂商列表或产品列表不完整时，通常是 Home Assistant 无法访问 GitHub，只影响在线产品。

### 设备列表中没有设备

向导提示未找到设备，说明 Home Assistant 没有收到设备的 mDNS 广播。按以下顺序排查：

1. **设备是否在线**：确认 ESP RainMaker Apps 中设备显示为在线，网页控制台中没有反复重连 Wi-Fi 的日志。
2. **设备是否在广播**：在同一局域网的电脑上执行[第三步中的 mDNS 查询命令](#可选确认设备已在局域网内广播)。查询不到时，问题在设备或路由器一侧：检查路由器是否开启了 AP 隔离，开发板是否连接到了访客网络。
3. **Home Assistant 是否在同一网段**：电脑上能查询到而 Home Assistant 中没有发现设备时，问题在 Home Assistant 的网络配置：虚拟机是否为桥接模式，Docker 容器是否使用 `--network=host`，Home Assistant 与开发板是否分属不同的 VLAN。
4. **设备是否已经添加过**：已添加的设备不会再次出现在列表中，此时向导提示发现的设备均已添加。

向导提示发现了尚未添加的设备，但没有与所选产品匹配的设备时，说明设备广播了型号，但与所选产品的型号不一致。先确认产品没有选错；产品正确时，原因在固件：带 `model` TXT 记录的固件没有设置型号时，广播的是工程名（`led_light`），不属于型号为 `*` 的内置产品，处理方法见[下一步](#下一步)。

### 提示 PoP 无效

- 确认输入的是 `"Local Control"` 中的 `POP`，而不是配网 PoP。
- 确认没有多输入空格，字母的大小写与日志一致。
- 设备恢复出厂设置后，本地控制 PoP 会重新生成，需要重新配网并在控制台中重新读取。
- 局域网内有多台设备时，确认所选的设备与读取 PoP 的设备是同一台。

### 向导显示「产品不匹配」

对广播了型号的设备，ESP-Weaver 连接后会用设备上报的型号再核对一次所选产品。不一致时显示「产品不匹配」页，列出所选产品和设备型号，设备不会被添加。点击 **提交** 可以重新选择产品。以 Other device 列出的设备不核对型号，所以按本文操作时不会遇到这一页；它通常出现在使用自己编写的产品配置，且配置中的 `model` 与固件不一致时。

### 添加后缺少实体

实体由产品配置和设备实际上报的参数共同决定：产品配置中声明了但设备没有上报的参数，不会创建实体；设备类型或参数名与产品配置不一致时，对应的实体也不会创建；界面上不会报错，被跳过的实体记录在日志中：没有产品配置声明的设备类型、与产品配置冲突的参数在默认日志级别即可看到，其余需要先打开调试日志（见[查看调试日志与诊断信息](#查看调试日志与诊断信息)）。`led_light` 示例缺少灯泡实体时，通常是因为产品选择了「灯」，请按[更换产品配置](#更换产品配置)改为「灯泡-\*」。

### 设备离线或实体不可用

确认开发板已上电并连接着 Wi-Fi。ESP-Weaver 会自动重连，设备恢复后实体通常在几秒内恢复可用，最长约一分钟，过程见[离线与重连](#离线与重连)。长时间不恢复时，查看网页控制台中开发板的日志，确认它没有反复重启或无法连接 Wi-Fi。

操作时提示无法连接设备，说明 ESP-Weaver 尝试重建连接后仍然无法连接。集成会继续重连，连接中断 5 秒后仍无法连接时，实体才显示为不可用；按上面的方法检查设备即可。

### 查看调试日志与诊断信息

以上方法无法定位问题时，可以打开 ESP-Weaver 的调试日志。进入 **设置** → **工具** → **动作**，切换到 YAML 模式，执行：

```yaml
action: logger.set_level
data:
  custom_components.esp_weaver: debug
```

该设置立即生效，重启 Home Assistant 后失效。日志在 **设置** → **系统** → **日志** 中查看。

设备页「设备信息」卡片中的 **⋮** → **下载诊断信息** 可以导出设备上报的节点配置和所绑定的产品配置。在 GitHub 上[反馈问题](https://github.com/espressif/esp_weaver/issues)时，请附上调试日志和这份诊断文件。

## 下一步

完成 `led_light` 示例后，可以继续尝试：

- **接入自己编译的固件。** ESP-Weaver 要求固件开启 RainMaker 本地控制，即 `CONFIG_ESP_RMAKER_LOCAL_CTRL_AUTO_ENABLE=y`。[esp-rainmaker 仓库](https://github.com/espressif/esp-rainmaker)的 `led_light` 示例已在 `sdkconfig.defaults` 中开启；其他固件请自行确认该选项。

  另外需要注意型号。内置产品对应型号为 `*` 的设备，而示例没有设置型号。固件带 `model` TXT 记录时，没有设置型号的设备广播的是工程名（`led_light`），不会列在内置产品下。此时在示例的 `app_main()` 中加一行，位置在 `esp_rmaker_node_init()` 之后、`esp_rmaker_start()` 之前：

  ```c
  esp_rmaker_node_add_model(node, "*");
  ```

  固件不带 `model` TXT 记录时不需要改动，设备以 Other device 列出。详见 README 的[设置型号](../README_zh.md#设置型号)。
- **接入 ESP RainMaker Neo 设备。** [ESP RainMaker Neo](https://github.com/espressif/esp-rainmaker-neo-firmware) 固件启动 Neo 的本地控制服务后，设备广播 `_esp_rmaker_ctrl._tcp`（使用前文的 mDNS 查询命令时改用这个服务名），添加步骤与本文相同。ESP-Weaver 根据设备广播的服务自动区分两种固件，并使用内置产品中对应的一套配置，向导中不需要额外选择。接入后的差别有两处：设备页上的重置按钮是「网络重置」而不是「Wi-Fi 重置」；固件配置为 Security 1 且不需要 PoP 时，向导会跳过输入 PoP 的一页。
- **为自己的产品编写产品配置。** 固件、节点配置与产品配置的对应关系见[ESP-Weaver：产品 Profile 与固件映射](esp_weaver_product_profile_and_firmware_mapping_zh.md)；从零编写的步骤见[开发产品 Profile：从固件到 Home Assistant](developing_a_product_profile_zh.md)。
- **了解产品配置的全部细节。** 产品列表如何汇总、修改后如何生效、各字段的含义见[设备 Profile 详细说明](device_profiles_in_detail_zh.md)。

## 相关资源

- [ESP-Weaver 仓库](https://github.com/espressif/esp_weaver)
- [ESP-Weaver 使用说明（README）](../README_zh.md)
- [ESP-Weaver 产品 Profile 仓库](https://github.com/espressif/esp-weaver-profiles)
- [ESP RainMaker 固件仓库](https://github.com/espressif/esp-rainmaker)
- [ESP RainMaker Neo 固件仓库](https://github.com/espressif/esp-rainmaker-neo-firmware)
- [ESP RainMaker 评估中心：灯（led_light）示例](https://evaluation.rainmaker.espressif.com/zh/specs?id=RainMaker_led_light)
- [问题反馈](https://github.com/espressif/esp_weaver/issues)
