# vehiclecad-v5-task-authoring

VehicleCAD-Bench V5 新人出题标准 Skill，版本 `1.0.0`。它把四件套交付、六步 SOP、T1–T4 边界、H0–H5 和 RL1–RL6 放进同一目录，并附带纯 Python 标准库脚手架与离线体检工具。

## 1 分钟安装

**运行要求：Python 3.10+。检查和初始化不需要 pip、不需要 build123d、不需要 OCCT，不联网。** 只有实际执行或调试模型几何时才另建 CAD 环境并安装 `build123d==0.13.0`。

把整个 `vehiclecad-v5-task-authoring/` 目录复制到 Agent 的技能目录，保持 `SKILL.md` 位于该目录根部：

```text
<skills-root>/vehiclecad-v5-task-authoring/
├── SKILL.md
├── README.md
├── references/
├── templates/
└── scripts/
```

- **Antigravity / 通用 `.agents` 布局**：复制到项目 `.agents/skills/vehiclecad-v5-task-authoring/`（或该环境配置的用户级 skills 根目录），重新加载 Agent。
- **Claude Code**：复制到项目 `.claude/skills/vehiclecad-v5-task-authoring/`；如团队统一由 `.agents/skills/` 提供技能，也可按其部署约定放在那里，但须确认当前客户端确实扫描该目录。
- **Codex**：复制到 `.agents/skills/vehiclecad-v5-task-authoring/`，重新启动会话后按技能名使用。

无需编译或安装本 Skill 本身。打包时保留完整相对结构；模板和脚本不要拆开分发。

## 立即自证

在本目录执行：

```bash
python scripts/validate_v5_task_package.py --self-test
```

自测在系统临时目录生成合法合成结构，并验证泄题、断锚、非法 AST、近似重复正控、坏 JSON 等坏包确实失败。`--json` 可让 CI 读取结果：

```bash
python scripts/validate_v5_task_package.py --self-test --json
```

## 生成一个新题骨架

```bash
# T1/T2/T4：单 Solid 接口
python scripts/init_v5_task.py \
  --task-id V5_T1_L2_DEMO \
  --family T1 --tier L2 --track main --out-dir ./tasks

# T3：自动加入两份公开父件，答案与正控返回双件字典
python scripts/init_v5_task.py \
  --task-id V5_T3_L3_DEMO \
  --family T3 --tier L3 --track main --out-dir ./tasks

# 只有 T4 可选 advanced_hpdc
python scripts/init_v5_task.py \
  --task-id V5_T4_L3_HPDC_DEMO \
  --family T4 --tier L3 --track advanced_hpdc --out-dir ./tasks
```

`--out-dir` 是父目录，工具在其下创建 `--task-id` 同名新目录。它默认**拒绝覆盖已有目录**；只有确知目标是自己生成的骨架时才使用 `--force` 覆盖骨架文件，且不会删除额外资产。

骨架包含：`public/task.md`、公开 ECO JSON、（T3）双父件、`private/contract.json`、两个 `witness`、`negative/` 六个反例演示脚本及 `manifest.json`。`TASK_ID` 只支持字母、数字、下划线、连字符，防止路径逃逸。

> **骨架不是可入库真题。** 合同初始 `authoring_status: scaffold`，体检会给醒目提醒。必须补齐真实几何资产，替换示例正控，校准全部物理区间，制作可归因的单缺陷反例，并跑真实 Harness 后才将其改为 `ready`。脚本不会自动把这个状态改成 ready。

## 交卷体检

```bash
python scripts/validate_v5_task_package.py ./tasks/V5_T1_L2_DEMO
python scripts/validate_v5_task_package.py ./tasks/V5_T1_L2_DEMO --json
```

人类可读输出包括 `PASS / WARN / FAIL / INFO`；`--json` 输出机器可读的 `ok`、`errors`、`warnings`、`checks`。退出码 `0` 表示静态检查通过，`1` 表示存在错误，`2` 表示命令参数错误。

检查范围：

1. 四件套与至少 4 个反例；少于建议的 6 个会警告；
2. 公开文本的评分/通过/阈值/私有词、疑似派生坐标公式和草稿残留；
3. 合同必填字段、题族/分轨、difficulty、单位/数值区间、H0–H5、物理尺度；
4. `nominal / single_change / joint_duty` 三种 ECO 状态、参数一致性及实际变更；
5. `task.md#REQ-01` 形式的公开锚点实际存在且不可越出 `public/`；
6. witness、T3 及公开 `parent*.py` 的数据类接口、返回注解、禁止调用、非 ECO 标量上限和坐标表初筛；
7. 双 witness 的 AST 结构指纹初筛，拦截只改名称/常量/注释的伪异构。

**边界**：它不会执行答案，不会打开 STEP，不会做水密、距离、ECO 几何或 FEA 计算，不会提供运行时沙箱，也不会证明每个反例已被裁判抓住。离线 PASS 不能替代 H0–H5 报告。公开题面人工盲解、双正控物理验证、隐藏状态实际运行和导出资产清洗仍是作者职责。

## 包内文件

| 文件 | 用途 |
|---|---|
| [SKILL.md](SKILL.md) | 新人速览、6 步 SOP、题型/Harness/难度速查和红线 |
| [references/v5_alignment_guide.md](references/v5_alignment_guide.md) | 双车 364/204 底座、完整题族样例及 Harness 背景 |
| [references/redlines_and_anti_cheat.md](references/redlines_and_anti_cheat.md) | RL1–RL6、双正控和六类反例、三轴评分细则 |
| [templates/public_task_template.md](templates/public_task_template.md) | 哪些该公开、哪些严禁泄题 |
| [templates/private_contract_template.json](templates/private_contract_template.json) | 单件合同示例 |
| [templates/private_contract.schema.json](templates/private_contract.schema.json) | 标准 JSON Schema，供编辑器与下游工具使用 |
| [templates/answer_single_template.py](templates/answer_single_template.py) | 原生 build123d 单件接口样例 |
| [templates/answer_multipart_template.py](templates/answer_multipart_template.py) | 原生 build123d 双件字典接口样例 |
| [scripts/init_v5_task.py](scripts/init_v5_task.py) | 纯标准库四件套脚手架生成器 |
| [scripts/validate_v5_task_package.py](scripts/validate_v5_task_package.py) | 纯标准库静态检查和端到端自测 |

## 推荐工作流

先读 [`SKILL.md`](SKILL.md) 的 3 分钟速览，再查题型表；填写 public 与合同前读 [`references/v5_alignment_guide.md`](references/v5_alignment_guide.md)，写正控/反例时读 [`references/redlines_and_anti_cheat.md`](references/redlines_and_anti_cheat.md)。完成后依次执行本包自测、目标题静态体检、真实 H0–H5 Harness 回归，保留报告后交付整个题目录。
