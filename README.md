# AI Recap ｜ 把聊天记录读成故事

一款给 AI 助手用的开源 Skill。沿着同一段对话往下看，再把其他会话插回时间线，找出使用者自己都可能没留意的关联。可以讲三段趣事，也可以做一份有个人风格的互动年报和分享图。

**Local-first conversation analysis for personal AI recaps.** Find unexpected connections, check counterexamples, and turn verified moments into a personal story. The Python tools run offline with no third-party dependencies.

## 一句「再短些」，能挖到什么？

下面的会话和插画都是虚构示例。

<p align="center"><img src="examples/railway.jpg" width="420" alt="虚构示例。一位作者请 AI 把小诗改短，自己写下的四条要求却从 3 字、6 字、12 字一路涨到 24 字。"></p>

只读这首诗的对话，能看见要求每次翻倍。把其他对话插回去，你会发现作者三次跑去聊海报或音乐，又三次回到诗里。还有一张车票，先写进了小诗的修改要求，四分钟后又出现在海报的要求里。

中途有一句「就用这版」。半分钟后，作者又提了修改意见。听起来像反悔？回去一查，两句话说的是两份作品。这就是为什么需要两条时间线。

[读这 11 条虚构消息](examples/railway.jsonl) · [看推理和反例](references/discovery.md) · [看视觉指引](references/design.md)

## 怎么使用

把仓库下载或克隆到本地，文件夹命名为 `ai-recap`。在支持 Agent Skills 的客户端里，将它放入对应的技能目录，确保入口是 `ai-recap/SKILL.md`。也可以在客户端中直接指向本地 [SKILL.md](SKILL.md)，先用虚构样例体验。

> 用 $ai-recap 分析 examples/railway.jsonl。挑出最有趣的一件事，再找一条容易误会的线索，告诉我你是怎么排除的。

> 用 $ai-recap 复盘我指定的会话。想看反差、跨话题的呼应，还有后来又捡起来的旧想法。先给我看三段故事，先别做图。

> 用 $ai-recap 做一份可以猜答案的年度回顾。我喜欢黑白摄影和安静的文字。导出一组带解读的脱敏图片，每一张发给没看过原对话的朋友也能看懂。

你决定看哪段时间、用哪些记录、是否做图。工具能找到同一段字出现在哪里，助手还要回看上下文，判断有没有联系。没有用量账本也能做会话复盘。图片生成和网页制作需要客户端具备相应能力。

## 直接试跑

用 Python 3.10 或更高版本，在仓库根目录运行。

```sh
python3 scripts/mine.py examples/railway.jsonl --cue 就用这版
python3 -m unittest discover -s tests
```

在结果中找 `growing_run` 的长度序列、`hub_returns` 的回访次数和 `echoes` 的第 8、10 行。脚本只给线索，不自动发布，也不会输出原文、会话标识和精确日期。

支持规范 JSONL、带当前分支的 ChatGPT JSON 导出、带用户事件的 Codex JSONL。输入格式、筛选范围、等待区间与账本口径见 [数据说明](references/data.md)。其他版本需要根据实际结构映射。

## 私密边界

脚本仅读取你传入的文件。不要把自己的聊天记录、账本、核对笔记、私人年报或运行结果提交到仓库。脚本在本地运行，使用在线助手或生图服务时，其可见范围取决于使用方式。敏感材料只在获准的环境里处理，分享版只用经过核对的脱敏文案。反馈问题时请提供能复现问题的虚构样例。

[MIT License](LICENSE)
