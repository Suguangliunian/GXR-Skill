---
name: vehiclecad-v5-task-authoring
description: 面向 VehicleCAD-Bench V5 出题新人的自包含标准 Skill；用 6 步 SOP 交付 public 考题包、可追溯 contract、双异构 build123d 正控和单缺陷反例，并以零依赖脚本完成初始化、泄题扫描、双向追溯、AST 红线及离线交卷自检。
version: 1.0.0
---

# VehicleCAD-Bench V5 标准出题 Skill

目标不是把静态外壳画得更复杂，而是让 AI 设计出**能装上车、改得动、扛得住力**的车辆结构件。本 Skill 负责出题接口、资产整理、量规追溯和离线静态体检；它**不代替**真实 CAD/CAE Harness 的几何与力学验收。

## 3 分钟新人速览：每题只交 4 样东西

| 套件 | 标准位置 | 你要放什么 | 谁能读 |
|---|---|---|---|
| ① 公开考题包 | `public/` | 题面、全标注工程图或清洗后的 STEP、公开 ECO 范围；T3 加两份可编辑父件 | AI 与作者 |
| ② 验收清单 | `private/contract.json` | 名义/单参/联合 ECO，量规语义、单位、容许区间、物理尺度、H0–H5、公开要求回指 | 独立裁判 |
| ③ 双异构正控 | `private/witness_1/`、`private/witness_2/` | 两份独立思路、构型实质不同的原生 `build123d 0.13.0` 正解 | 独立裁判 |
| ④ 单缺陷反例 | `private/negative/` | **推荐 6 个**、至少 4 个；每个只引入一种可定位缺陷 | 独立裁判 |

模型最终冻结的 `answer.py` 位于题目录根部，由 Harness 自动导出 STEP；STEP 是评测中间产物，不是答案入口。数据单向流动：**只读 public → 冻结提交及哈希 → 名义与隐藏 ECO 再生 → 私有裁判 H0–H5 → 失败归因**。

> 初始化脚本得到的是“四件套结构骨架”，不是可直接入库的真题。占位正控不能证明几何合法；`authoring_status` 保持 `scaffold`，必须完成资产、双正控、反例和真实 Harness 回归后才能改为 `ready`。

## 手把手 6 步出题 SOP

### 第 1 步：选题、定题族与分轨

1. 在 T1/T2/T3/T4 中选一种，不能一道题混多个目标。
2. T1/T2/T3 只走 `main`；T4 可走 `main` 或 `advanced_hpdc`。
3. 复杂压铸筋网、壳体实体化放入 `advanced_hpdc`。`>250` 面是工程预警，不是难度公式；两轨不得混题、混榜。
4. 记录 `lineage_id`，按 24/364 设计谱系去重；排除镜像兄弟件、缓存网格、隐藏实体与 BOM 暗示。
5. 先按 `D_struct / D_tight / D_deriv` 三轴估难度，再标 L1–L4；不要数零件数或面数定难度。

### 第 2 步：准备并清洗 `public/`

从 [`templates/public_task_template.md`](templates/public_task_template.md) 开始，给足合格工程师可解的尺寸、公差、基准、安装职责和公开 ECO 范围，但不给派生坐标方程或构造路线。

- T1：全标注正交视图、剖视图、辅助斜视图；必须有非正交基准/斜孔，禁止欠定自由曲线。
- T2：真实弯曲、非平行邻件与禁入区；用公开几何探测工具量测，不公开贴合面/螺栓派生方程。
- T3：两份对后续 ECN 盲写、实体化的原生父件，标明各自料厚及至少两处**非共享**锁定基准。
- T4：真实包装与避让、材料、最小壁厚、MassCap、非零面积固定/加载区、至少两组非共线载荷；不提示筋位/腹板走线。
- 对开放壳邻件，公开合同必须说明采用 B-Rep 表面最小距离；绝不能拿恒可能为零的穿模体积糊弄。

### 第 3 步：定义强类型接口与合同

从 [`templates/private_contract_template.json`](templates/private_contract_template.json) 和 [`templates/private_contract.schema.json`](templates/private_contract.schema.json) 开始。T1/T2/T4 使用 [`templates/answer_single_template.py`](templates/answer_single_template.py)，T3 使用 [`templates/answer_multipart_template.py`](templates/answer_multipart_template.py)。

```python
@dataclass
class Params:
    some_eco_delta_mm: float = 0.0

def build(params: Params = Params()) -> Solid:
    ...  # T3 返回 dict[str, Solid]
```

合同至少包含：

