# 开发产品 Profile：从固件到 Home Assistant

[English](developing_a_product_profile.md)

本指南面向首次为自有产品编写 profile（即界面中的「产品配置文件」）的固件开发者。完成本指南的步骤后，将得到一份可直接使用的 profile；实体未按预期生成时，亦可据此定位原因。集成对 profile 的处理方式（列表汇总、改动生效、各字段的影响）见[设备 Profile 详细说明](device_profiles_in_detail_zh.md)；字段合法性以 profile 仓库的[产品 Profile 文件格式](https://github.com/espressif/esp-weaver-profiles/blob/main/docs/profile_format_zh.md)为准。

运行标准 RainMaker 固件、节点上只有一种标准设备类型的设备无需自行编写 profile，添加设备时选择乐鑫内置产品即可。以下三种情形需要编写自定义 profile：固件声明了非标准设备类型；在标准设备上增加了规范之外的参数，或修改了标准参数的名称；一个节点上有多种设备类型（内置产品每个只描述一种）。

## 对应关系

profile 的作用是将固件上报的设备与参数映射为 Home Assistant 实体。

| 固件侧 | profile 中的写法 | Home Assistant 侧 |
|--------|---------------|-------------------|
| 一个节点（node） | 一份产品 profile | 一台设备 |
| 设备：由 `esp_rmaker_device_create()` 或 `esp_rmaker_lightbulb_device_create()` 这类标准设备函数创建，类型为 `esp.device.*` | `devices:` 下的一个 `- type:` 块 | 一组实体 |
| 参数：由 `esp_rmaker_intensity_param_create()` 这类标准参数函数或 `esp_rmaker_param_create()` 创建 | entity 下的一个 attribute，`param:` 填写参数名 | 实体的一个属性（如开关状态、亮度、数值） |
| 参数的形态 | entity 的 `platform` 决定其对应的实体类型 | 如 light、switch、sensor、number |

本文使用以下术语：

- **产品（product）**：一款硬件产品。`vendor` 与 `product` 共同构成其标识，`model` 为设备上报的型号。每台设备仅绑定一个产品。
- **设备类型（type）**：固件为设备声明的类别名，如
  `esp.device.lightbulb`。设备类型与 Home Assistant 的实体平台（platform）不是同一概念。
- **实体（entity）**：Home Assistant 中可查看与控制的对象，如一盏灯或一个温度读数。一种设备类型可生成多个实体。
- **`key`**：实体的唯一标识。投入使用后不得变更；变更后实体将被视为新实体，原有历史数据不再关联。

以下三条规则适用于全部映射过程：

- `type`、设备实例名与参数名（`param`）均为**精确匹配**，且区分大小写。填写不一致时不产生错误提示，对应实体不生成。
- **一份 profile 必须声明该节点的全部设备类型。** 设备仅按所绑定文件解析，未声明的类型不会从其他文件补齐。公共服务（`esp.service.*`）为例外，由集成内置的服务层提供，无需在 profile 中声明。
- 固件未上报的参数不会生成对应实体。仅部分型号上报的参数，应在
  profile 中标记 `optional: true`。

## 固件侧核查清单

编写 profile 前，应依据固件代码确认以下信息。profile 与固件构成同一映射约定的两端，任一项不一致，对应实体即不会生成。

| 检查项 | 固件侧的位置 | profile 中的对应项 |
|--------|--------------|----------------|
| 型号 | `esp_rmaker_node_add_model(node, "L3")`，须在 `esp_rmaker_start()` 之前调用，才会出现在 mDNS 广播中 | 顶层 `model: "L3"`，逐字节一致 |
| 设备类型 | 由标准设备函数固定：`esp_rmaker_lightbulb_device_create("Light", NULL, false)` 上报 `esp.device.lightbulb`；自定义设备则将类型传给 `esp_rmaker_device_create()` | `- type: esp.device.lightbulb` |
| 设备实例名 | 上述调用的第一个参数 `"Light"`；仅在同类型有多台设备时需要 | device 块的 `name:`（可选） |
| 参数名 | 标准参数函数使用的名称，如 `esp_rmaker_intensity_param_create(ESP_RMAKER_DEF_INTENSITY_NAME, ...)` 即为 `"Intensity"`；自定义参数在 `esp_rmaker_param_create("Intensity", ...)` 中命名 | attribute 的 `param: "Intensity"` |
| 参数形态 | 数据类型、读写标志、数值范围、候选值 | `data_type`、`properties`、`bounds`、`options`；写明时必须与固件一致 |

参数形态字段可采用简化写法。attribute 中描述参数形态的六个字段（`type`、`data_type`、`ui_type`、`properties`、`bounds`、`options`）未填写时，按固件实际上报的值生效；**一旦填写，必须与固件一致，不一致时该实体不会生成。** 因此编写初期可仅填写 `param`，其余六项留空，以减少两端不一致的风险。此规则不适用于其他字段：`platform`、`name`、`key`、`param` 为必填；`optional` 未填写默认为 `false`；`scale`、`map`
未填写表示不进行数值转换；实体的 `device_class` 未填写表示不设置。实体自身的字段中只有 `unit` 例外：固件为该参数上报了单位时（ESP RainMaker Neo），写出的
`unit` 必须与之一致，见 [entity 块](device_profiles_in_detail_zh.md#entity-块)。

`Name` 参数无需映射为实体，集成使用该参数作为设备名称。

## 完整示例

本例为一台灯具：固件仅上报 `Power`（开关量）与 `Intensity`（0–100 的可读写整数），型号为 `L3`。目标配置为一个 light 实体（含开关）与一个
number 实体（滑块）。

固件侧代码（节选，仅保留与 profile 相关的部分）：

```c
/* 型号，须在 esp_rmaker_start() 之前设置 */
esp_rmaker_node_add_model(node, "L3");

/* 标准灯泡设备，写法与 RainMaker led_light 示例相同：
 * Name 与 Power 由设备自带，名称使用默认值 */
light_device = esp_rmaker_lightbulb_device_create("Light", NULL, false);

/* 标准参数：函数已包含类型与 0–100 范围，
 * ESP_RMAKER_DEF_INTENSITY_NAME 即 "Intensity"。自定义参数使用
 * esp_rmaker_param_create()，再按需使用 esp_rmaker_param_add_bounds() /
 * esp_rmaker_param_add_ui_type() 补充。 */
esp_rmaker_device_add_param(light_device,
        esp_rmaker_intensity_param_create(ESP_RMAKER_DEF_INTENSITY_NAME, 50));

esp_rmaker_node_add_device(node, light_device);
```

对应的 profile 如下，是一份完整可用的文件：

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

顶层字段说明：

- `vendor` / `product` 是标识，只能使用小写字母、数字、`_`、`-`、`.`，发布后不得修改。显示名称写在 label 中，不要写入标识。
- `vendor_label` / `product_label` 是默认显示名称，可使用任意语言（中文厂商可以直接使用中文）；`*_labels` 是按语言提供的译名，键必须是 Home Assistant
  的语言代码（如 `en`、`zh-Hans`、`zh-Hant`）。四个 label 均为可选，不写时显示标识本身，但正式产品建议填写。
- `model` 必填，须与固件上报的型号逐字节一致。乐鑫内置文件写的是 `"*"`，用于参考固件；您自己的产品应填写自己的型号，不要写 `"*"`。

在 Home Assistant 中添加该设备并选择 `acme/bulb` 后，本文件将生成两个实体：灯实体（开关）与 Light Intensity（滑块）；固件启用的公共服务另有各自的实体，如 Reboot。固件上报的其他参数如未在
profile 中声明，对应实体不会生成，且不产生错误提示。

## 编写步骤

实际产品通常包含多个参数与多种设备类型，应以乐鑫内置定义为基础复制并修改，步骤如下：

1. **复制现有定义。** 节点上报的每种设备类型，在 profile 仓库的
   [`vendors/espressif/classic/`](https://github.com/espressif/esp-weaver-profiles/tree/main/vendors/espressif/classic) 下均有一份以类型命名的文件（`lightbulb.yaml`、`switch.yaml` 等）；ESP RainMaker Neo 固件对部分参数的上报不同，应使用 `vendors/espressif/neo/` 下的同名文件。将该文件的整个
   `- type: ...` 块复制到本文件的 `devices:` 下，每种类型复制一块。某类型无现成文件时，应以结构最接近的定义为基础进行修改。
2. **对照固件调整。** 使 `type` 与固件上报的设备类型一致、每个 `param`
   与固件参数名一致，再按需增删实体与 attribute。复制得到的块必须整块保留：仅声明新增实体时，原有实体将全部缺失。
3. **部署并选择。** 将文件放入配置目录下的 `esp_weaver/` 文件夹（见[部署与联调](#部署与联调)），在添加设备时于列表中选择该产品。

参数名应优先采用 RainMaker 规范定义的名称。采用自定义参数名时，ESP RainMaker
Apps 与乐鑫内置 profile 均无法识别，该设备在任何环境中都只能依赖自定义
profile。

## 参数与实体类型的对应

增加自定义参数时，应根据参数的可读性、可写性与值类型，参照下表选择实体类型：

| 参数形态 | platform | attribute | 备注 |
|----------|----------|-----------|------|
| 可读写的开关量，用作开关 | `switch` | `state` | 灯的开关属于灯实体，使用 `light` 的 `state` |
| 只读的开关量（门磁、人体感应） | `binary_sensor` | `state` | 使用 `device_class` 说明其检测对象 |
| 只读的数值或状态文字（温度、电量、当前模式） | `sensor` | `state` | 数值使用 `device_class`、`unit`；文字使用 `device_class: enum` |
| 可读写的数值（阈值、延时、强度） | `number` | `value` | 使用 `bounds` 指定范围和步进 |
| 可读写，只能从若干固定值中选择 | `select` | `state` | 候选值写入 `options`，或不写而使用固件上报的候选值 |
| 可读写的自由文本（时区、名称） | `text` | `value` | |
| 触发一次的瞬时动作（重启、复位） | `button` | `press` | |

灯具、空调、窗帘等完整设备类型应直接复用内置定义块，不应按上表逐项拼装。此类设备的 attribute 名（如灯具的 `brightness`、`hue`）已由规范固定，复用内置定义可避免遗漏或误写。

attribute 名（`state`、`value`、`press`）是 profile 内部的名称，必须使用上表中的名称；`param` 之后填写的才是固件的参数名，二者不可混淆。

仅部分型号具有的参数应标记 `optional: true`；没有该参数的型号将跳过该属性，实体的其余部分照常创建。未标记时，缺少一个参数会导致整个实体不创建。

## 部署与联调

文件放在配置目录下的 `esp_weaver/` 文件夹，即 Samba 中的
`\\homeassistant\config\esp_weaver\`。文件名和子目录名不参与判断，文件列在哪个厂商下由其声明的 `vendor` 决定。只有同一产品要为 ESP RainMaker 设备和 ESP RainMaker Neo 设备各提供一份文件时才需要区分目录，分别放在 `esp_weaver/<厂商>/classic/` 和 `esp_weaver/<厂商>/neo/` 下，见详细说明的[放入目录](device_profiles_in_detail_zh.md#放入目录)。三种放入方式等效：直接复制文件、在**添加集成** 第一步上传、向 `esp_weaver.reload` 传入 `url` 下载。访问配置目录的方法见详细说明的[各平台访问配置目录的方式](device_profiles_in_detail_zh.md#各平台访问配置目录的方式)。

部署完成后，profile 仅进入可选产品列表，尚未应用于设备。首次联调应按以下顺序进行：

1. **添加设备**：依次选择厂商、产品与设备，并输入 ESP RainMaker Apps 节点详情页显示的 PoP。
2. **打开调试日志，查看添加完成时写入日志的内容**：日志列明已生成的实体数量、未生成的实体，以及 profile 未声明的设备类型，是首要的核对依据。
3. **实体与预期不一致时，先下载诊断信息**：在设备页选择**下载诊断信息**，查看其中的 `profiles.reported`，即设备实际上报的设备类型与全部参数名。将该内容与 profile、固件代码三方对照，可定位不一致之处。
4. **修改文件后不会自动生效**：设备始终按添加时确认的 profile 内容生成实体。应在 **设置** → **系统** → **修复** 中确认「有可用的产品更新」修复项，设备将按新内容重建实体；也可对单台设备打开其**配置**对话框、重新选择产品，效果相同。
5. 重复第 2 步核对，直至生成的实体与预期一致。

profile 文件本身存在错误（YAML 语法或字段不合法）时，不会导致集成异常终止；该文件将被拒绝，并以修复提示形式报告错误位置。文件须采用
UTF-8 编码。

## 常见问题

| 现象 | 原因 |
|------|------|
| 实体未生成，且无任何错误提示 | `param` 与固件上报的参数名不完全一致（含大小写）。应核对诊断信息中的 `profiles.reported` |
| 实体未生成，日志中有包含 `the profile and the device disagree` 的错误记录 | 写出的 `type`、`data_type`、`ui_type`、`properties`、`bounds`、`options` 或 `unit` 与固件上报不一致。改正或删去该字段 |
| 设备未出现在可选列表中 | 固件广播的 `model` 与 profile 中的不一致（未设置时广播的是工程名），设备不会列出。不带 `model` TXT 记录的固件则列为「其他设备」 |
| 修改文件后设备无变化 | 尚未在「修复」中确认更新，或未在**配置**对话框中重新选择产品 |
| 仅声明新增实体后，原有实体全部缺失 | 设备仅按所绑定的这一份 profile 解析，未声明的内容不会从其他文件补齐 |
| 修改显示名后实体 ID 变更、历史数据丢失 | 误改了 `key`。显示名应通过 `name` 修改，`key` 不得变更 |

## 后续步骤

- **面向全部用户发布**：将 profile 以 PR 形式提交至
  [`espressif/esp-weaver-profiles`](https://github.com/espressif/esp-weaver-profiles)，用于 ESP RainMaker 设备的文件路径为 `vendors/<厂商>/classic/<产品>.yaml`，用于 ESP RainMaker Neo 设备的为 `vendors/<厂商>/neo/<产品>.yaml`；两种设备都支持的产品在两个目录下各放一份。提交与评审要求见该仓库 README。
- **查询各字段的全部取值**：见[字段参考](device_profiles_in_detail_zh.md#字段参考)。
- **查阅集成的完整处理方式**：见[设备 Profile 详细说明](device_profiles_in_detail_zh.md)，包括列表汇总规则、改动生效方式与按现象排查。
