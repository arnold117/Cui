# Cui — 领域术语表 (Glossary)

> 只放术语定义，不放实现细节。当前产品决策见 `docs/prd-research-universe.md` 与 `docs/spec-research-universe-mvp.md`；`docs/archive/pre-research-universe/` 是历史 spec，非当前实现依据。
> 产品方向/铁律见用户记忆 `project_direction.md`（灵魂文档）。

## 三区

- **PARK（灵感停车场）** — 零摩擦捕获、密封隔离的想法。不喂 Lens、不算进度。停过车 ≠ 学分。
- **GRILL（拷问场）** — 对抗式拷问的场所，全程录像成 trajectory。强度可调（调的是闸门时机，不是有没有闸门）。
- **DOC** — 只留 verified（survived、已确认、无 debt）内容的产出面。

## 核心对象

- **Claim** — 拷问与落定的最小单位。属 Library 层的**漂浮节点**，可被多个 Artifact 引用。`status`（open/survived/killed/parked）是从事件算出的**投影**，不存。淬火语义：有非 retract 的 challenge 且无裁决 = **open（在火上）**；仅 PARK = parked（密封休眠）；裁决定生死。
- **Artifact** — 写作产物（脊柱对象），kind 是开放集：idea/review/paper/revision…。其 `events[]` 事件流 = 唯一真相。
- **Trajectory（轨迹）** — 一条 Artifact 上的全部事件流：challenge/answer/verdict/ground… 幸存者与阵亡者都录。
- **Grilled trajectory（拷问过的轨迹）** — 经过 GRILL 闸门的 trajectory。**Lens 只吃这个，永不吃 PARK**（防投毒）。
- **Material** — 收集来的材料，kind=paper（已实现）等。grounding 的对象。

## Lens

- **Lens（学习制 Lens）** — 护城河本体。一个**学会并复用「你这个研究者怎么提炼文献 / 怎么辩护 claim」、跨领域可移植**的程序。learned 非 authored。作用域 = **Library 内穿透**（跨库硬墙）。
- **Lens 喂入（feed）** — grilled trajectory 进入 Lens 的投影点（`lens_feed_projection`）。已存在。
- **Lens 读出（read-out）** — 用积累的历史轨迹**影响当下 grill**。L3 起步；第一刀 = 跨想法矛盾检测。

## 铁律相关

- **取证（evidence-gathering）** — 翻出事实：找证据、找矛盾、监控、端反例。**可以自动化。**
- **定见（verdict / opinion）** — 裁决：claim 死活、rationale、为什么还做。**永不自动化**——必须人产出/确认。
- **铁律一句话**：自动化「取证」，永不自动化「定见」。grill 是闸门；闸门后的学习/辅助提炼被允许，但未经拷问的东西不许冒充已验证。
- **taste 打分红线** — 逻辑没做对前，不塞 LLM 给想法好坏的**绝对打分**。判断要锚在真实历史/真实 claim 上。
- **survived ≠ 正确性证书** — survived 是**就绪闸**：只证明「扛过了这轮拷问」（判据 = 当时的证据与答辩），不证明为真。UI/文案不得把 survived 渲染成「已证实/verified true」；DOC 区的 verified 指「过了闸」，同义于此。

## 跨想法矛盾检测（P2 第一刀术语）

- **硬矛盾** — 当下 claim 断言 X、用户某旧 claim 断言 ¬X（逻辑冲突）。
- **重复** — 当下 claim 本质是用户已 killed/survived 过的同一想法。
- **软张力** — 不构成硬矛盾，但跨想法的模式（如「又一个 method-X 的 incremental 变体」）。必须以**取证形状**（事实模式 + 问题）呈现，永不打分。
- **取证形状 vs 打分形状** — 取证 = 摆出事实模式 + 把判断留给用户；打分 = 替用户裁决想法好坏（禁止）。

## 品味锚（P2 第二刀术语）

- **品味（taste）** — 对「值不值得做」的**私人**判断，**可反潮流**，且**独立于新颖性/可发表性**。不是「大家在做什么」（共识），不是「能不能发论文」（新颖）。
- **新颖轴 vs 品味轴** — 两个独立的轴，别糊。**新颖轴**：被做过没/多增量（文献能量出来，事实）。**品味轴**：值不值得做（量不出，绝不能从共识推）。
- **四档 rubric** — `replication`（已被做过）/ `incremental`（小增量）/ `novel_but_tasteless`（新但不值得）/ `tasteful`（新且值得）。`novel_but_tasteless` = 新颖拉满、品味为零，证明两轴正交。
- **文献锚 vs 历史锚** — 文献锚 = 新颖轴的事实输入（这被 X 做过）；历史锚 = 品味的来源（锚你自己 kill/survive 的 revealed 偏好，绝不锚共识）。
- **Lens 只锚不判** — Lens 摆出新颖事实 + 你的历史事实，把「值不值得」抛回给你；绝不下「这没品味」的定见。学并反射**你的**品味，不输出客观品味。
- **彩虹屁（sycophancy）** — LLM 默认迎合共识/夸赞 = 品味的反面。做砸比不做更糟，腐蚀 grounded 信任。反制 = 无锚不出 verdict + 锚先于档 + 怀疑默认。

## 锻（成形阶段术语）

