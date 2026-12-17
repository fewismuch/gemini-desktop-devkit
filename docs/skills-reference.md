# 13 大通用全局 Skill 文档与打包规范手册

> 版本: 1.6.0 | 更新日期: 2026-12-16  
> 对应源码目录：`skills/`（7 大核心技能采用多文件架构：`SKILL.md` 极简路由核 + 4 个确定性 Python 3.9+ 脚本 + 6 份按需参考卡，支持单命令直调与 S/M/L 快速通道）  
> 打包校验器：`installer/skill_packager.py`（自动排除 `__pycache__` / `*.pyc`）

---

## 1. 13 大全局 Skill 全景矩阵

| Skill 名称（kebab-case） | 定位与职责 | 核心协作工具 | 典型触发场景 |
| :--- | :--- | :--- | :--- |
| **`design-fast`** | 契约优先可执行架构蓝图（支持 `design-bundle` 单命令并发预检+冻结签名与 S 级快速通道） | `dev_turbo.py design-bundle`、`trace --callers-only`、`check-docs` | 需求分析、架构设计、编写/原位更新 `docs/design/*.md` |
| **`run-workflow`** | 零弹窗多阶段可复用工作流编排器（支持 S/M/L 体量分级与内置 `ponytail-swarm-loop` 等预设） | `lookup_skills`、`invoke_subagent`、`dev_turbo.py verify --with-seams --compact` | `/run-workflow`、多阶段流水线自动化执行与保存 |
| **`antigravity-dev-engine`** | 极速分析、契约锁死、`/fast` 并行改码与 `hooks.gate_cmds` 全门禁并发验收总控 | 内置 `client:*`、`dev_turbo.py`、`artifacts/planner/task.md` | 跨栈新功能开发、算法优化落地、复杂排障 |
| **`antigravity-swarm`** | 多智能体并行蜂群开发、Wave 0/0.5 全调用方与边界锁契约、`>=15` 文件冷启动 `@verifier` 验收 | `swarm_ctl.py`、`dev_swarm_dispatch`、`invoke_subagent` | `7+` 文件跨模块并行开发、`>25` 文件双波次交付 |
| **`fast-file-ops`** | 零弹窗渐进式大文件切片读写、`--callers-only` 追踪与单命令并发验证（`verify --strict-lines --with-seams --compact`） | `client:grep_search`/`view_file`/`replace_file_content`、`dev_turbo.py` | 大型仓库寻址、`>300` 行大文件扩切与多文件编辑 |
| **`ponytail`** | 极简资深工程师编码纪律（`lite` / `full` / `ultra`）：最小完整改动、不丢已批规范、强制 `shortcut:` 升级触发器 | 全栈通用编码纪律 | 日常编码、重构、反过度设计（`/ponytail`） |
| **`ponytail-review`** | 面向 Diff / PR 的 3 跳关联深度审查：核查调用方默认参数、兄弟处理器、外键/索引、清单版本下限、目标规模性能与真实入口测试 | `git --no-ext-diff diff`、`dev_turbo.py trace/verify/debt` | 代码审查、PR/提交把关（`/ponytail-review`） |
| **`ponytail-audit`** | 单轮只读模块/全仓质量审计：`<0.3s` 3 跳拓扑 + Python AST/大位集 + Three.js 3D WebGL + TS 死组件扫描 | `dev_turbo.py audit-pack`、`dev_audit_pack` | 模块或全仓深度体检、性能与安全隐患排查（`/ponytail-audit`） |
| **`ponytail-debt`** | 扫描全仓 `# shortcut:` / `// shortcut:` / `ponytail:` 技术债账本并标记缺失升级触发器的腐化项 | `dev_turbo.py debt`、`dev_debt_scan` | 技术债盘点、发版前 `no-trigger` 清零检查（`/ponytail-debt`） |
| **`repo-skill-router`** | 仓库本地 SSOT 技能（`.claude/skills`、`.cursor/skills`、`.agents/skills`）与 `.gemini-devkit.json` 零膨胀路由器 | `dev_turbo.py skills`、`sync-local-skills` | 进入含本地领域技能或 `AGENTS.md` 家规的仓库 |
| **`gemini-frontend-design`** | 高完成度 Web 前端视觉层级、明暗主题、排版栅格与克制动效设计规范 | 结合目标仓库设计系统 | 新建工作台/门户/看板或升级存量界面品质 |
| **`gemini-media-intake`** | 零弹窗接收并归档下载至 `<project>/outputs/inbox/` 的 AI 生成图片、封面、TTS 音频与视频，自动重命名与 `ffprobe` 校验 | 离线 `client:run_command`、`client:view_file` | 云端生成图像/配音/视频归档入项（"存好了"、"从 inbox 导入"） |
| **`deep-research`** | 多轨道并发深度调研、一手来源交叉核验与带引用综合报告 | 并发检索与一手文档验证 | 外部技术标准调研、架构选型、竞品生态评估 |

### 极速精简推荐组合（5 个核心 Skill）

如果以 **Task 模式提速** 为首要目标，不需要全量导入 13 个技能，只导入以下 5 个即可（其余按需再装）：

- **`design-fast.zip`**：单命令并发预检 + 签名冻结，支持 S 级小改动快速通道；
- **`fast-file-ops.zip`**：零弹窗路由 + `verify --strict-lines --with-seams --compact` 单命令并发验收；
- **`ponytail.zip`**：强制最小完整改动，直接压缩生成代码量与输出 token；
- **`repo-skill-router.zip`**：精准只加载当前任务相关的 1~2 份本地规范，避免上下文膨胀；
- **`antigravity-swarm.zip`**：5~20 文件大改动拆给多个并行 worker 提速（小改动不触发）。

---

## 2. `Gemini.app` `UploadSkill` 严格校验规范

所有待导入的 Skill 文件夹或 `.zip` 压缩包均由 `skill_packager.py` 自动执行 6 项硬约束校验（支持标准单行、多行折叠块 `>`/`|` 及缩进列表 `- item` YAML Frontmatter）：

1. **根目录必须存在 `SKILL.md`**；
2. **合法的 YAML Frontmatter**（首行 `---` 与闭合 `---`）；
3. **必填 `name` 且严格符合 `kebab-case`**（`^[a-z0-9]+(?:-[a-z0-9]+)*$`）；
4. **目录名与 `name` 完全一致**；
5. **必填精炼 `description` 且长度 `<= 500` 字符**；
6. **闭合 `---` 后具备非空可执行 Markdown 指令正文**。

---

## 3. 打包、导入与跨工具本地镜像同步

```bash
# 1. 校验并打包全部 13 个 Skill 为 dist/skills/*.zip + manifest.json + bootstrap_prompt.md
python3 installer/gemini_devkit_setup.py build --repo /path/to/repo

# 2. 导入到 Gemini.app（支持 ui / chat-bootstrap / manual 三种模式）
python3 installer/gemini_devkit_setup.py install-skills --skill-mode manual

# 3. 将 13 个通用技能一键同步镜像到目标仓库 .claude/skills/（供 Claude Code / Cursor 共享）
python3 installer/gemini_devkit_setup.py sync-local-skills --repo /path/to/repo
```
