# ESP-Weaver：产品 Profile 与固件映射

[English](esp_weaver_product_profile_and_firmware_mapping.md)

[ESP-Weaver](https://github.com/espressif/esp_weaver) 把 ESP RainMaker 设备接入 Home Assistant 时，不读取固件源码，也不从参数类型推断用途；设备在 Home Assistant 中呈现为哪些实体、每个实体的属性对应固件的哪个参数，完全由一份 YAML 文件——**产品 profile**（即界面中的「产品配置文件」）——规定。固件写什么，profile 就必须写什么；二者不一致时，实体不会出现。

本文面向方案商和品牌的固件工程师，目标是建立一个清晰的模型：固件、设备上报的节点配置和 profile 三者之间的关系，以及 profile 中哪些字段需要与固件核对、哪些不需要。文中用 esp-rainmaker 的 [`led_light`](https://github.com/espressif/esp-rainmaker/tree/master/examples/led_light) 示例和乐鑫内置的 Lightbulb profile 完整演示一遍——评估中心为该示例提供预编译固件，无需修改代码即可在自己的 Home Assistant 中看到对应关系。正文以 ESP RainMaker 固件为例，ESP RainMaker Neo 固件的不同之处见[ESP RainMaker Neo 固件](#esp-rainmaker-neo-固件)一节。本文不是字段手册；每个字段的取值、必填与否和写错的后果，官方文档已有完整说明，分工如下：

- [《开发产品 Profile：从固件到 Home Assistant》](developing_a_product_profile_zh.md)——编写第一份 profile 时阅读：固件侧核查清单、完整示例、编写步骤、联调与常见问题。
- [《设备 Profile 详细说明》](device_profiles_in_detail_zh.md)——查阅某个字段的写法、改动如何生效、实体未出现时如何排查时阅读，尤其是其中的[字段参考](device_profiles_in_detail_zh.md#字段参考)。
- [《产品 Profile 文件格式》](https://github.com/espressif/esp-weaver-profiles/blob/main/docs/profile_format_zh.md)——提交到公共仓库前阅读：顶级字段规范、ID 与显示名规则、索引与 CI 校验。

设备接入 Home Assistant 的操作步骤见[《ESP-Weaver 用户指南：将 RainMaker 设备接入 Home Assistant》](esp_weaver_user_guide_zh.md)。

## 固件、节点配置与 profile

固件启动后，RainMaker 把节点上的设备、参数和服务整理成一份 JSON **节点配置**（下文称 `config`），经本地控制通道原样交给 ESP-Weaver。ESP-Weaver 核对的就是这份 `config` 与 profile，而不是源码。这一点决定了如何理解 profile：代码中显式写的、标准设备和参数函数内部隐式添加的、未写时取的默认值，最终都体现在 `config` 中；profile 是对 `config` 的 Home Assistant 侧描述。固件与 profile 不一致时，查看 `config` 最为直接。

![固件代码、节点配置与产品 profile 的对照：设备类型、参数名、型号](figures/esp-weaver-profile-firmware-mapping-zh.png)

三者之间必须一致的只有三处——设备类型、参数名、型号——分别决定创建哪些实体、每个属性对应哪个参数、设备是否属于该产品：

| 固件代码 | 在 `config` 中的体现 | profile 中的字段 | 一致性要求 |
|---|---|---|---|
| `esp_rmaker_device_create(name, type, …)` 或 `esp_rmaker_lightbulb_device_create(…)` 等标准设备函数 | `devices[].type`（如 `esp.device.lightbulb`） | `devices[].type` | 字符串相同 |
| `esp_rmaker_param_create(name, type, …)` 或 `esp_rmaker_brightness_param_create(name, …)` 等标准参数函数的 **`name`** | `devices[].params[].name`（如 `Brightness`） | `entities[].attributes.<属性>.param` | 按 `name` 精确匹配，不按 `type` 推断 |
| `esp_rmaker_node_add_model(node, model)` | `info.model`，带 `model` TXT 记录的固件同时在 mDNS 中广播 | `model` | 逐字节相同；只对在 mDNS 中广播了型号的设备核对 |

两点容易误解：RainMaker 标准化的是参数的 `type`（`esp.param.brightness`），而 ESP-Weaver 匹配的是参数的 `name`（`Brightness`），固件把 `Brightness` 改名为 `Level` 时，profile 必须同步修改；未调用 `esp_rmaker_node_add_model` 时，`model` 取固件工程名，乐鑫内置 profile 写的 `"*"` 是普通字符串而非通配符，只对应型号恰好为 `*` 的设备。此外固件需要启用 RainMaker 本地控制（`CONFIG_ESP_RMAKER_LOCAL_CTRL_AUTO_ENABLE`），ESP-Weaver 才能在局域网内发现设备；本地控制的配置与安全等级见 [ESP RainMaker 本地控制使用指南](https://docs.rainmaker.espressif.com/zh-Hans/docs/dev/firmware/fw_usage_guides/local-control-usage)。

## 以 led_light 为例

**固件侧。** `led_light` 示例的 `app_main.c` 中，与 profile 相关的只有下面几行：

`examples/led_light/main/app_main.c`（节选）：

```c
esp_rmaker_node_t *node = esp_rmaker_node_init(&rainmaker_cfg, "ESP RainMaker Device", "Lightbulb");

light_device = esp_rmaker_lightbulb_device_create("Light", NULL, DEFAULT_POWER);
esp_rmaker_device_add_param(light_device, esp_rmaker_brightness_param_create(ESP_RMAKER_DEF_BRIGHTNESS_NAME, DEFAULT_BRIGHTNESS));
esp_rmaker_device_add_param(light_device, esp_rmaker_hue_param_create(ESP_RMAKER_DEF_HUE_NAME, DEFAULT_HUE));
esp_rmaker_device_add_param(light_device, esp_rmaker_saturation_param_create(ESP_RMAKER_DEF_SATURATION_NAME, DEFAULT_SATURATION));
esp_rmaker_node_add_device(node, light_device);
```

`esp_rmaker_lightbulb_device_create()` 创建类型为 `esp.device.lightbulb` 的设备，并自动加入 `Name` 与 `Power` 两个参数；`esp_rmaker_brightness_param_create()` 等标准参数函数内部已设置读写标志、界面类型和取值范围；`ESP_RMAKER_DEF_BRIGHTNESS_NAME` 等宏的值为 `Brightness`、`Hue`、`Saturation`。代码没有调用 `esp_rmaker_node_add_model`。

**节点配置。** 这台设备上报的 `config` 中与 profile 相关的部分为：

```json
{
  "info": { "name": "ESP RainMaker Device", "fw_version": "1.0", "type": "Lightbulb", "model": "led_light" },
  "devices": [{
    "name": "Light",
    "type": "esp.device.lightbulb",
    "primary": "Power",
    "params": [
      { "name": "Name",       "type": "esp.param.name",       "data_type": "string", "properties": ["read", "write"] },
      { "name": "Power",      "type": "esp.param.power",      "data_type": "bool",   "properties": ["read", "write"], "ui_type": "esp.ui.toggle" },
      { "name": "Brightness", "type": "esp.param.brightness", "data_type": "int",    "properties": ["read", "write"], "bounds": { "min": 0, "max": 100, "step": 1 }, "ui_type": "esp.ui.slider" },
      { "name": "Hue",        "type": "esp.param.hue",        "data_type": "int",    "properties": ["read", "write"], "bounds": { "min": 0, "max": 360, "step": 1 }, "ui_type": "esp.ui.hue-slider" },
      { "name": "Saturation", "type": "esp.param.saturation", "data_type": "int",    "properties": ["read", "write"], "bounds": { "min": 0, "max": 100, "step": 1 }, "ui_type": "esp.ui.slider" }
    ]
  }]
}
```

代码中未写的 `Name`、`Power`、`ui_type`、`bounds` 和默认型号 `led_light` 都在这里。`config` 中还有 `services` 一段，列出时间、系统、本地控制等标准服务，与产品 profile 无关，此处略去。

**profile 侧。** 乐鑫内置的 Lightbulb profile 节选如下，注释标出每个字段与固件的关系（三类的含义见下一节）。`Power` 是必需参数，亮度、色相、饱和度、色温和灯光模式都标为 `optional: true`，所以单色灯、调光灯和彩灯共用这一份 profile；`led_light` 没有色温和灯光模式，对应属性被跳过，不影响实体创建：

profile 仓库中的 `vendors/espressif/classic/lightbulb.yaml`（节选）：

```yaml
version: 1                          # HA 侧：格式版本
vendor: espressif                   # HA 侧：厂商 ID
vendor_label: "Espressif"           # HA 侧：厂商显示名
product: lightbulb                  # HA 侧：产品 ID
product_label: "Lightbulb"          # HA 侧：产品显示名
model: "*"                          # 匹配：设备的型号

devices:
  - type: esp.device.lightbulb      # 匹配：config 的 devices[].type
    entities:
      - platform: light             # HA 侧：Home Assistant 平台
        name: "Lightbulb"           # HA 侧：实体名称
        key: lightbulb              # HA 侧：实体的稳定标识
        attributes:
          state:
            param: "Power"                  # 匹配：config 的 params[].name
            type: esp.param.power           # 校验：与 config 相同才生效
            data_type: bool                 # 校验
            ui_type: esp.ui.toggle          # 校验
            properties: [read, write]       # 校验
          brightness:
            param: "Brightness"             # 匹配
            type: esp.param.brightness      # 校验
            data_type: int                  # 校验
            ui_type: esp.ui.slider          # 校验
            properties: [read, write]       # 校验
            optional: true                  # HA 侧：设备缺此参数时仍创建实体
            bounds: { min: 0, max: 100, step: 1 }   # 校验
            scale: { to: [0, 255] }         # HA 侧：换算到 Home Assistant 的亮度范围
          # hue、saturation、color_temp_kelvin、color_mode：结构同 brightness，均为 optional
```

**型号。** 对照上面两段会发现一处不同：`config` 中的型号是 `led_light`，profile 中是 `*`。这台设备仍然能用这份 profile，是因为型号只对在 mDNS 中广播了型号的设备核对：

- 固件不带 `model` TXT 记录时（评估中心的预编译固件即是如此），设备不广播型号，在添加向导中以 **其他设备** 列出，添加时不核对型号，`info.model` 的值不产生影响。
- 固件带 `model` TXT 记录时，没有设置型号的设备广播的是工程名 `led_light`，与 `*` 不同，不会列在内置产品下。此时在 `esp_rmaker_node_init()` 之后加一行 `esp_rmaker_node_add_model(node, "*");`，设备就以 `灯泡-*-1` 列出，连接后再用 `info.model` 核对一次。

**结果。** 添加后，Home Assistant 中出现一个 `light` 实体：开关对应 `Power`，亮度对应 `Brightness`（0–100 换算为 0–255），色相与饱和度对应 `Hue`、`Saturation`。设备上另有几个按钮和时区实体，它们来自集成内置的**服务层**（`service_layer.yaml`），对应 `esp.service.system`、`esp.service.time` 等 RainMaker 标准服务，对所有产品生效，产品 profile 不需要、也不应该重复声明。

## profile 字段的三种类别

按与固件的关系，profile 中的字段分为三类，即上面注释中的标签：

| 类别 | 字段 | 与固件的关系 | 处理方式 |
|---|---|---|---|
| **匹配** | `model`、`devices[].type`、`devices[].name`（多实例时）、`attributes.*.param` | 必须与固件一致，每个字段对应固件中的一行代码；不一致时，设备或实体不会出现 | 按固件填写 |
| **校验** | `type`（参数类型）、`data_type`、`ui_type`、`properties`、`bounds`、`options` | 固件设置的内容会在 `config` 中上报（`options` 对应 `config` 的 `valid_strs`）。profile 中不写时直接取固件值；**写明时即为对固件的断言**，解析时逐项与 `config` 比较，任何一项不一致，该实体就不创建并记录日志。ESP RainMaker Neo 固件还会在参数上上报 `unit`；传感器的读数、数值实体的值、温控器和热水器的温度上报了单位时，与实体的 `unit` 核对，不是同一个单位时同样不创建实体 | 或者不写，或者与固件完全一致；自行编写 profile 时建议先只写 `param` |
| **HA 侧** | `version`、`vendor`、`product`、各 `label`、`platform`、`entities[].name`、`key`、`optional`、`scale`、`map`，以及 `unit`、`device_class`、`icon`、`alert`、`threshold` 等实体级字段 | 固件中没有对应项（`unit` 在 ESP RainMaker Neo 上除外，见上一行），只决定设备在 Home Assistant 中如何显示、换算和处理 | 按 Home Assistant 的需要写；`key` 一经发布不要修改 |

简单的判断方法：不在前两行中的字段都属于 HA 侧。每个字段的必填与否、取值范围、简写形式（`state: "Power"` 等价于 `{ param: "Power" }`）和写错的后果，见[《设备 Profile 详细说明》的字段参考](device_profiles_in_detail_zh.md#字段参考)。

## 何时需要自行编写 profile

运行标准 RainMaker 固件、节点上只有一种标准设备类型的设备不需要：添加时选择乐鑫内置产品即可，`led_light` 即是如此。以下三种情形需要为自己的产品写一份：固件声明了非标准的设备类型；在标准设备上增加了规范之外的参数，或修改了标准参数的名称；一个节点上有多种设备类型（内置产品每个只描述一种）。希望产品以自己的品牌和名称出现在产品列表中时，也需要自己的 profile。可按以下三步开始：

1. **固件侧确定三处。** 调用 `esp_rmaker_node_add_model(node, "F1")` 设置明确的型号，确认每个设备的类型和每个参数的 `name`。不带 `model` TXT 记录的固件不在 mDNS 中广播型号，这类设备在添加向导中以 **其他设备** 列出、不核对型号；带这条记录的固件，集成会按型号筛选和核对，所以面向量产的产品请明确设置型号。核对项的完整清单见开发指南的[固件侧核查清单](developing_a_product_profile_zh.md#固件侧核查清单)。
2. **从内置 profile 复制。** 在 profile 仓库的 [`vendors/espressif/classic/`](https://github.com/espressif/esp-weaver-profiles/tree/main/vendors/espressif/classic)（ESP RainMaker Neo 固件为 `vendors/espressif/neo/`）中找到对应设备类型的文件，复制 `devices:` 下的整个 `- type:` 块（节点上每种类型复制一块，整块保留），修改 `vendor`、`product`、`model` 和各 `label`，再按固件调整 `param`，按需增删实体。步骤与注意事项见开发指南的[编写步骤](developing_a_product_profile_zh.md#编写步骤)。
3. **在 Home Assistant 中验证。** 把文件放到配置目录下的 `esp_weaver/` 文件夹，添加设备时选择该产品，然后打开集成的调试日志，在 **设置** → **系统** → **日志** 中查看是否有被跳过的实体和未声明的设备类型（profile 与设备上报不一致而未创建的实体，不打开调试日志也会记为错误）；不一致时在设备页下载诊断信息，其中 `profiles.reported` 是设备实际上报的设备类型与参数名，`profiles.skipped` 列出每个被跳过的实体和原因。联调顺序与常见问题见开发指南的[部署与联调](developing_a_product_profile_zh.md#部署与联调)。验证通过后，按 [`esp-weaver-profiles`](https://github.com/espressif/esp-weaver-profiles) 仓库 README 的 [Submitting](https://github.com/espressif/esp-weaver-profiles/blob/main/README.md#submitting) 一节提交 PR，合并并随 `esp-weaver-profiles` 发布新版本、且集成更新依赖版本后，所有用户即可内置选用该产品（此前也可直接放入 `<配置目录>/esp_weaver/` 使用）。

## ESP RainMaker Neo 固件

上面的对应关系对 [ESP RainMaker Neo](https://github.com/espressif/esp-rainmaker-neo-firmware) 固件同样成立：仍然是设备类型、参数名、型号三处。不同之处如下。

- **SDK 由集成自行判断。** Neo 设备广播的 mDNS 服务是 `_esp_rmaker_ctrl._tcp`，集成据此得知它是 Neo 设备，并按 Neo 的本地控制协议读取 `config`。添加向导中不需要选择 SDK。
- **参数名匹配的是 `id`。** Neo 的 `config` 用 `id` 而不是 `name` 标识设备和参数，集成读取后把 `id` 当作 `name` 使用。因此 profile 中的 `param` 填参数的 `id`，`devices[].name` 填设备的 `id`。
- **校验类字段按 Neo 的上报内容填写。** 两种 SDK 对部分参数的上报不同，例如灯光模式 `Light Mode`：ESP RainMaker Neo 的标准参数上报的取值范围是 1–2；ESP RainMaker 没有对应的标准参数函数，内置的 classic 文件按 0–2（0 表示未知）声明；Neo 固件为参数设置了 `indexed` 标志时，profile 的 `properties` 中也要写 `indexed`。乐鑫内置产品因此有两套文件，`espressif/classic/` 用于 ESP RainMaker 设备，`espressif/neo/` 用于 ESP RainMaker Neo 设备，产品列表中只占一行，绑定哪一份由所选设备决定。
- **自己的产品可以只写一份，也可以各写一份。** 直接放在 `esp_weaver/` 文件夹中的文件对两种 SDK 的设备都适用；两种固件的上报不一致时各写一份，分别放在 `esp_weaver/<vendor>/classic/` 和 `esp_weaver/<vendor>/neo/` 下，两份文件的 `vendor`、`product` 和显示名相同。公共仓库的要求更严格：每份文件都必须放在 `vendors/<vendor>/classic/` 或 `vendors/<vendor>/neo/` 下，两种 SDK 都支持的产品在两个目录下各放一份，内容相同时也是如此。

## 小结

ESP-Weaver 核对的是设备运行时上报的 `config`，不是源码。固件决定三件事——设备类型、参数名、型号——profile 对应写三处：`devices[].type`、`attributes.*.param`、`model`。校验类字段不写时取固件值，写明时必须与固件一致；其余字段只关系到 Home Assistant 侧的呈现。标准固件用内置 profile 即可，自定义设备类型或参数时，从内置文件复制，修改这三处，再放入 `esp_weaver/` 文件夹验证。ESP RainMaker Neo 固件遵循同样的规则，但使用其专用的一套内置文件。

延伸阅读：

- [《开发产品 Profile：从固件到 Home Assistant》](developing_a_product_profile_zh.md)——写第一份 profile 的完整指南
- [《设备 Profile 详细说明》](device_profiles_in_detail_zh.md)——字段参考、改动生效方式与故障排查
- [《产品 Profile 文件格式》](https://github.com/espressif/esp-weaver-profiles/blob/main/docs/profile_format_zh.md)与 [`esp-weaver-profiles`](https://github.com/espressif/esp-weaver-profiles) 仓库 README——格式规范、目录布局、索引与 CI 校验
- 标准设备与参数类型（ESP RainMaker）：[`esp_rmaker_standard_types.h`](https://github.com/espressif/esp-rainmaker/blob/master/components/esp_rainmaker/include/esp_rmaker_standard_types.h)、[`esp_rmaker_standard_params.h`](https://github.com/espressif/esp-rainmaker/blob/master/components/esp_rainmaker/include/esp_rmaker_standard_params.h)
- 标准设备与参数类型（ESP RainMaker Neo）：[`esp_rmaker_standard_types.h`](https://github.com/espressif/esp-rainmaker-neo-firmware/blob/main/components/esp_rmaker_neo/include/esp_rmaker_standard_types.h)、[`esp_rmaker_standard_params.h`](https://github.com/espressif/esp-rainmaker-neo-firmware/blob/main/components/esp_rmaker_neo/include/esp_rmaker_standard_params.h)

问题与反馈请提交到 [ESP-Weaver 问题反馈页面](https://github.com/espressif/esp_weaver/issues)。
