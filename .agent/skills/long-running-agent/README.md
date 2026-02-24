# 长时间运行Agent Skill

基于Anthropic研究论文《Effective harnesses for long-running agents》实现的长时间运行Agent最佳实践skill。

## 功能概述

本skill提供了一套完整的框架，用于在跨多个上下文窗口的长时间任务中保持Agent的效率和连贯性。

## 核心特性

- **双Agent架构**: 初始化Agent负责环境设置，编码Agent负责增量实现
- **环境管理**: 通过结构化文件管理项目状态和进度
- **增量开发**: 强制每次只实现一个特性，避免过度负载
- **端到端测试**: 要求真实用户场景的完整测试
- **Git工作流**: 频繁提交和清晰的版本控制
- **进度追踪**: 详细的日志和特性状态管理

## 目录结构

```
.agent/skills/long-running-agent/
├── SKILL.md                    # 主配置文件（详细文档）
├── README.md                   # 本文件
├── templates/                  # 模板文件
│   ├── feature_list.template.json
│   ├── claude-progress.template.txt
│   ├── init.template.sh
│   └── init.template.bat
├── scripts/                    # 辅助脚本
│   └── helper.py              # Python管理工具
└── examples/                   # 示例文件
    ├── web-app-example/
    └── backend-api-example/
```

## 快速开始

### 1. 初始化新项目

在对话中说明：
```
请使用长时间运行Agent模式初始化项目，需求是：构建一个任务管理Web应用
```

Agent会自动：
- 创建`feature_list.json`（包含详细特性分解）
- 创建`claude-progress.txt`（进度日志）
- 创建`init.sh`或`init.bat`（环境启动脚本）
- 初始化Git仓库

### 2. 继续现有项目

如果项目已经初始化，后续会话Agent会自动：
- 读取进度文件了解历史
- 检查Git日志查看最近工作
- 验证环境健康状况
- 选择下一个特性实现

### 3. 使用辅助工具

查看项目统计：
```bash
python .agent/skills/long-running-agent/scripts/helper.py stats
```

查看下一个待实现特性：
```bash
python .agent/skills/long-running-agent/scripts/helper.py next
```

标记特性完成：
```bash
python .agent/skills/long-running-agent/scripts/helper.py complete FEAT-001 "实现完成并测试通过"
```

查看最近进度：
```bash
python .agent/skills/long-running-agent/scripts/helper.py recent 10
```

## 项目文件说明

### `feature_list.json`
特性追踪的核心文件，包含：
- 所有待实现特性的详细列表
- 每个特性的验收标准
- 完成状态（passes: true/false）
- 优先级和类别

**重要**: 禁止删除或修改特性定义，只能更新`passes`和`notes`字段。

### `claude-progress.txt`
进度日志文件，记录：
- 每个会话的工作内容
- 完成的特性
- 遇到的问题
- 下一步建议
- Git提交引用

### `init.sh` / `init.bat`
环境启动脚本，用于：
- 安装依赖
- 启动开发服务器
- 运行基础健康检查

## 工作流程

### 初始化阶段
```
用户提出需求 → 初始化Agent分析 → 创建环境文件 → 
生成特性列表 → Git初始化 → 记录初始化信息
```

### 编码阶段（每个会话）
```
读取进度和Git → 验证环境健康 → 选择一个特性 → 
增量实现 → 端到端测试 → 更新状态 → Git提交 → 记录进度
```

## 适用场景

- ✅ 构建完整的Web应用
- ✅ 开发后端API服务
- ✅ 数据处理和分析项目
- ✅ 需要多次迭代的复杂任务
- ✅ 科研项目和实验管理

## 最佳实践

### ✅ 应该做
- 每次只实现一个特性
- 进行端到端测试
- 频繁提交Git
- 详细记录进度
- 保持代码整洁

### ❌ 不应该做
- 一次实现多个特性
- 只做单元测试不做集成测试
- 修改或删除特性定义
- 留下半成品代码
- 跳过环境验证

## 故障排除

### Agent继续实现多个特性
在prompt中强调"只实现一个特性"，检查feature_list.json的更新。

### 测试不充分
确保使用浏览器自动化或真实API调用，而非仅curl或单元测试。

### 环境损坏
优先修复环境问题再继续新特性，检查init脚本和基础测试。

### 特性列表被意外修改
检查Git diff，恢复被删除的特性定义。

## 参考文档

- 详细说明：查看 [SKILL.md](./SKILL.md)
- Anthropic原文：[Effective harnesses for long-running agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)
- Claude文档：[Multi-context window workflows](https://docs.claude.com/en/docs/build-with-claude/prompt-engineering/claude-4-best-practices#multi-context-window-workflows)

## 许可

基于Anthropic公开研究创建，用于提升长时间运行Agent的效率和可靠性。

## 版本历史

- **v1.0** (2026-02-14): 初始版本，实现核心功能
