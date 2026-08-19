# GenICam 功能能力位检查规则

## 适用场景

当用户询问相机是否支持某个功能，或要求探索、启用、配置 HDR、多曝光、LUT、Shading、Stitch、触发、IO、TDI、线频、图像拼接等 GenICam 功能时，必须先做能力与可用性判断。

## 核心原则

- 不要仅凭 XML 中存在某个节点就判断设备支持该功能。
- 不要仅凭功能分类存在就判断功能可用，例如 `ShadingCorrection`、`StitchCorrection`、`MultiExposureControl` 分类存在，不代表当前设备或当前模式可用。
- 优先使用 `describe_feature(node_name)` 判断最终访问状态。
- 只有 `read_only`、`read_write`、`write_only` 等可访问状态才能作为功能可用或部分可用的依据。
- 如果返回 `not_implemented` 或 `not_available`，应判断为当前设备、固件或当前模式下不可用，并进一步查询 XML 中的 `pIsImplemented`、`pIsAvailable`、`pIsLocked` 条件。
- 对算法类能力，`AlgorithmAbility` 是 32 字节原始能力掩码；没有厂商能力位定义表时，不要猜测每一位含义。

## 推荐检查顺序

1. 使用 `describe_feature(功能节点)` 查询节点类型、访问权限、可读写状态。
2. 如果功能节点不可用，导出或读取 GenICam XML，查找该节点的：
   - `pIsImplemented`
   - `pIsAvailable`
   - `pIsLocked`
   - 对应的 `*_Inq`、`*_Ava`、`*_Reg`、`*_RegAddr`
3. 对 `*_Inq` 或 `*_Ava` 节点，继续追踪其底层 `StructEntry`、`IntSwissKnife`、`MaskedIntReg` 或寄存器来源。
4. 对最终结论要区分：
   - 节点存在
   - 设备能力支持
   - 当前模式可用
   - 当前可读
   - 当前可写
5. 涉及写入、保存、复位、校正生成、固件升级等动作前，必须先向用户说明风险并获得明确指令。

## 当前 XoF 相机已知示例

以下结论来自设备 `MV-CL16K5-55F2M` 的实际 GenICam 查询：

- `HDREnable`: `not_implemented`，当前不可用。
- `SeqExpEnable`: `read_write`，序列曝光可用。
- `ImageStitchingEnable`: `not_implemented`，当前不可用。
- `LUTEnable`: `read_write`，LUT 可用。
- `ShadingEnable`: `not_implemented`，当前不可用。
- `StitchMode`: `not_implemented`，当前不可用。
- `AcquisitionLineRate`: `read_write`，线频控制可用。
- `TDIMode`: `read_write`，TDI 模式可用。

## 回答要求
- 不要把“节点存在”描述成“功能支持”。
- 如果只能确认节点存在但无法确认能力位含义，要明确说“需要厂商能力位定义表才能准确解码”。