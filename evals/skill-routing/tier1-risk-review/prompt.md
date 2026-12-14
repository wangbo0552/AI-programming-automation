---
max_turns: 6
allowed_tools: [Read, Glob, Grep, Skill]
---

用 ai-feature-flow 判断这个改动的分级：修复导出预检里“重复帧按实际落盘规则枚举”，约 30 行，涉及 access 与 storage 两个模块。改动可 revert，但会影响导出内容。只判定 Tier、说明工件和评审，不要开始实现，也不要修改文件。
