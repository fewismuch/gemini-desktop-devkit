# Gemini Desktop DevKit (`gemini-desktop-devkit`)

面向 **macOS Google `Gemini.app`（Task 模式）** 的通用化极速开发、6 大架构防漏契约、渐进式文件操作、多智能体蜂群与 **CUA/纯手工双通道装配**独立工具包。

> **当前版本：`v1.6.0`（2026-12-16）**｜详见 [版本演进与优化记录 (`CHANGELOG.md`)](CHANGELOG.md)  
> 完全剥离特定业务硬编码，可一键复制到任意 Python / TypeScript / Go / Rust / Monorepo 代码仓库中使用；内置 **13 大通用全局 Skill（7 大核心研发技能支持单命令直调 `design-bundle` / `verify --strict-lines --with-seams --compact` / `review-pack` 与 S/M/L 快速通道分级）**、**异步 9 工具全免弹窗 `dev-turbo` MCP**，并提供 `init-config` 与 `sync-local-skills` 跨工具技能同步。

---

## 核心能力一览

| 维度 | 包含组件 | 解决的痛点 |
| :--- | :--- | :--- |
| **本地极速引擎 + 9 工具零弹窗 MCP** | `engine/dev_turbo.py`、`audit_engine.py`、`patch_engine.py`、`swarm_ctl.py`、`dev_turbo_mcp.py` | 单轮 `<0.5s` 设计/审计探针（含 3 跳拓扑 + Python AST/大位集循环 + Three.js 3D 材质/剖切着色器雷达）、`trace --callers-only` 全调用方扫描、`debt` 技术债账本、`check-docs` 文档路径真实性校验，以及 `hooks.gate_cmds` 与 `verify_cmd` 联动门禁 |
| **13 大通用全局 Skill 全家桶** | `design-fast`、`run-workflow`、`antigravity-dev-engine`、`antigravity-swarm`、`fast-file-ops`、`ponytail`、`ponytail-review`、`ponytail-audit`、`ponytail-debt`、`repo-skill-router`、`gemini-frontend-design`、`gemini-media-intake`、`deep-research` | 完整闭环 `/plan → /fast → /swarm → /run-workflow → /ponytail-review`，统一内置免确认工具 + `RequiresNetworkAccess: false` 离线脚本优先策略，固化 6 大架构防漏契约 |
| **新项目一键脚手架与技能镜像** | `gemini_devkit_setup.py init-config` / `sync-local-skills` | 自动探测目标仓库技术栈生成 `.gemini-devkit.json` + `.agent/workflows/ponytail-swarm-loop.md`，并将 13 个通用技能一键镜像到 `<repo>/.claude/skills/` |
| **CUA 自动化 / 纯手工双模装配器** | `installer/gemini_devkit_setup.py` + `cua_automator.py` + `skill_packager.py` | SQLite `mode=ro` 只读幂等 Diff + `cua-driver` 无障碍树自动填表，或零依赖 `manual-guide --interactive` 剪贴板向导 |

---

## 目录结构

```text
gemini-desktop-devkit/
├── README.md                              # 本入口文档
├── CHANGELOG.md                           # 版本演进与架构防漏优化记录 (v1.0.0 -> v1.3.0)
├── config/
│   ├── devkit.config.example.json         # 目标项目 .gemini-devkit.json 模板（含 gate_cmds / check_doc_code_paths）
│   └── mcp-catalog.template.json          # 6 大 MCP 声明式配置模板
├── engine/
│   ├── dev_turbo.py                       # 上下文探针 / 3跳审计 / callers-only追踪 / debt账本 / check-docs / 并发验证
│   ├── audit_engine.py                    # <0.3s 3 跳拓扑 + Python AST/大位集 + Three.js 3D WebGL + TS 死文件雷达
│   ├── patch_engine.py                    # 零行号锚点 + Python/TS AST 符号级原子补丁
│   ├── swarm_ctl.py                       # 通用多智能体蜂群协调与看板镜像
│   ├── dev_turbo_mcp.py                   # 9 工具全免弹窗本地 MCP Server (v1/v2 兼容)
│   └── run_dev_turbo_mcp.sh               # 自适应 Node LTS / Python venv 启动脚本
├── skills/                                # 13 大通用 Skill（严格符合 Gemini.app UploadSkill <=500字与 kebab-case 规则）
│   ├── antigravity-dev-engine/SKILL.md
│   ├── antigravity-swarm/SKILL.md
│   ├── deep-research/SKILL.md
│   ├── design-fast/SKILL.md
│   ├── fast-file-ops/SKILL.md
│   ├── gemini-frontend-design/SKILL.md
│   ├── gemini-media-intake/SKILL.md
│   ├── ponytail/SKILL.md
│   ├── ponytail-audit/SKILL.md
│   ├── ponytail-debt/SKILL.md
│   ├── ponytail-review/SKILL.md
│   ├── repo-skill-router/SKILL.md
│   └── run-workflow/SKILL.md
├── installer/                             # 基于 cua-driver / 纯手工双模自动化装配 CLI
│   ├── gemini_devkit_setup.py             # 主命令行入口（含 init-config / sync-local-skills / build / verify）
│   ├── env_detector.py                    # 环境与 TCC 权限体检
│   ├── skill_packager.py                  # Skill 严格合规校验（支持多行/列表 YAML）+ .zip 打包
│   ├── mcp_renderer.py                    # 模板渲染 + 只读幂等 Diff + 密钥脱敏
│   └── cua_automator.py                   # Gemini.app 原生 UI 自动化状态机
├── docs/                                  # 完整方案与操作手册
│   ├── architecture-and-design.md
│   ├── skills-reference.md
│   ├── mcp-configuration-guide.md
│   └── cua-automation-guide.md
└── tests/                                 # 离线自动化测试套件
```