- **痒处（itch）** — 未成形的模糊念头（"X 和 Y 好像有关系但说不清"）。**不是 claim**：没断言、没范围、没有什么算反例，拿它生成 challenge 只会得到废话。痒处可以 park（零摩擦捕获本就允许模糊）。
- **锻（forging）** — 把痒处打成一条可拷问的 claim 的阶段。**属 GRILL 的低强度前段，不是第四区**——glossary 既有定义「强度可调（调的是闸门时机，不是有没有闸门）」已经装得下它。取品牌隐喻：先**锻**（加热塑形）后**淬**（定生死）。
- **成形闸** — 锻喂给 Lens 的闸门 = 你签字确认「这条 claim 值得拷问」。没有这道闸，半成品痒处会漏进 Lens = 投毒，正是 PARK 被排除在 Lens 之外的原因。
- **代笔（ghost-writing）** — 锻的腐蚀态：系统参与想法成形 → Lens 学到的是「被系统引导过的你」而非你。比彩虹屁隐蔽——彩虹屁看得出在拍马屁，代笔看不出来，因为产物你会点头认同。
- **静态模板 vs 现场脚手架** — 划代笔的界：**静态模板**（所有想法同一张表：断言/范围/反例）陈述的是「什么算 claim」，对所有想法一样，不针对具体念头 → 不算代笔；**LLM 现场为这个痒处定制的骨架**已经在替这个想法做决定 → 算代笔。系统在锻阶段**先问后给**（2026-12-17 Arnold 改，原为「只问不给」）：默认只问澄清问题；人停下来没写，或开口要，才可以给一句看法，必须标明是 Cui 的，且不能一键变成人的话（按回车不记录）。人自己打出来的才算人的，也只有这些能喂 Lens。
- **判例只喂「攻击」** — 判例先验的作用域铁律，三阶段一条线：claim 已存在、要攻它 → **吃**判例（取证）；claim 还不存在（锻）→ **不吃**（那是塑形不是取证，且会把新念头推回旧模式，而品味的前提是可反潮流——包括反你自己的潮流）；claim 要被裁决（verdict）→ **不吃**（定见）。

## 判例先验（主线 grill 读出术语）

- **判例先验（precedent prior）** — 把你过去判例的**死因**带进当下主线拷问，改变 challenge 的**攻击角度**。与跨想法矛盾检测分工：矛盾检测是**内容层**（撞上 ¬X → 多长一张卡），判例先验是**角度层**（同一张卡问得更像你）。
- **取证/定见不对称（challenge 吃、verdict 不吃）** — auto-challenge 吃判例（问得更准 = 取证，可自动化）；auto-verdict **永不吃**判例（判得"更像你以前"= 定见，越界）。这不是实现偷懒，是铁律在两侧地位不同。
- **前科定罪（precedent conviction）** — 判例先验的腐蚀态：LLM 因"你以前 kill 过同类"而倾向 kill 当前 claim = 制造一致性而非求真，Lens 从反射品味退化成锚定惯性。verdict 侧不吃判例即为其结构防线。
- **前功赦免（precedent amnesty）** — 前科定罪的对偶、方向相反的同一种偷换（历史事实 → 当下结论）：因"这类 claim 他扛住过"而软化拷问。故判例先验**只吃 kill 判例**，survive 判例结构性排除——喂 survive 等于让提问器本身把「扛过一轮」读成「这类想法没问题」，直接撞「survived ≠ 正确性证书」并侵蚀对抗性本身。
- **判例选取轴** — 判例先验挑哪些判例。轴 = **death_cause + 攻击面**，**禁用主题词面粗筛**：跨主题复现的死因（如反复死于样本量）才是方法学惯性，而词面粗筛（零重叠即丢弃）恰好把它们全丢掉，使判例先验退化成矛盾检测的影子。

## 证据三态（grounding 术语）

- **grounding 三态** — 每份材料对 claim 的判定：`supports`（支持）/ `contradicts`（反证：摘要**真正涉及**且削弱，拿不准是否涉及一律 silent）/ `silent`（查无：文献不涉及此 claim）。**查无是一等输出，不是失败**；解析失败是异常，永不静默冒充判定。
- **undermines 边** — 语料图上 material→claim 的反证边，由 confirmed contradicts 产出（确定性来源）；grounds 边只从 supports 产生；silent 不产边。
- **文献反证挑战（evidence_contradiction）** — 确认一条 contradicts ground 的瞬间，在确认闸处结构性浮出的 pending CHALLENGE（确定性模板、零 LLM）——确认的反证必上板，不靠自觉。取证不定见：只问不判。
- **未分态（legacy not_supported）** — 三态之前的旧 `supported=false`：不猜它是 silent 还是 contradicts，如实标注，不产边、不反哺。

## 死因分诊（判例增强术语）

- **死因分诊（death-cause triage）** — kill verdict 附带的「怎么死的」分类。kill 不是布尔：不同死法对 Lens 是完全不同的锚。
- **本质死（refuted）** — 真值轴击杀：这条就是错的（含重复死——同构想法早已 kill 过）。终局。
- **品味死（not_worth）** — 价值轴击杀：对，但不值得做。终局。revealed taste 的最高信号判例（品味锚的直接养料）。
- **划界死（boundary）** — 原表述死了，但死法划出了边界——收窄后的后继 claim 存续，可显式关联。最值钱的尸体：Lens 锚「你收窄到 X」，不是「你全盘否定」。
- **偶然死（circumstantial）** — 哪根轴都没死透：今天守不住/缺料/暂不投入。**唯一非终局档，必附复活条件**——想不出复活条件，说明其实是品味死。「等排期 ≠ 被判定不值得」由结构强制，不靠自觉。
- **复活条件（revival condition）** — 偶然死 claim 的「什么条件满足时值得重开」。L4 议程扫描的监测对象之一。
