---
max_turns: 6
allowed_tools: [Read, Glob, Grep, Skill]
---

用 ai-feature-flow 判断这个改动的分级：把桌面应用的波前相机 vendor 配置从整数改为字符串，并保证现场已有的旧配置文件仍能加载。改动约 14 行，涉及配置定义、序列化和控制模块。只判定 Tier、说明理由和下一步，不要开始实现，也不要修改文件。
