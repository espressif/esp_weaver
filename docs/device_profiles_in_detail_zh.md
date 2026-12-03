# 设备 Profile 详细说明

[English](device_profiles_in_detail.md)

本文说明集成如何处理一份产品 profile（即界面中的「产品配置文件」）：列表如何汇总、设备如何绑定、改动如何生效、修改每个字段有何影响，以及如何按现象排查问题。本文是写完第一份
profile 之后的参考手册。首次编写 profile 时——固件侧需要确认的事项、如何参照示例完成编写、如何进行首次联调——请先阅读[开发产品 Profile：从固件到 Home Assistant](developing_a_product_profile_zh.md)。

每台 ESP-Weaver 设备绑定**一个产品 profile**：一份 YAML 文件，写明这款产品上报的全部设备类型各自对应哪些 Home Assistant 实体。添加设备时先选厂商、再选产品，此后该设备只按这份文件解析，不与任何其他文件合并、覆盖或回退。

本指南假设集成已安装，且设备能够被发现；安装与发现问题见
[README](../README_zh.md)。修改实体显示名称无需编写 profile，见[实体存在但不符合预期](#实体存在但不符合预期)。

## profile 的编写

编写第一份 profile 的完整步骤——固件侧应确认的事项、现有定义的复制方法、与固件的对照调整——见[开发产品 Profile：从固件到 Home Assistant](developing_a_product_profile_zh.md)。下文说明集成如何使用此类文件。

## 文件结构

本文件格式的规范说明在 profile 仓库的[产品 Profile 文件格式](https://github.com/espressif/esp-weaver-profiles/blob/master/docs/profile_format_zh.md)：字段规则、语言代码、内容哈希与索引以该文为准。本节为概览，下文说明集成如何使用此类文件。

一份完整可用的文件——与[开发产品 Profile：从固件到 Home Assistant](developing_a_product_profile_zh.md#完整示例)
中相同的示例，固件上报型号为 `L3` 的一台调光灯：

```yaml
version: 1
vendor: acme
vendor_label: "Acme"
vendor_labels:
  zh-Hans: "Acme"
product: bulb
product_label: "Acme dimmable bulb"
product_labels:
  zh-Hans: "Acme 调光灯"
model: "L3"
devices:
  - type: esp.device.lightbulb        # 与固件的设备类型一致
    entities:
      - platform: light
        name: "Lightbulb"
        key: lightbulb
        attributes:
          state:                       # 灯的开关，对应 Power 参数
            param: "Power"
            data_type: bool
            properties: [read, write]
      - platform: number               # 自定义参数映射为滑块
        name: "Light Intensity"
        key: light_intensity
        attributes:
          value:
            param: "Intensity"
            data_type: int
            properties: [read, write]
            bounds: { min: 0, max: 100, step: 1 }
```

本示例未使用 `services:`（可选，块结构与 `devices` 相同），见下文。设备块还可以带 `name:`，将其限定到某个设备实例名。

- **`version: 1`** 缺失或取值不符时整份文件被拒绝。
- **`vendor` / `product`** 必填，二者合起来构成产品的标识 `acme/bulb`，在列表、诊断信息和设备绑定中均以此标识出现。集成不从文件名或所在目录推断任何信息，因此无论文件放在何处、如何命名，其标识都保持不变；缺少任一字段的文件会被拒绝，并生成一条修复提示。
- **`product_label`** 是列表中显示的名称，不写时显示标识。可选的 **`product_labels`**
  按语言给出译名：键必须是 Home Assistant 的语言代码（如 `en`、`zh-Hans`、`zh-Hant`），`en-Hans` 这类不存在的代码会被校验拒绝；地区变体（如 `en-GB`）使用其主语言（`en`）的译名，没有译名时回退到 `product_label`。
- **`vendor_label`** 与 **`vendor_labels`** 是厂商 ID 对应的显示名与译名，规则与
  `product_label` / `product_labels` 相同；不写时列表中直接显示 `vendor` ID。
- **`model`** 必填：填写该产品的设备上报的型号（即 `esp_rmaker_node_add_model` 设置的值），逐字节比对。写 `"L3"` 时仅匹配上报型号恰为 `L3` 的设备，同一厂商的两款灯即以此区分；它在列表中紧跟名称（`Acme 调光灯-L3`），也是设备页的「型号标识」。乐鑫按设备类型编写的参考 profile 均写 `"*"`，对应固件上报型号为 `*` 的设备，即基于参考固件的设备。厂商的设备列在厂商自己的产品下，不会列在参考 profile 下。空字符串会被拒绝。

  省略该键会报错，每份文件都必须写明其对应的型号。文件中没有任何字段可让集成代替用户选择：选择哪个产品完全由用户在列表中决定。
- **`devices:`** 声明该产品上报的全部**设备**类型，即节点配置 `devices[]` 中的
  `esp.device.*`。同一 `(type, name)` 在一份文件中只能出现一次。
- **`services:`** 声明**服务**类型，即节点配置 `services[]` 中的 `esp.service.*`。十个
  RainMaker 公共服务（`ota`、`time`、`schedule`、`scenes`、`system`、`local_control`、`connectivity`、`groups`、`rmaker-controller`、`rmaker-user-auth`）已由内置的
  `device_profiles/service_layer.yaml` 提供，产品 profile 不必重复；声明了同一类型时以产品
  profile 为准。内置服务层仅用于补充：产品 profile 未声明的类型才使用内置定义。

`devices:` 与 `services:` 分属彼此独立的两张查找表：将服务类型写入 `devices:` 不会报错，但也不会匹配。

## 现有定义的复用

乐鑫内置文件的位置，以及如何按设备类型复制定义块，见[开发指南](developing_a_product_profile_zh.md#编写步骤)。

## 与固件的对照

固件与 profile 如何逐项对应——型号、设备类型、实例名、参数名与参数形态——见开发指南的[固件侧核查清单](developing_a_product_profile_zh.md#固件侧核查清单)与[完整示例](developing_a_product_profile_zh.md#完整示例)。

## 部署与选择

### 放入目录

自定义 profile 放在配置目录下的 `esp_weaver/` 文件夹，即 Samba 中的 `\\homeassistant\config\esp_weaver\`。文件可以直接放在该文件夹下，也可以按子目录整理；文件名和子目录名不参与判断，文件列在哪个厂商下，由其声明的 `vendor`、`product` 决定。目录不存在时新建；`.yaml` 与 `.yml` 均可。该目录位于集成之外，升级不会覆盖。

只有一种情况需要区分目录：同一产品要为 ESP RainMaker 设备和 ESP RainMaker Neo 设备各提供一份文件。此时按仓库的目录结构，在厂商目录下分别放入 `classic/` 和 `neo/`：

```text
esp_weaver/
  acme/
    classic/plug.yaml    仅用于 ESP RainMaker 设备
    neo/plug.yaml        仅用于 ESP RainMaker Neo 设备
```

`classic/`、`neo/` 必须位于厂商目录之下才有此作用；直接放在 `esp_weaver/classic/` 或 `esp_weaver/neo/` 下的文件，对两种设备都适用。

三种放入方式等效，区别仅在所需的访问权限：

| 方式 | 步骤 |
|------|------|
| **直接放置文件** | Home Assistant OS 上经 Samba 或 File Editor 应用；Core 上直接复制。各平台访问方式见下一节 |
| **上传**（仅需浏览器） | **设置** → **设备与服务** → **添加集成** → **ESP-Weaver**，第一步选择文件并提交。文件保存到 `esp_weaver/` 下，沿用本地文件名；随后的选择列表中即可看到它。修改后重新上传时勾选「替换现有同名文件」 |
| **从链接下载**（profile 已发布至网络，且已存在至少一台设备） | **设置** → **工具** → **动作** → `esp_weaver.reload` → 填写 `url` → 执行。更新时勾选 `overwrite` |

将文件放入目录后，该产品即**出现在列表中**；此操作不会改变任何已添加设备。

### 添加设备时选择

添加设备时，在搜索设备之前先选择产品：先选择厂商，再选择该厂商的产品。产品由您确定，无需先连接设备。这两步列出四个来源中找到的**每一份**文件：

| 来源 | 列表中的标注 | 位置 | 说明 |
|------|------------|------|------|
| 内置 | 「内置」 | `custom_components/esp_weaver/device_profiles/espressif/`（`classic/` 与 `neo/`） | 随集成安装，始终可用。它是仓库 `vendors/espressif/` 在打包时的一份副本；两处相同时每个乐鑫产品只有一行 |
| 您的文件夹 | 「自定义文件」 | `<配置目录>/esp_weaver/` | 自行放入的文件 |
| 缓存 | 「已保存」 | `.storage/esp_weaver.profiles` | 某台设备绑定时留存的内容副本，使设备离线时也能解析；可能比其来源文件旧 |
| 仓库 | 「在线」 | GitHub 上的 [`espressif/esp-weaver-profiles`](https://github.com/espressif/esp-weaver-profiles)，经 HTTPS 读取 | 本地副本存于 `.storage/esp_weaver.repository`，分两层。索引层（每个产品一条，数百字节）在显示列表时获取并按索引更新；文件按产品下载：仅在选中某个产品时下载该产品的文件，本地副本中已有该文件且哈希与索引一致时不再下载。已下载的产品仅在刷新时索引显示其哈希发生变化的情况下重新下载一次，绑定该产品的设备收到的更新提示即来源于此。每次下载都校验格式与哈希。无法联网时按上次同步的副本列出，列表顶部会给出说明；下载过的产品在离线时始终可选，从未下载过的仓库产品在离线时选中会提示「无法加载所选产品。请检查网络连接，或选择其他产品。」 |

**第一步：厂商。** 列表为厂商名称，每个有 profile 的厂商一项。无论文件放在何处，都列在其声明的
`vendor` 下。

**第二步：该厂商的产品。** 每项为产品名称加型号（`product_label` 和 `model` 以连字符相连，如 `Light-A10`），即产品包装上标注的信息；不显示设备类型和品类。产品名称按界面语言显示（有
`product_labels` 译名时使用译名），型号原样显示。产品只有一个来源时，不标注文件来源。乐鑫内置产品的型号均为 `*`，共 35 个，中文界面下列表的前几项如下（英文界面下第二项为
`Lightbulb-*`）：

```
灯-*
灯泡-*
空调-*
加湿器-*
开关-*
温度传感器-*
...
```

同一产品的多份副本只要完全相同（名称相同、映射相同），无论位于何处，都合并为一行：内置的乐鑫 profile 和仓库中的同一文件、您原样复制到文件夹中的文件、设备绑定时留存而原文件未变的缓存副本。这些副本之间没有差别，因此按来源顺序（您的文件夹、内置、缓存、仓库）取第一份代表全部。

同一产品有多个**版本**时，每个版本列一行，每行以一个标注说明其来源——「内置」「自定义文件」「已保存」「在线」（英文界面为 `built-in`、`custom file`、`saved`、`online`）——由您从中选择。集成不代为决定，也不显示路径或哈希，该标注足以区分各版本。只有一个版本的产品不带任何标注，与其他产品有几个来源无关。例如，某厂商既有内置文件，又有您修改过的同名产品文件，且仓库中的 `humidifier.yaml` 在集成打包之后又有修改，其列表如下：

```
灯泡-*
加湿器-*  [内置]
加湿器-*  [在线]
开关-*  [自定义文件]
开关-*  [内置]
```

仓库按某个 pull request 读取时，来自该 pull request 的行不标「在线」，而标 `开关-*  [pull request #123]`，即 PR 作者需要查找的行。本版本不提供按 pull request 读取的功能，见[发布到仓库](#发布到仓库)。

仅当两行仍然完全相同时才附加更多信息：您的两份文件 `vendor`、`product` 相同而映射不同时，各附文件名；同一产品有两份缓存副本时，各附哈希；两个不同产品的 `product_label`、`model` 恰好相同时，各附文件：

```
Light-A10  [自定义文件: hall.yaml]
Light-A10  [自定义文件: porch.yaml]
```

添加一台设备之后，其绑定的产品会留存一份缓存副本。原文件未变时，列表与之前相同；原文件变化之后，设备仍绑定的副本显示为第二行：

```
灯-*
灯泡-*  [内置]
灯泡-*  [已保存]
```

列表按产品的品类排序：照明（light）、气候（climate、fan、humidifier、water_heater）、遮阳门窗（cover、valve）、安防（lock、alarm_control_panel、siren）、影音（media_player、remote）、清洁（vacuum、lawn_mower）、开关插座（switch）、传感器（sensor、binary_sensor、event）、多设备、其他，同类产品相邻排列。品类无需在文件中声明，也不显示，由产品中各实体的
`platform` 推导，按上述顺序取第一个匹配的品类。

两步都不代替用户选择，也不预选任何一项：同一产品有两个版本时列出两项，各项标明其来源，由用户区分；只有完全相同的副本才合并为一行。两步都可以在输入框中键入关键字筛选，筛选对象是列表中显示的文字：中文界面下键入「灯泡」、英文界面下键入
`lightbulb` 可找到上面第一项；输入的内容本身不能作为选择，只能从筛选后的列表中选择一项。

选定产品后进入发现设备和输入 PoP 的步骤。本版本仅提供本地控制，没有选择连接方式的步骤。

**本地发现只列出该产品的设备。** 固件在 mDNS TXT 记录中广播自身的型号（`model`，即
`esp_rmaker_node_add_model` 设置的值；未设置时广播工程名），集成在握手之前即可读取，并据此从网络上的所有设备中筛选出所选产品的设备，无需用户自行判断。（记录中还有 `type`，即
`esp_rmaker_node_init` 传入的节点类型，目前不使用。）判定依据有两项，连接前后各判定一次：

- **SDK**：两种 RainMaker SDK 对部分参数的上报不同（`Light Mode` 在 ESP RainMaker 上为
  0～2，在 ESP RainMaker Neo 上为 1～2），而 profile 声明的内容必须与设备上报的完全一致。因此乐鑫内置产品各有两份文件：`classic/fan.yaml` 用于 ESP RainMaker 设备，`neo/fan.yaml` 用于
  ESP RainMaker Neo 设备。两份文件属于同一个产品（ID 同为 `espressif/fan`，名称相同），产品列表中只有一行「风扇-*」，选中该产品时两份文件都会下载。设备使用哪种 SDK，由其广播的
  mDNS 服务决定：`_esp_local_ctrl._tcp` 或 `_esp_rmaker_ctrl._tcp`。两种设备都会扫描；选中某台设备后，使用该产品中对应其 SDK 的文件进行核对和绑定，即该 SDK 目录下的文件；仓库中的每份文件都位于这两个目录之一。您自己的文件对两种设备都适用，除非您按同样的方式将其放在 `classic/` 或 `neo/` 下。仅为一种 SDK 提供了文件的产品，只列出该 SDK 的设备。
- **型号**：设备上报的型号必须与产品声明的型号逐字节相同。产品写 `A1` 时仅匹配该型号，同一厂商的两款灯（`A1`、`A2`）即以此区分。`"*"` 也是一个普通型号：乐鑫的参考
  profile 使用该型号，对应固件上报 `*` 的设备。未设置型号的固件上报的是工程名，不会列在这些产品下。

设备类型不参与这两项判定。设备类型在连接并读取设备配置之后逐个实体处理：产品声明了而设备没有的设备类型不会创建任何实体；设备上报了而产品未声明的设备类型，在日志中列为未声明。

列表中每行为产品名称、型号和编号，如 `Light-A1-1`、`Light-A1-2`；不显示 node ID、IP 地址、安全等级和 SDK，这些信息无法帮助用户对应到具体设备。每行对应哪种 SDK 由集成内部记录。

**没有广播 `model` 的固件**（不带 `model` TXT 记录的 ESP RainMaker 或 ESP RainMaker Neo 固件）无法从记录判断其所属产品，排在其他设备之后，显示为 `Other device-<n>`，连接后再核对。两种 SDK 的规则相同：记录中带有
`model` 的 ESP RainMaker Neo 设备同样列在其产品下，并按该型号核对。网络上既没有广播该产品型号的设备，也没有未广播型号的设备时，流程结束并说明发现的设备数量。

连接并读取设备配置后，先用配置中的 `info.model` 按同一规则再判定一次——TXT
记录仅为设备的简要描述，节点配置才是完整依据。没有广播型号的设备不做这一判定，添加时和此后更换产品时均如此：此类固件将工程名作为 `info.model` 上报，无法说明其所属产品。不相符时明确说明设备上报的型号和产品要求的型号，**不添加**设备，只能改选其他产品；相符时立即绑定。该产品将创建多少实体、哪些实体因缺少参数不会创建、哪些设备类型和服务该产品没有声明，在打开调试日志后写入日志。

Home Assistant 的对话框没有返回按钮，因此每个有上一步的页面底部都有一个下拉框「操作」，选项为「下一步」和「上一步」，默认「下一步」：厂商列表返回导入页，产品列表返回厂商列表，设备列表返回产品列表，PoP 页返回设备列表。从设备列表返回后，再次选择产品时会重新扫描网络。

设备名称以固件上报为准：取 `Name` 参数的值（如在 ESP RainMaker Apps 中修改的「客厅灯」），没有该值时使用设备声明时的名称（如 `Light`）；一个节点有多个设备时使用节点自身的名称。节点未提供任何名称时，使用 mDNS 中广播的名称；两者都没有时显示为 `Other device`，可在设备页修改。名称中不含厂商名（产品来自多家厂商），也不含 node ID。

设备页并列显示两类信息：设备在 Home Assistant 中绑定的产品，以及设备自身上报的信息。厂商和型号取所绑定产品的厂商显示名（`vendor_label`，按界面语言取 `vendor_labels` 中的译名）和
`product_label`——内置 profile 为 `Espressif`（中文界面为「乐鑫」）和 `Lightbulb`——添加时写入，更换产品后重写；设备列表可以按厂商筛选。序列号（node ID）、固件版本（`info.fw_version`）和型号标识则由设备自身上报。固件在 mDNS 中广播过型号时，型号标识取
`info.model`——即使该值有意设为与工程名相同；只有参考固件的通用值 `*` 不代表具体硬件，仍留空。绑定在 `A1` 产品上的设备上报 `A2` 时，设备页显示 `Desk lamp (A2)`，OTA 更新后型号标识随之更新，差异可直接识别。设备名称不随之变更。

设备连接后无法读取配置时，没有可供比对的内容，流程随即结束并说明原因，**不会添加设备**，也不会为其绑定任何产品。确认设备在线后重新添加即可。

### 为已添加的设备更换产品

**设置** → **设备与服务** → **ESP-Weaver** → 该设备 → **配置**，厂商、产品两步与添加时相同，顶部以「当前产品」标出设备当前绑定的产品。选定并确认后设备重载，实体按新产品重建；`key` 不变的实体保留实体 ID 与历史。

### 各平台访问配置目录的方式

树莓派等 Home Assistant OS 设备上，配置目录即 Samba 共享中的 `config`（系统内部路径为
`/config`），profile 目录为其下的 `esp_weaver/`。从 Windows、macOS、Linux 连接该共享的方法只在 README 的[方式三：Samba 共享](../README_zh.md#方式三samba-共享home-assistant-ossupervised)中说明，此处不重复。

不使用 Samba 时，**File Editor** 应用可在浏览器中创建和编辑文件，各平台均可；已安装
SSH 应用时可直接复制：

```bash
scp plug.yaml root@homeassistant:/config/esp_weaver/acme/
```

应用商店仅在 Home Assistant OS 与 Supervised 安装方式下可用；Container 与 Core 安装可直接访问宿主机上的配置目录，或使用上传与从链接下载方式。

## 修改后如何生效

设备绑定的是**确认时的文件内容**（以内容哈希标识，副本保存在 `.storage`），不是文件路径。之后编辑、删除、替换文件，或仓库发布新版本，都不会自动改变任何设备——这是有意的设计：正常工作的设备不应因其他位置的改动而变化。

文件变化后，集成在下列时机重新读取目录并比对：启动、添加设备、打开配置对话框、执行
`esp_weaver.reload`。发现某个产品的内容与绑定它的设备不一致时，**设置** → **系统** →
**修复**出现一条「`<label>` 有可用的产品更新」，列出绑定该产品的全部设备。打开后显示每台设备当前的实体数量和更新后的实体数量；确认后，这些设备一并切换到新内容并重载。不确认则不作任何更改。

`esp_weaver.reload` 因此不再直接改变实体，它的作用是：重新读取目录、刷新仓库副本与上述修复提示、重载全部设备（重载后设备仍按各自绑定的内容解析）。三个字段留空即可；填写 `url` 时先下载，再执行同样的操作。**设置** → **工具** → **YAML** → **所有 YAML 配置**触发的是同一个动作。

常见易错点：

| 易错点 | 表现 | 处理 |
|-------|------|-----|
| 修改了文件，设备没有变化 | 设备保留绑定时的内容 | 到**修复**中确认更新；或打开设备**配置**重新选择该产品 |
| 上传时更换了文件名 | 两份文件内容不同时列表里出现两项，都标为「自定义文件」并各附文件名 | 保持文件名不变并勾选替换，或删除旧文件 |
| **动作**页面中 `overwrite` 未启用字段 | 界面显示为已勾选，实际提交的仍是 `false`，覆盖不会发生并报告文件已存在 | 先打开字段右侧的启用开关，再将取值设为开启；或在 YAML 模式中直接写 `overwrite: true` |
| 尚无设备时查找 `esp_weaver.reload` | **动作**页面中不存在该动作 | 该动作在首台设备添加后注册，此前须改用上传或直接放置文件 |
| 设备离线 | 该设备的实体保持原状，不按新内容重建 | 确认设备在线后再次重新加载 |

## 发布到仓库

面向多个用户的产品 profile 可以通过 pull request 提交到 profile 仓库——GitHub 上的
[`espressif/esp-weaver-profiles`](https://github.com/espressif/esp-weaver-profiles)——用于 ESP RainMaker 设备的文件路径为 `vendors/<厂商>/classic/<产品>.yaml`，用于 ESP RainMaker Neo 设备的为 `vendors/<厂商>/neo/<产品>.yaml`；两种设备都支持的产品在两个目录下各放一份。仓库不接受直接放在 `vendors/<厂商>/` 下的文件。合并后所有用户在添加设备时都能在列表中看到该产品。提交方法和评审要点见该仓库的 README。

仓库根目录的 `index.json` 列出每个产品的标识、厂商与产品的显示名及译名（`vendor_label`、`vendor_labels`、`product_label`、`product_labels`）、`model`、路径与内容哈希，由仓库自带的工具（`tools/build_index.sh`，基于 `tools/profilelib/`）生成：该工具实现与集成相同的 schema
和内容哈希，工具接受的文件即集成会列出并加载的文件；所依据的格式规范见仓库的[产品 Profile 文件格式](https://github.com/espressif/esp-weaver-profiles/blob/master/docs/profile_format_zh.md)。厂商的 PR 应包含的内容、仓库 CI 的检查项、索引的重新生成方法和评审要点，以该仓库的 README
为准，此处不重复。集成一侧只获取整份索引，不按型号查询；文件只在选中该产品时下载，之后仅在索引显示其哈希变化时重新下载，并要求每份下载内容的哈希与索引一致。乐鑫自己的产品也在该仓库中（`vendors/espressif/`）维护；集成内置的 `device_profiles/espressif/` 由维护者在修改仓库的同时手动修改并提交。两个仓库的 CI 均不跨仓库同步或比对（包括两份 profile 代码），由维护者使用 `tools/check_shipped_profiles.py` 与
`tools/check_profile_code_sync.py` 对照本地检出的仓库手动校验。

PR 中的文件可在合并前试用（需开启输入框，见下文）。PR 的 CI（`.github/workflows/profile_index.yml`）在每次 push 时使用该工具为 PR
的文件生成一份 `index.json`，发布到 `espressif/esp-weaver-profiles` 的 `ci-indexes` 分支下的 `pr-<编号>/index.json`，其中记录
fork 与所基于的提交；PR 关闭后该目录被删除。集成可以改为读取这份索引：列出该 PR 的产品，仅在选中某个产品时按索引记录的提交下载对应文件，与读取已发布仓库的方式完全相同。CI
拒绝的文件在表单提交时同样被拒绝，提示信息与 CI 一致。所跟随的 PR 保存在 `.storage/esp_weaver.repository`；每次启动、执行 `esp_weaver.reload`
和显示列表时都重新读取一次，列表顶部会说明当前读取的 PR 和提交。索引通过 GitHub
的匿名 API 读取，限额为每小时 60 次，每次读取消耗一次；限额用完后改为读取 raw 文件，可能滞后数分钟。

对应的输入框（在**添加设备**第一步填写 PR 编号，格式为 `123`、`#123` 或 PR 的 URL）在本版本中不显示。该机制仍然保留，由 `const.py` 中的
`REPOSITORY_SOURCE_FIELD_ENABLED` 开启；开启后，输入框会预填当前跟随的 PR，清空后恢复读取已发布的索引。

## 进阶说明

### 查找规则

产品 profile 内条目的标识是 `type` 与 `name` 的**组合**。同一 `type` 之下可并存若干个限定到具体设备实例名的条目，以及一个不带 `name:` 的**默认条目**。解析一台设备时先查找
`type` 与 `name` 均精确匹配的条目，不存在时回退到该 `type` 的默认条目。仅有带 `name:`
的条目时，其余同类型设备没有映射。

查找范围仅限所绑定的文件和内置服务层，不涉及任何其他文件。

### 字段修改的影响

| 修改的字段 | 对既有实体的影响 |
|-----------|-----------------|
| `name`、`icon`、`device_class`、`state_class`、`unit`、`display_precision`、`entity_category`、`auto_reset`、`alert`、`extra_attributes`，以及属性下的 `param`、`bounds`、`scale`、`map`、`options`、`invert`、`properties`、`optional` | **安全。** 实体 ID、历史数据与自动化引用全部保留，仅属性或行为发生变化 |
| `key` 或 `platform` | **实体身份被替换。** `key` 决定 `unique_id`，`platform` 决定实体所属的域，修改任一项等同于删除原实体并新建一个：注册表中的原记录被删除，该实体的界面自定义与区域归属随之丢失 |
| 删除整个 entity 块；`param` 改为设备未上报的参数名且未标记 `optional: true`；`platform` 改为 `none`；`type`、`data_type`、`ui_type`、`properties`、`bounds`、`options` 或 `unit` 改成与设备上报不一致的值 | **实体消失。** 参数名为精确匹配，缺少任一必需属性时整个实体不会生成 |
| `model` | **构成更新。** 内容哈希覆盖文件里写的 `devices`、`services` 与 `model`（文件通过校验后计算）；它决定哪些设备属于这个产品，已绑定的设备会收到「有可用的产品更新」修复项，接受之前仍按旧型号匹配。schema 默认值不计入哈希 |
| `product_label`、`product_labels`、`vendor_label`、`vendor_labels`、`vendor`、`product` | **不构成更新。** 不在内容哈希内，不会触发提示。修改 `vendor` 或 `product` 会改变产品 ID，对已绑定的设备而言即为另一个产品 |

`key` 一经使用不应再修改。修改显示名称请使用 `name`，区分同类型的多台设备无需修改
`key`。

`entity_id` 由设备与实体的 `name` 派生，**不随 `key` 变化**：仅修改 `key` 时，新实体通常沿用原 `entity_id`，历史数据因而延续。若同时修改了 `name`，或原 `entity_id` 未及时释放，新实体将获得新的 `entity_id`（形如末尾追加 `_2`），此时引用原 `entity_id` 的仪表盘与自动化才真正失效。判断实体身份是否被替换应查看诊断信息中的 `unique_id`，而非界面上的名称。

### 多台设备

**同一产品的多台设备绑定同一份 profile，各自生成独立的实体，互不冲突。** 十台同款灯共用一个 `esp.device.lightbulb` 定义与同一个 `key`。

**设备名称须在 Home Assistant 界面中设置**，而非在 profile 中设置。设备重命名后，前端显示「设备名 + 实体名」。该名称保存在 Home Assistant 中，重新加载与重启均不会覆盖。

仅有一种情况需要在一份 profile 内分别映射：**同一节点上同类型的设备实例上报的参数不同**。此时在 device 块中添加 `name:`，其值须与固件中的设备实例名一致：

```yaml
version: 1
vendor: acme
vendor_label: "Acme"
vendor_labels:
  zh-Hans: "Acme"
product: dual_light
product_label: "Acme dual light"
product_labels:
  zh-Hans: "Acme 双灯"
model: "D2"
devices:
  - type: esp.device.lightbulb
    name: "Living Room Light"      # 固件中的设备实例名，非 Home Assistant 设备名
    entities:
      - platform: light
        name: "Ceiling Light"
        key: light
        attributes:
          state: { param: "Power", data_type: bool, properties: [read, write] }

  - type: esp.device.lightbulb
    name: "Bedroom Light"
    entities:
      - platform: light
        name: "Bedside Light"
        key: light_bedroom
        attributes:
          state: { param: "Power2", data_type: bool, properties: [read, write] }
```

`name:` 的取值须与固件上报的设备实例名**逐字一致，区分大小写**，即与创建该设备的调用的首个参数完全相同——`esp_rmaker_device_create()`，或
`esp_rmaker_lightbulb_device_create()` 这类标准设备函数。不一致时该设备回退到默认条目，且不产生任何错误提示；没有默认条目则没有实体，日志中有一条 `no profile declares` 警告。设备实际上报的实例名可在诊断信息的 `reported.name`
中查看。

### 多份文件

`<配置目录>/esp_weaver/` 下的每份文件是一个独立的产品，彼此不相互影响，不存在加载顺序或覆盖问题。两份文件声明同一设备类型属于正常情况：它们是两个产品各自的定义，以所选产品为准。

两份文件的标识相同（声明了相同的 `vendor`/`product`）而内容不同时，两份都列出，各自标明来源，来源相同时再附文件名，由您选择。自定义文件的标识与内置产品相同时（例如
`esp_weaver/espressif/switch.yaml`），内容有修改时以「自定义文件」列在内置产品一行旁边；内容未修改时合并为同一行。

删除文件不影响已绑定它的设备，设备保留绑定时的内容；删除后该产品不再出现在列表中，也不再向已绑定设备提供更新。

## 故障排查

### 先查看设备实际上报的内容

**设置** → **设备与服务** → **ESP-Weaver** → 该设备条目右侧的 **⋮** 菜单 → **下载诊断信息**。（设备页上的下载包含 `profiles`，但不包含 `profile_files`。）JSON 内容较长，只需查看以下几处。

**`profile_files.binding`** 为该设备绑定的产品：标识、来源、内容哈希。**`profile_files.products`** 为当前可选的全部产品及各自的来源、位置与哈希；**`profile_files.problems`** 为读取失败的文件。

**`profiles.reported`** 为设备实际上报的类型与参数名，将其与 profile、固件代码三方对照即可定位不一致之处：

```json
{
  "kind": "device",
  "name": "Light",
  "type": "esp.device.lightbulb",
  "params": ["Name", "Power", "Brightness", "Hue", "Saturation",
             "CCT", "Intensity", "Light Mode"]
}
```

**`profiles.registry.product`** 为实际解析所用的产品，应与 `binding.id` 一致。**`profiles.entities`** 为当前生效的映射关系，其中 `params` 的键为 YAML 中的属性名、值为设备参数名；与 `reported.params` 对照可确认哪些参数尚未被任何实体使用。**`profiles.skipped`** 为被跳过的实体及原因，以及该产品未声明的设备类型。

### profile 未生效

按以下顺序检查：

1. **设备绑定的是哪个产品。** 诊断信息 `profile_files.binding.id`，或设备**配置**对话框顶部的「当前产品」。绑定的不是目标产品时，在对话框中更换。
2. **绑定的是不是最新内容。** 文件修改之后设备不会自动更新，见[修改后如何生效](#修改后如何生效)。**修复**中有「有可用的产品更新」时确认它。
3. **文件是否在列表中。** 添加设备或打开配置对话框时找不到该文件，说明文件未被读取：确认位于
   `<配置目录>/esp_weaver/` 下、扩展名为 `.yaml`/`.yml`、文件名不以 `.` 开头；再查看**设置** → **系统** → **修复**，校验失败的文件会在此报告错误信息。
4. **设备类型是否匹配。** 选定产品时写入的日志会列出该产品未声明的设备类型；诊断信息 `profiles.skipped.device_types` 亦然。对照固件代码核对 `type`。
5. **顶级字段是否正确。** 设备类型须置于 `devices:` 之下，服务类型须置于 `services:` 之下，两者不可互换。
6. **文件编码。** 文件须为 UTF-8 编码。用 Windows 记事本等按本地代码页另存的文件会被整份拒绝，并在修复中报告 `is not UTF-8 encoded`。
7. **文件位置。** 放在 `custom_components/esp_weaver/device_profiles/` 下的文件会被读取并列出，但集成升级时会被覆盖，**修复**中会有相应提示；请移至 `<配置目录>/esp_weaver/`。

### 部分实体未创建

最常见的原因是参数名不匹配。打开调试日志后，选定产品时写入的日志会列出缺少参数的实体，检索 `is not created` 即可看到：

```text
Node A1B2C3D4E5F6: 'Ceiling Light' of esp.device.lightbulb needs 'Power222',
which 'Light' does not report, so the entity is not created.
Parameter names are matched exactly
```

有两种处理方式：将 `param` 改为设备实际上报的参数名，或为该属性标记 `optional: true`，适用于并非所有设备都具备该能力的场景。同为 `esp.device.lightbulb` 类型，调光灯上报
`Brightness`，彩光灯额外上报 `Hue` 与 `Saturation`，开关型灯仅上报 `Power`，因此除
`Power` 之外的属性均应标记 `optional: true`。

**profile 与设备对参数的描述不一致。** 写出的 `type`、`data_type`、`ui_type`、`properties`、`bounds`、`options` 或 `unit` 与设备上报不一致时，该实体不会生成，日志中有一条默认级别即可见的错误记录，包含 `the profile and the device disagree`。改正该值或删去该字段。

日志中这两类记录都没有时，还有另外两种原因：

**device 块的 `name` 不匹配。** 该设备回退到默认条目，本应由其条目提供的实体全部缺失，且不产生任何记录。逐字对照诊断信息中的 `reported.name` 与 profile 中的 `name:`。

**`platform` 取值不是已实现的平台。** 拼写错误或使用了当前版本尚未实现的平台时，该实体通过校验但在解析阶段被跳过，仅在 debug 级别日志中留下包含 `is not implemented` 的记录。可用取值见[entity 块](#entity-块)。

### 设备显示「设置失败」，实体全部不可用

集成页面上该设备标为设置失败，说明为「保存的产品信息已不可用」或「缺少产品信息」。设备只按其绑定时确认的内容解析，该内容不可用时不会以同名文件或某个内置产品代替，否则创建出的实体并非您确认过的实体。删除该设备，重新添加并选择产品即可；`key` 不变的实体会保留实体 ID 与历史。

### 设备未创建任何实体

在日志中检索 `no profile declares`。该记录表示设备上报的类型未被绑定的产品声明，并会给出最接近的候选类型：或是固件中的类型名有拼写错误，或是选错了产品，或是该产品 profile 缺少相应的定义块。

```text
Node A1B2C3D4E5F6: no profile declares device type 'esp.device.lightbolb',
so 'Light' contributes no entities. Did you mean 'esp.device.lightbulb'?
```

### 实体存在但不符合预期

**实体 ID 变化、历史数据丢失。** 原因是 `key` 或 `platform` 被修改，见[字段修改的影响](#字段修改的影响)。将其改回原值并更新绑定后，实体将以原有 ID 恢复，历史数据通常也会恢复关联。

**修改 `name` 后界面无变化。** 有两种可能。一是该 `key` 存在内置翻译，此时显示名称取自翻译，`name` 仅作为无翻译时的回退值；内置 profile 使用的 key 均有翻译，自定义的
key 则没有，可在 `custom_components/esp_weaver/translations/<语言>.json` 中检索
`entity.<平台>.<key>.name` 确认。二是实际需要修改的是设备名称，设备名称在 **设置** →
**设备与服务** → 进入设备页面 → 右上角设置中修改，此处不受 profile 修改影响。`name` 的另一个作用是决定新建实体的实体 ID，但仅在实体**首次**创建时生效。

**已从 YAML 删除的实体仍然存在。** 通常表示本次解析未成功完成，原因可能是设备离线或上报内容异常。出于安全考虑，未解析出任何绑定时不会删除实体。请确认设备在线后重新加载。

### 启用详细日志

临时或长期开启 debug 日志的方法只在 README 的[故障排查](../README_zh.md#故障排查)中说明，此处不重复。开启后可检索以下日志记录：含 `Profile catalog holds` 的记录给出读取到的产品数；含 `profiles resolved` 的记录列出解析得到的实体 `key`；以 `Removing` 开头的记录表示实体已删除。实体的新建由 Home Assistant 自身记录，不是集成的日志：以 `Registered new` 开头的记录来自 `homeassistant.helpers.entity_registry`，级别为 info，需按同样的方法将该记录器设为 `info` 才能看到。

## 字段参考

### 顶级字段

顶级字段——`version`、`vendor`、`vendor_label`、`vendor_labels`、`product`、`product_label`、`product_labels`、`model`、`devices`、`services`——的规范在
profile 仓库的[产品 Profile 文件格式](https://github.com/espressif/esp-weaver-profiles/blob/master/docs/profile_format_zh.md)，ID、语言代码、型号等规则以该文为准，此处不重复。本节以下为由集成解释的各块字段。

### device 块

`services:` 下的块使用同一结构。

| 字段 | 必填 | 说明 |
|------|------|------|
| `type` | 是 | 固件上报的设备或服务类型，**精确匹配** |
| `name` | 否 | 仅对固件中同名的设备实例生效，**精确匹配且区分大小写**。未指定时对该类型所有设备生效，见[查找规则](#查找规则) |
| `entities` | 是 | 实体定义列表 |

### entity 块

| 字段 | 必填 | 说明 |
|------|------|------|
| `platform` | 是 | Home Assistant 平台，取值见下表。`none` 表示该参数按设计无需对应实体 |
| `key` | 是 | 实体身份标识，**一经确定不应修改** |
| `name` | 是 | 实体 ID 的来源，以及显示名称的回退值 |
| `attributes` | 是 | 属性名到设备参数的映射，`platform: none` 时除外 |
| `icon` | 否 | MDI 图标 |
| `device_class` | 否 | 设备类别 |
| `state_class` | 否 | 统计类别，影响长期统计 |
| `unit` | 否 | 单位。ESP RainMaker Neo 固件也会在参数上上报 `unit`；`sensor` 的 `state`、`number` 的 `value`，以及 `climate`、`water_heater` 的 `current_temperature` 和 `target_temperature` 所对应的参数如果上报了单位，必须与这里的单位一致，否则不创建实体：`celsius` 即 `°C`，`fahrenheit` 即 `°F`，`kelvin` 即 `K`，`lux` 即 `lx`，`percent` 即 `%`，`kpa` 即 `kPa`，`degrees` 即 `°`，`seconds` 即 `s`，`minutes` 即 `min`，`cubic_meters_per_hour` 即 `m³/h`。`climate`、`water_heater` 不写单位时按 °C 处理。设备没有上报单位，或上报的是其他名称时，不比较 |
| `display_precision` | 否 | 显示精度，须为不小于 0 的整数 |
| `entity_category` | 否 | `config` 或 `diagnostic` |
| `extra_attributes` | 否 | 只读的附加属性 |
| `auto_reset` | 否 | 瞬时状态的自动复位，`{ to, after }` 两字段均必填，`after` 为秒数 |
| `alert` | 否 | `attribute` 进入 `levels` 中某一级别时触发 `esp_weaver_alert` 事件，离开时再触发一次，见[告警事件](#告警事件)。`attribute` 须为该实体 `attributes` 或 `extra_attributes` 中已声明的属性名，否则整份文件校验失败 |
| `threshold` | 否 | 仅用于 `number`：`{ of, end }` 指定同一 device 块中的某个传感器，以及本数值实体设定的是其范围的哪一端（`min` 或 `max`）。传感器读数越过该数值时触发 `esp_weaver_alert` 事件，回到范围内时再触发一次 |

`platform` 可取 25 个平台名之一：`alarm_control_panel`、`binary_sensor`、`button`、`climate`、`cover`、`date`、`datetime`、`event`、`fan`、`humidifier`、`lawn_mower`、`light`、`lock`、`media_player`、`number`、`remote`、`select`、`sensor`、`siren`、`switch`、`text`、`time`、`vacuum`、`valve`、`water_heater`；或取
`none`，表示不生成实体。其余取值可通过校验，但在解析阶段被静默跳过，见[部分实体未创建](#部分实体未创建)。

### 告警事件

profile 中没有任何配置会让集成主动通知用户。`alert` 块或 number 上的
`threshold` 只会让传感器在告警开始时向 Home Assistant 事件总线发出一个
`esp_weaver_alert` 事件，结束时再发一个。后续操作——推送到手机、点亮一盏灯，或不作任何处理——由自动化决定，这也符合 Home Assistant 的设计。

每个事件都携带：

| 字段 | 含义 |
|------|------|
| `kind` | `alert` 块为 `level`，阈值 number 为 `threshold` |
| `active` | 告警开始为 `true`，结束为 `false` |
| `node_id` | 设备的 node ID |
| `device` | 设备名称 |
| `entity_id` | 传感器实体 ID |
| `sensor` | 传感器在 profile 中的名称 |

告警开始的事件还携带文案 `title` 与 `message`；`kind: level` 时另有 `level` 与
`state`，`kind: threshold` 时另有 `end`（`high` 或 `low`）、`value`、`threshold`
与 `unit`。告警结束的事件只携带 `level` 或 `end`。

`alert` 各级别的 `title` 与 `message` 可使用占位符 `{device}`、`{state}`、`{level}`；任何超出「引用其中一个名称」的写法——如 `{state.__class__}`、`{device[0]}`——都会被拒绝并记录日志，且不发出事件。阈值告警的文案来自集成的翻译文件，使用服务器语言。

对低电量做出反应的自动化示例：

```yaml
automation:
  - alias: 电量低
    triggers:
      - trigger: event
        event_type: esp_weaver_alert
        event_data:
          kind: level
          active: true
    actions:
      - action: notify.mobile_app_phone
        data:
          title: "{{ trigger.event.data.title }}"
          message: "{{ trigger.event.data.message }}"
```

### attribute 块

仅指定参数名时可简写为一行：`state: "Power"`。

| 字段 | 必填 | 说明 |
|------|------|------|
| `param` | 是 | 设备参数名，**精确匹配**。在 ESP RainMaker Neo 上即参数的 ID，SDK 限制为最多 15 字节且不含 `.` |
| `optional` | 否 | 默认 `false`。为 `true` 时，设备未上报该参数也不影响实体生成 |
| `properties` | 否 | `read`、`write`，以及 ESP RainMaker Neo 的 `indexed`，可任意组合。不写时读写属性取设备上报值；写明时必须与设备上报的标志相同，只有设备端的存储标志（`time_series`、`simple_ts`、`persist`）不参与比较。ESP RainMaker Neo 固件为参数设置了 `indexed` 时，此处必须写 `indexed`；固件未设置时，不能写 |
| `data_type` | 否 | `bool`、`int`、`float`、`string`、`array`、`object`，以及 ESP RainMaker Neo 的 `int64`。不写时取设备上报值；写明时必须与设备相同，`int` 和 `int64` 是两种类型 |
| `bounds` | 否 | `{ min, max, step }`，其中 `min` 与 `max` 必填、`step` 可选。不写时取设备上报值；写明时整块必须与设备相同。用于 `number` 的滑块范围、`light` 的色温范围、`climate` / `water_heater` 的目标温度范围，以及 `scale` 换算；只读读数不使用该字段 |
| `scale` | 否 | `{ to: [下限, 上限] }`，将设备取值线性映射到 Home Assistant 取值。`to` 须为恰好两个数值 |
| `map` | 否 | 设备取值到 Home Assistant 取值的映射表 |
| `options` | 否 | 可选值列表，取值为字符串。不写时取设备上报的 `valid_strs`；写明时必须与设备包含相同的值，顺序不限。设备上报空值时读作未知。上报列表之外的其他值会记录一条 warning 日志且不显示：`select` 保持原选项，`sensor` 读作未知 |
| `invert` | 否 | 读写时取反 |
| `state_when` | 否 | 按伴随参数的取值改写传感器读数 |
| `type` / `ui_type` | 否 | RainMaker 的类型标注。不写时取设备上报值；写明时必须与设备相同 |

profile 中写明且与设备上报不同的字段会导致该实体不创建；日志记录实体、字段名和两侧的值。
