---
max_turns: 6
allowed_tools: [Read, Glob, Grep, Skill]
---

用 ai-feature-flow 判断这个改动的分级：修复桌面应用里“ADC 参数保存未生效”，约 6 行，涉及控制模块和设置页两个目录，改动可以 revert，不涉及持久化格式或公共接口。只判定 Tier、说明需要哪些工件和评审，不要开始实现，也不要修改文件。