- `eco_parameters`：唯一参数名、单位、名义值、允许最小/最大值；
- `hidden_states.nominal / single_change / joint_duty`：都显式列出 ECO 值，变更状态必须真的离开名义值；
- 每条 `gauges` 的全字段：`semantic_id`、`metric`、`unit`、`admissible_interval`、`physical_scale`、`harness_layer`、`public_requirement_ref`；
- 回指格式 `task.md#REQ-01`，其中文件确实在 `public/` 内，锚点确实出现在该文件中；一条公开要求可对应多条量规，但每个隐藏量规都必须有公开依据；
- `D_struct / D_tight / D_deriv` 事前评分、`target.part_ids`，T3 必须恰好两个唯一 part ID。

**单位纪律**：一个量规只表达一个物理量，单位、区间与 `physical_scale` 同量纲；不要把长度、面积、应力混成一个指标，也不要造 0/100 门槛。

### 第 4 步：写两份异构正控

- 两份都只用原生 `build123d 0.13.0`，满足强类型 `Params + build(params)`、水密、非空、单连通实体；T3 两件齐全并持久化返回。
- `witness_1` 可走常规桥接/筋板构造，`witness_2` 更换特征组织、截面/过渡和加强策略，但满足同一工程职责。
- 两份正控都必须过名义、单参、联合状态下的全部必测量规，证明不是照唯一外形裁人。
- 仅改注释、变量名、参数默认值或常量不是异构；本 Skill 会做 AST 结构指纹初筛，最终仍由作者说明构型差异并由 Harness 验证。

### 第 5 步：写 4–6 个单缺陷反例

推荐覆盖：实体合法性、基准/净空、贴合/操作空间、锁区或跨件关系、单参 ECO、联合 ECO。一个反例只破坏一个职责，其他条件保持与正控一致；在 manifest 中注明缺陷和预期最早失败层。开放壳反例必须真的检验 B-Rep 最小距离，不得以体积为零宣告合格。

详见 [`references/redlines_and_anti_cheat.md`](references/redlines_and_anti_cheat.md)。

### 第 6 步：跑离线体检，再交真实 Harness

```bash
# 本 Skill 自证，无 OCCT、无外部题库也可运行
python scripts/validate_v5_task_package.py --self-test

# 生成新题；T3 自动带双父件及字典式答案
python scripts/init_v5_task.py --task-id V5_T1_L2_DEMO --family T1 --tier L2 --track main --out-dir ./tasks
python scripts/init_v5_task.py --task-id V5_T3_L3_DEMO --family T3 --tier L3 --track main --out-dir ./tasks

# 结构、泄题、追溯、接口和 AST 静态检查
python scripts/validate_v5_task_package.py ./tasks/V5_T1_L2_DEMO
python scripts/validate_v5_task_package.py ./tasks/V5_T1_L2_DEMO --json
```

离线通过后，仍必须在安装 `build123d==0.13.0` 的环境执行语法外的真实建模，运行 H0–H5、双正控全过、每个反例被其指定检查抓住、隐藏 ECO 全回归。网格/求解异常要显式标“不可评判”，不可静默判过或归因模型失败。

## 4 类题型速查

| 题族 | 公开输入与交付 | L1 入门硬门槛 | L2 → L3 → L4 进阶边界 | 必检接口 |
|---|---|---|---|---|
| `V5_T1` | 多视图/剖视/辅助斜视图 + ECO；单 `Solid` | 全标注水密实体，至少一处斜基准或辅助视图斜孔，单标量 ECO | 局部坐标与不对称暗腔 → 多特征组联动与锁区 → 双斜孔共享基准、第二接口及联合才失败反例 | 通止规、斜孔同轴、暗腔深度/最小壁厚、锁区漂移、有符号端口位移 |
| `V5_T2` | 清洗的弯曲邻件、禁入区、语义接口；单 `Solid` | 真实北汽弯曲/非平面贴合与紧固通道 | 位姿和避让 → 多法兰重布及扳手走廊 → 两非平行曲面、多移动接口及联合净空 | 投影贴合面积/法向、开放壳 B-Rep 最小距离、四圆柱通止规、扳手扫掠、壁厚/包络 |
| `V5_T3` | 两份盲写实体父件 + ECN + 锁区；`dict[str, Solid]` | 两个 part ID 齐全，至少两处非共享锁定互换基准 | 旋转基准下搭接 → 双件焊点/翻边协同 → 双轴联合、同轴及邻件净空 | part ID/重放封印、锁区漂移、双件干涉、搭接面积/间隙、跨件同轴、邻件距离 |
| `V5_T4` | 包装、材料、MassCap、非共线双工况；单 `Solid` | 紧包络、水密单连通、真实承载区；Main 与 HPDC 分轨 | 局部避让 → 质量/刚度/走廊竞争 → 移动走廊与联合 ECO 共同挤压 | 连通/承载面积、最大位移、P99 应力、质量/壁厚、维修走廊、端口活性 |

