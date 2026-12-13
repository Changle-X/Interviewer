"""用已提交回答中的明确线索补足复盘。题目、简历和担忧不作能力证据。"""

import re

INDEX = "数据库索引选择"
CACHE = "缓存干扰排查"
GUIDES = {
    INDEX: (
        "索引",
        "提到了索引，下一步要判断什么情况下值得建立索引。",
        "先找高频查询和筛选条件，用 EXPLAIN QUERY PLAN 查看 SQLite 查询计划。在相同数据和缓存条件下对比建索引前后的查询耗时，同时考虑写入和存储成本。",
        "按地点和日期查询越来越慢，如何验证增加索引是否值得？",
        "先看【查询频率和条件】，再比较【执行计划和耗时】，同时考虑【额外成本】。",
    ),
    CACHE: (
        "缓存",
        "已意识到缓存可能干扰结果，接下来要练习定位缓存层、验证是否命中。",
        "先定位浏览器、网关或应用层缓存，查看缓存键、响应头或命中日志。固定数据和请求条件，对比命中与绕过缓存的结果。仅当查询参数参与缓存键时，改变参数才可能绕过该层缓存。",
        "连续两次查询返回相同结果，怎样判断第二次是否命中了缓存？",
        "先确定【缓存层和缓存键】，核对【命中证据】，再比较【对照条件和结果】。",
    ),
}
UNCERTAIN = r"不知道|不清楚|不太清楚|不懂|不会(?!影响|发生|改变|导致|出现|被)|没理解|不确定(?:怎么|如何|是否)"
HISTORICAL = r"原来|以前|之前|曾经|起初|不是不|并非不|现在(?:已经)?(?:知道|会|明白)|后来|假如|假设|如果|队友|同学|他们|别人"


def disclosed(history, corrections=()):
    """同一分句中须同时出现知识点和困难。避免将其他人的困难或旧认知当成当前自述。"""
    rows = []
    for n, turn in enumerate(history, 1):
        if n in corrections:
            continue
        answer = turn["answer"]
        seen = set()
        method = None
        for sentence in re.findall(r"[^。！？；\n]+[。！？；]*", answer):
            # 上文的主体和时间限制延续到下一分句，直到出现明确的本人陈述。
            excluded = False
            for clause in re.split("[，,]", sentence):
                if re.search(HISTORICAL, clause):
                    excluded = True
                elif re.match(
                    r"\s*(?:但是|但|而|不过|可是)?(?:现在|目前)?我(?!们)", clause
                ):
                    excluded = False
                if (
                    excluded
                    or not re.search(UNCERTAIN, clause.replace("会不会", ""))
                    or re.search(r"不能说不|并不认为|不代表不|不会有|不会再", clause)
                ):
                    continue
                if re.search(
                    r"(?:不知道|不清楚|没理解|不确定|不会)(?:该|要|应该)?(?:怎么|如何|怎样).{3,}|(?:怎么|如何|怎样).{3,}我(?:还)?(?:不知道|不清楚|不会)",
                    clause,
                ) and not re.search("F1|怎么回答|怎么说", clause, re.I):
                    method = sentence.strip()
                for topic, (term, analysis, lesson, test, template) in GUIDES.items():
                    if term not in clause or topic in seen:
                        continue
                    if re.search(
                        r"不会.{0,5}(?:影响|干扰|失效|命中|重复|返回)", clause
                    ) and not re.search(
                        "不知道|不清楚|不会(?:排除|判断|解决|验证)", clause
                    ):
                        continue
                    seen.add(topic)
                    rows.append(
                        dict(
                            turn=n,
                            quote=sentence.strip(),
                            topic=topic,
                            weakness="需练习" + topic,
                            analysis=analysis,
                            knowledge=lesson,
                            exercise=test,
                            template=template,
                            dimension="专业知识",
                            source="用户自述",
                            disclosed=True,
                        )
                    )
        if method and not seen:
            rows.append(
                dict(
                    turn=n,
                    quote=method,
                    topic="",
                    source="用户自述",
                    disclosed=True,
                    weakness=f"第 {n} 题的解决方法需要练习",
                    analysis="你指出了不确定的步骤，可以先用一个最小例子验证做法。",
                    exercise="针对原题中不确定的步骤，你会用什么例子检查方法是否有效？",
                    template="我想确认【问题】，先试【具体步骤】，观察【可核对的结果】。",
                    knowledge="",
                    dimension="逻辑思维",
                )
            )
    return rows


