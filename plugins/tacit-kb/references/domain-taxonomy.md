# 域分类法

## 五个基础域

| 域 | slug | 关键词 | 说明 |
|---|---|---|---|
| 短剧创作 | short-drama | 短剧, 编剧, 钩子, 情节, 红果, ReelShort | <user> 的短剧创作知识体系 |
| 量化金融 | quant | DCA, 回测, 策略, 加密, 量化, 交易 | 量化投资和 DCA 策略 |
| AI 系统 | ai-systems | Claude, LLM, Agent, Skill, MCP, prompt | AI 系统建设和 prompt 工程 |
| 内容创作 | content | 写作, 视频, X, 品牌, 个人IP, Dan Koe | 内容创作和个人品牌 |
| 通用 | general | — | 不属于上述四域的内容 |

## 扩展规则

<user> 可以在 config.json 的 domains 数组中手动添加新域。
添加新域后需要：
1. 创建 raw/{new-domain}/ 目录
2. 创建 wiki/{new-domain}/summaries/ 和 wiki/{new-domain}/concepts/ 目录
3. 运行 `kb reindex` 更新索引

## 域分配原则

- 一篇文章只属于一个主域（由 --domain 参数或自动判断决定）
- 跨域内容归入最相关的域，并在 wiki 条目中通过 links 字段关联其他域
- 不确定时归入 general