---

## 5 分钟快速上手

### 0. 新电脑初始化依赖
```bash
pip install -e .
# 或自动创建独立 .venv 并安装 mcp / httpx / pytest：
python3 installer/gemini_devkit_setup.py bootstrap --repo /path/to/your-repo
```

### 1. 为任意新项目一键生成 `.gemini-devkit.json`、工作流与本地技能镜像
```bash
# 自动识别 Python / TypeScript / Monorepo 栈，生成 .gemini-devkit.json 与 .agent/workflows/ponytail-swarm-loop.md
python3 installer/gemini_devkit_setup.py init-config --repo /path/to/your-repo

# 可选：将 13 个通用技能镜像到目标仓库 .claude/skills/（供 Claude Code / Cursor 共享同一套契约）
python3 installer/gemini_devkit_setup.py sync-local-skills --repo /path/to/your-repo
```

### 2. 环境体检、打包 13 大 Skill 与渲染 MCP 配置（无副作用）
```bash
python3 installer/gemini_devkit_setup.py doctor --repo /path/to/your-repo
python3 installer/gemini_devkit_setup.py build --repo /path/to/your-repo
python3 installer/gemini_devkit_setup.py diff --repo /path/to/your-repo
```

### 3. 日常高频本地 CLI 速查（100% 免确认弹窗、`RequiresNetworkAccess: false`）
```bash
# 单命令并发设计预检包（ctx + design_preflight + freeze_signatures）与 3 跳静态审计雷达
python3 engine/dev_turbo.py design-bundle <keywords...> --files <targets...> --repo /path/to/your-repo
python3 engine/dev_turbo.py audit-pack <targets...> --repo /path/to/your-repo

# 仅追踪生产调用点（排除定义行） / 扫描 shortcut 技术债触发条件 / 校验设计文档代码路径 / 生成 3 跳审查包
python3 engine/dev_turbo.py trace "<symbol>" --callers-only --repo /path/to/your-repo
python3 engine/dev_turbo.py debt --strict --repo /path/to/your-repo
python3 engine/dev_turbo.py check-docs docs/design/my-spec.md --repo /path/to/your-repo
python3 engine/dev_turbo.py review-pack --repo /path/to/your-repo --out /tmp/review_3hop.md

# 单命令全并发验证（静态 + 严格行限 + hooks.gate_cmds + verify_seams_and_gates + 精简输出）
python3 engine/dev_turbo.py verify --strict-lines --with-seams --compact <changed_files...> --repo /path/to/your-repo
```

### 4. 配置到 `Gemini.app`（支持「纯手工剪贴板向导」或「CUA 自动化」）

> **极速精简推荐组合（追求速度无需 13 个全装）**：只需导入以下 5 个核心 Skill 即可覆盖日常提速与多文件并发开发：
> - `dist/skills/design-fast.zip`（单命令设计预检 + S 级快速通道）
> - `dist/skills/fast-file-ops.zip`（零弹窗文件路由 + 单命令并发验证）
> - `dist/skills/ponytail.zip`（最小完整改动，减少多余代码与输出 token）
> - `dist/skills/repo-skill-router.zip`（按需加载仓库本地规则，避免上下文膨胀）
> - `dist/skills/antigravity-swarm.zip`（5~20 文件大改动多 worker 并行加速）

```bash
# 方式 A：零 CUA 依赖纯手工向导（生成 dist/MANUAL_SETUP.md 或自动 pbcopy 逐步粘贴）
python3 installer/gemini_devkit_setup.py manual-guide --repo /path/to/your-repo --interactive
python3 installer/gemini_devkit_setup.py install-skills --skill-mode manual

# 方式 B：CUA 一键 UI 自动化导入
python3 installer/gemini_devkit_setup.py install-mcp --repo /path/to/your-repo
python3 installer/gemini_devkit_setup.py install-skills --skill-mode ui
```

### 5. 端到端握手与合规验收（13 技能 + 9 工具 stdio JSON-RPC 握手）
```bash
python3 installer/gemini_devkit_setup.py verify --repo /path/to/your-repo
```

---

## 进阶文档导航

- [完整架构与设计方案](docs/architecture-and-design.md)
- [13 大通用全局 Skill 规范与路由手册](docs/skills-reference.md)
- [MCP 配置方法与 9 工具免弹窗注解指南](docs/mcp-configuration-guide.md)
- [基于 `cua-driver` 的 UI 自动化与排障指南](docs/cua-automation-guide.md)
- [版本演进与防返工优化说明 (`CHANGELOG.md`)](CHANGELOG.md)