def observations(history):
    """记录局部有据可查的知识点，不将口述方案等同于已完成验证。"""
    for n, t in enumerate(history, 1):
        answer = t["answer"]
        # 不跨句拼接不同主体的证据，也保留前一句正面回答后的局部自述困难。
        sentences = [
            part
            for part in re.split(r"[。！？；\n]", answer)
            if not re.search(
                r"队友|同学|别人|他们|不知道|不清楚|不确定|不理解|没理解|没(?:有)?(?:做到|能)?(?:固定|控制|保持|只改)|未(?:能)?(?:固定|控制|保持|只改)",
                part,
            )
        ]
        if any(
            re.search(r"(?<![A-Za-z0-9_])WHERE\b.+\bAND\b", part, re.I)
            and re.search("同时|都满足|均满足", part)
            and not re.search(
                "不(?:用|需要|是|必|要求)同时|或者|看不懂|不懂AND|是否同时", part, re.I
            )
            for part in sentences
        ):
            yield n, "SQL 条件组合", "说明了 AND 的同时匹配条件"
        if re.search("参数.{0,5}绑定|绑定.{0,5}参数|参数化查询", answer):
            yield n, "SQL 参数绑定", "已提及"
        if any(
            re.search("固定|同一|相同", part)
            and re.search("只改|只变|两种格式|保持不变", part)
            for part in sentences
        ):
            yield n, "控制变量", "提出了对照思路，实际效果待验证"


def inconsistent(text, answer):
    for term in ("缓存", "索引"):
        if term in answer and re.search(
            rf"(?:(?:未|没(?:有)?)(?:能|主动)?(?:意识到|考虑到?|想到|提及|识别|注意到)|忽略了?).{{0,6}}{term}",
            text,
        ):
            return True
    return False


def findings(report):
    for row in report["turns"]:
        yield row
        yield from row.get("related", ())


def combine(rows, previous, history, corrections):
    """每题只展示一条主反馈。同题的独立知识点仍能分别进入练习。"""
    grouped = {}
    for row in previous:
        grouped[row["turn"]] = {
            key: value for key, value in row.items() if key != "related"
        }
    for row in rows:
        n = row["turn"]
        old = grouped.get(n)
        if (
            old
            and old.get("source", "").startswith("联网复盘")
            and row.get("source") == "本地简版"
        ):
            continue
        grouped[n] = dict(row)

    for gap in disclosed(history, corrections):
        n = gap["turn"]
        old = grouped.get(n)
        if not old or old.get("source") == "本地简版":
            grouped[n] = gap
            continue
        if old.get("disclosed"):
            if gap["topic"] and old["topic"] != gap["topic"]:
                old.setdefault("related", []).append(gap)
            continue
        if not gap["topic"]:
            if old["weakness"]:
                old["disclosed"] = True
                old["source"] = "联网复盘 · 用户自述"
            else:
                grouped[n] = gap
            continue
        term = GUIDES[gap["topic"]][0]
        same = term in old["topic"] + old["weakness"]
        if same or not old["weakness"]:
            # 可靠的联网分析保留，依据和学习内容必须与用户自述的具体困难一致。
            if old["analysis"] and not inconsistent(
                old["analysis"], history[n - 1]["answer"]
            ):
                gap["analysis"] = old["analysis"]
                gap["quote"] = (
                    old["quote"] if term in old["quote"] else history[n - 1]["answer"]
                )
                gap["source"] = "联网复盘 · 用户自述"
            if same:
                for field in ("template", "exercise", "knowledge"):
                    if old[field] and (
                        gap["topic"] != CACHE
                        or field == "template"
                        or "缓存键" in old[field]
                    ):
                        gap[field] = old[field]
            if old.get("related"):
                gap["related"] = old["related"]
            grouped[n] = gap
        else:
            old.setdefault("related", []).append(gap)
    return [grouped[n] for n in sorted(grouped)]