样题对应的真实件及成熟度见 [`references/v5_alignment_guide.md`](references/v5_alignment_guide.md)；原五张设计卡仍是黄灯，不得把“有卡”写成“可运行成题”。

## H0–H5 对齐：留证，不做拍脑袋加权

| 层 | 通过含义 | 典型证据 |
|---|---|---|
| H0 | 原生接口可运行，无现成模型导入/参数走私 | AST、执行日志、提交哈希 |
| H1 | 水密、非空、单连通；T3 两件齐全 | 实体拓扑与 part ID 报告 |
| H2 | 基准、锁区、包络、净空满足 | 基准漂移、B-Rep 最小距离 |
| H3 | 贴合、通止、操作走廊、双件关系满足 | 投影接触、通止规、扫掠/同轴报告 |
| H4 | 单参和联合 ECO 仍满足，非编辑区未漂移 | 全状态重生成和有符号运动记录 |
| H5 | 多工况 CAE、质量、壁厚与走廊达标 | 最大位移、P99、质量、端口响应 |

**主榜只认严格 `pass@1`**：一次提交通过全部必测状态及工程要求。H0–H5 用于定位最早失败层、保留进展证据；未跑工况留在分母里，不得靠漏测造“零违约”。不混成跨题 0–100 加权分；失败按同量纲物理违约报告。T1/T3 等达标题接受并列异构解；只有合同明确优化目标时才比较 Pareto 前沿。

## 事前难度 3 轴

| 轴 | 1 | 2 | 3 | 4 |
|---|---|---|---|---|
| `D_struct` | 单特征/局部变化 | 多特征组联动 | 双父件、多锁区或多接口重分配 | 多轴联合、跨件强耦合 |
| `D_tight` | 包络宽、约束少 | 明确净空/质量限制 | 多约束竞争、移动走廊 | 多工况与联合变更共同压紧 |
| `D_deriv` | 有直接标注和一处斜基准 | 局部坐标变换/暗腔 | 弯曲非平行界面/跨件隐式接口 | 多视图、多接口与联合推导 |

三轴各取 1–4 的整数，按 **1:1:1** 事前相加描述相对难度；总分范围 3–12，不是 0–100 成绩，也不拟合模型得分。历史相关性仅是回顾性证据，不是新题通过率保证。

## 血泪避坑与 6 条红线（交卷前逐条念）

1. **RL1 反欠定、双向可追溯**：不拿稀疏切片/不可标注自由曲线让人猜；每条隐藏量规都要回指公开要求，公开信息必须足够。
2. **RL2 反构念漂移**：不塞电热桥、开路诊断等外挂学科；不用 FreeCAD 耦合裁判或静态 STEP 编辑代替真参数化。
3. **RL3 反泄方程与参数走私**：公开题面不派生坐标、不剧透筋位；答案禁 `import_step`、裸 `OCP`、`.wrapped`、文件 I/O、硬编码坐标表；`Params` 非 ECO 标量不可超过 24 个，且 `private/` 物理不挂载给模型。
4. **RL4 反资产和谱系泄漏**：删除缓存 mesh、缩略图、隐藏 body、BOM 暗示和镜像兄弟件；按谱系去重；Main/HPDC 不混题。
5. **RL5 反代理体与开放壳盲区**：开放壳不能只用实体交叠体积，必须 B-Rep 最小距离；贴合面积对面分割不敏感，扳手扫掠和有符号端口运动要真实；禁止空变体字典。
6. **RL6 三权分离、无静默放水**：公开自检回执 `<1536 B`，不出现分数、通过、阈值或私有规则文字；候选零厚度壳不进实体 FEA；测量/求解异常显式失败或不可评判；不能事后删除模型已解出的 L4 题。

补充：**不能拿唯一 CD 外形一刀切**；双异构正控、单缺陷反例、隐藏单参/联合 ECO 才是裁判体检三件套。

## 包内导航与责任边界

- 新人完整背景与双车 364/204 底座：[`references/v5_alignment_guide.md`](references/v5_alignment_guide.md)
- 红线、反作弊、正反例及难度细则：[`references/redlines_and_anti_cheat.md`](references/redlines_and_anti_cheat.md)
- 安装、命令及交付声明：[`README.md`](README.md)
- 零依赖初始化：[`scripts/init_v5_task.py`](scripts/init_v5_task.py)
- 零依赖静态体检与自测：[`scripts/validate_v5_task_package.py`](scripts/validate_v5_task_package.py)

作者负责题目、公开资产、合同、正反例及谱系清洗；JudgeMentor 负责评分方程、求解器、网格、超时及不可评判桶；Harness 负责沙箱运行与权限隔离。不要在合同中规定求解器选型、网格单元类型或 wall-clock 超时。Windows 本地隔离只算开发阶段，正式物理气隙仍需 Linux `bwrap`/`docker` 独立实测。
