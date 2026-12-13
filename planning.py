"""离线提取简历线索，生成可核对的准备路线。"""

import re


def sql_context(role, jd):
    for text in (role, jd):
        if re.search("后端|服务端|后台开发|数据库开发", text):
            return "backend"
        if re.search("数据分析|商业分析|数据运营", text):
            return "analysis"
        if re.search("数据工程|数仓|数据开发", text):
            return "engineering"
        if re.search("算法|机器学习", text):
            return "algorithm"
    return ""


def extract(resume):
    def match(pattern):
        found = re.search(pattern, resume)
        return found[1].strip() if found else ""

    role = match(
        r"(?:求职意向|目标岗位|意向岗位|应聘岗位)\s*[:：]?\s*([^\n，。；|]{1,80})"
    )
    grade = match(r"(大[一二三四五]|本科[一二三四]年级|研[一二三])")
    major = match(r"专业[：: ]+([^\n，。；| ]{2,30})") or match(
        r"([一-鿿A-Za-z]{2,20})专业"
    )
    lines = [
        s.strip()
        for s in re.split(r"[\n。；]", resume)
        if re.search("项目|科研|实习经历|课题|实验室|论文|参与|负责", s)
    ]
    return role, " ".join(filter(None, (grade, major))), "。".join(lines)[:600]


def recommend(profile, jd, topics, experience_count=None):
    role, background, project, first, days = profile
    short = days <= 3
    minutes = 10 if days == 1 else 15 if short or first else 30
    level = "基础" if first else "标准" if short or not project else "进阶"
    if experience_count == 1 and level == "进阶":
        level = "标准"
    style = (
        "教练模式" if first or experience_count == 1 and not project else "真实面试模式"
    )
    experience = (
        "科研"
        if re.search("科研|论文|课题", project)
        else "实习"
        if "实习" in project
        else "项目"
        if project
        else "课程作业"
    )
    field = (
        "、".join(
            t
            for t in topics
            if t not in ("一分钟自我介绍", "从课程里找经历", "个人贡献与证据")
        )
        or "岗位基础"
    )
    technical = (
        "技术面，围绕实现细节与测试"
        if re.search("开发|后端|算法|软件|工程师|编程", role + jd)
        else "业务面，围绕实际任务和方案取舍"
    )
    focus = f"{field}、{experience}分工与验证"
    if jd:
        focus += "。岗位要求摘录 " + jd[:140]
    scope = f"{role}相关的{field}。结合{experience}讲一个决策，练习解释依据与应对追问。"
    if background:
        scope += "从专业课中选一个小例子，练习用自己的话解释原理。"
    tasks = [
        "准备一分钟开场" if first else "回看上次卡住的题",
        f"练习{field}",
        f"用{experience}材料模拟追问",
        "脱稿重答并检查证据",
    ]
    if topics and topics[0] not in ("一分钟自我介绍", "拆解岗位要求"):
        tasks[:2] = [
            "练习" + topics[0],
            "准备一分钟开场" if first else "回看上次卡住的题",
        ]
    schedule = (
        ("今天先" + tasks[0] + "，再" + tasks[1] + "，最后完成一次短模拟。")
        if days == 1
        else (
            f"今天{tasks[0]}并{tasks[1]}。剩下 {days - 1} 天安排模拟与重答。"
            if short
            else f"前 {days - 2} 天{tasks[0]}并{tasks[1]}。倒数第二天{tasks[2]}，最后一天{tasks[3]}。"
        )
    )
    return dict(
        role=role,
        days=days,
        style=style,
        level=level,
        minutes=minutes,
        focus=focus,
        flow=f"自我介绍，说明岗位匹配度 → {experience}深挖，核对个人贡献 → {technical}检验判断 → 反问，了解团队工作。",
        scope=scope,
        materials=f"准备脱敏简历、开场稿、一份{experience}说明和一项可核对的证据。"
        + ("重点回顾 " + project[:90] if project else "没有实习也可用一份课程作业。"),
        schedule=schedule,
    )
