from __future__ import annotations

from typing import Any


_ENGLISH_FALLBACK_BANK: list[dict[str, Any]] = [
    {
        "listening_quiz": [
            {
                "question": "[Gist] What is the main focus of today's listening clip?",
                "options": [
                    "A practical change affecting everyday study and focus habits",
                    "A laboratory comparison of study desk lighting and room temperature",
                    "A campus policy requiring longer evening study sessions",
                    "A software feature that tracks how many study notes students type",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】开篇主旨句；【同义替换】everyday habits → daily study and focus habits；【干扰项排除】其余三项均歪曲了“日常学习与专注习惯”的主题焦点。",
            },
            {
                "question": "[Detail] According to the speaker, why are short concrete examples useful?",
                "options": [
                    "They make abstract concepts easier for listeners to follow",
                    "They replace the need for concrete evidence behind abstract claims",
                    "They shorten complex concepts into a ten-second summary",
                    "They allow listeners to skip unfamiliar concepts altogether",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】细节例证部分；【同义替换】clarify abstract ideas → make abstract concepts easier to follow；【干扰项排除】其余三项均为过度绝对或扭曲例证作用。",
            },
            {
                "question": "[Function] Why does the speaker emphasize verb-noun chunks during a second listen?",
                "options": [
                    "To encourage listeners to process meaning in phrases rather than single words",
                    "To advise listeners to memorize isolated verb-noun chunks without context",
                    "To show that a second listen matters more for single nouns than meaning",
                    "To discourage listeners from writing verb-noun phrases during a lecture",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】听力策略建议处；【同义替换】notice verb-noun chunks → process meaning in phrases；【干扰项排除】其余选项与说话人提倡的主动记词块相反。",
            },
            {
                "question": "[Attitude] What is the speaker's attitude toward word-for-word mental translation?",
                "options": [
                    "Critical, because it slows comprehension in real-time speech",
                    "Enthusiastic, because word-for-word translation secures exact meaning",
                    "Neutral, because mental translation rarely slows real-time speech",
                    "Unsure, because translation speed depends mostly on speaker accent",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】说话人评价句；【同义替换】without translating word by word → slows comprehension；【干扰项排除】其余三项态度方向错误。",
            },
        ],
        "listening_collocations": [
            {
                "chunk": "play a key role in",
                "meaning_cn": "在……中起关键作用",
                "example": "Daily habits play a key role in long-term progress.",
            },
            {
                "chunk": "have a practical impact on",
                "meaning_cn": "对……产生实际影响",
                "example": "Small changes can have a practical impact on daily focus.",
            },
            {
                "chunk": "deal with pressure",
                "meaning_cn": "应对压力",
                "example": "Students need healthy ways to deal with exam pressure.",
            },
            {
                "chunk": "stick to a routine",
                "meaning_cn": "坚持日常规律",
                "example": "It is easier to improve when you stick to a simple routine.",
            },
        ],
        "en_translation": {
            "topic": "纸质笔记与深度思考",
            "cn_prompt": "虽然电子设备让记录信息变得很方便，但作为一种理清思路的工具，手写笔记仍具有实用价值。它能帮助学生在没有弹窗干扰的情况下更专注地思考。",
            "hints": [
                "electronic devices — 电子设备",
                "organize thoughts — 理清思路",
                "practical value — 实用价值",
                "pop-up distractions — 弹窗干扰",
            ],
            "vocab_hints": [
                "electronic devices — 电子设备",
                "organize thoughts — 理清思路",
                "practical value — 实用价值",
                "pop-up distractions — 弹窗干扰",
            ],
            "reference_en": (
                "Although electronic devices make recording information convenient, "
                "handwriting notes still holds practical value as a tool for organizing thoughts. "
                "It enables students to think with sharper focus without pop-up distractions."
            ),
            "skeleton_patterns": [
                "Although [subject] makes [doing] convenient, [subject] still holds practical value.",
                "as a tool for organizing [noun]",
                "enable [sb] to [verb] without [noun phrase]",
            ],
            "lego_blocks": [
                "Although [subject] makes [doing] convenient, [subject] still holds practical value.",
                "as a tool for organizing [noun]",
                "enable [sb] to [verb] without [noun phrase]",
            ],
            "pitfalls_cn": [
                "Although 后不要紧跟逗号（不要写成 Although, ...），也不要再和 but 连用。",
                "“手写笔记”做单数概念主语用动名词 handwriting notes，动词配单数 holds。",
                "“电子设备”用复数 electronic devices 时，动词 make 不加 s。",
            ],
        },
    },
    {
        "listening_quiz": [
            {
                "question": "[Gist] Why does this academic topic matter to university students?",
                "options": [
                    "It shapes how learners absorb concepts and manage study time",
                    "It requires university students to cut campus library study hours",
                    "It helps university students avoid reading complex academic concepts",
                    "It ranks which academic majors assign the longest study schedules",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】开篇引入；【同义替换】manage study time → shape learning efficiency；【干扰项排除】其余三项均偏离或曲解学习效率主题。",
            },
            {
                "question": "[Detail] What central contrast does the speaker highlight?",
                "options": [
                    "Short-term convenience compared with long-term learning gains",
                    "Long-term convenience compared with short-term course grades",
                    "The speaker's private study schedule compared with peer routines",
                    "Passive short-term listening compared with timed reading exams",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】对比论证句；【同义替换】immediate ease vs lasting benefit → short-term convenience vs long-term gains；【干扰项排除】其余选项均错误置换了对比双方。",
            },
            {
                "question": "[Function] Why does the speaker recommend recording whole verb-noun phrases?",
                "options": [
                    "To make vocabulary immediately usable in speaking and writing",
                    "To expand the length of vocabulary lists with whole definitions",
                    "To replace speaking and writing drills with phrase copying",
                    "To keep verb-noun phrases separate from real academic examples",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】方法建议段；【同义替换】usable in output → ready for speaking and writing；【干扰项排除】其余三项歪曲了词块积累的目的。",
            },
            {
                "question": "[Inference] What can be inferred about students who copy rare literary words without examples?",
                "options": [
                    "They often misuse those words in everyday academic writing",
                    "They quickly master rare literary words without needing examples",
                    "They prefer copying examples over reading academic writing",
                    "They gain stronger speaking accuracy from rare literary lists",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】尾段推断；【同义替换】isolated rare words → prone to collocation errors；【干扰项排除】其余三项均与“语境记忆”原则相悖。",
            },
        ],
        "listening_collocations": [
            {
                "chunk": "raise public awareness of",
                "meaning_cn": "提高公众对……的意识",
                "example": "The campaign aims to raise public awareness of sleep health.",
            },
            {
                "chunk": "make full use of",
                "meaning_cn": "充分利用",
                "example": "We should make full use of short breaks for listening practice.",
            },
            {
                "chunk": "reduce the risk of",
                "meaning_cn": "降低……的风险",
                "example": "Regular review helps reduce the risk of forgetting basic grammar.",
            },
            {
                "chunk": "lead to lasting benefits",
                "meaning_cn": "带来持久的好处",
                "example": "Consistent effort leads to lasting benefits in language fluency.",
            },
        ],
        "en_translation": {
            "topic": "开源软件与高校学习",
            "cn_prompt": "开源学习平台操作简便、规则清晰，已在许多高校中广泛使用。它们通常由免费课程组成，配有供学生测试代码的练习项目。",
            "hints": [
                "open-source platforms — 开源平台",
                "widely adopted — 广泛采用",
                "consist of — 由……组成",
                "practice projects — 练习项目",
            ],
            "vocab_hints": [
                "open-source platforms — 开源平台",
                "widely adopted — 广泛采用",
                "consist of — 由……组成",
                "practice projects — 练习项目",
            ],
            "reference_en": (
                "Open-source learning platforms are straightforward to operate with clear rules, "
                "so they have been widely adopted across many universities. "
                "They typically consist of free courses paired with practice projects for students to test their code."
            ),
            "skeleton_patterns": [
                "[subject] are straightforward to operate, so they have been widely adopted.",
                "consist of [noun] paired with [noun] for [sb] to [verb]",
            ],
            "lego_blocks": [
                "[subject] are straightforward to operate, so they have been widely adopted.",
                "consist of [noun] paired with [noun] for [sb] to [verb]",
            ],
            "pitfalls_cn": [
                "platforms 是复数，后面动词必须用 are / consist，不能写成 is / consists。",
                "“已被广泛采用”要用现在完成被动 have been widely adopted。",
                "两句之间用句号切分，避免中文式一逗到底。",
            ],
        },
    },
    {
        "listening_quiz": [
            {
                "question": "[Gist] What main idea does the talk emphasize?",
                "options": [
                    "How small daily study choices accumulate into lasting fluency",
                    "Why intensive weekly study choices outperform daily habits",
                    "How daily fluency improves even without structured study choices",
                    "Why lasting fluency depends mainly on memorizing grammar rules",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】开篇总起；【同义替换】daily choices add up → accumulate into lasting fluency；【干扰项排除】其余三项均与主旨方向相悖。",
            },
            {
                "question": "[Detail] Which strategy helps when a listener misses one sentence in rapid speech?",
                "options": [
                    "Stay focused and follow the next signpost for the main idea",
                    "Pause rapid speech immediately to replay the missed sentence",
                    "Guess the speaker's next signpost from a missed sentence alone",
                    "Focus strictly on function words throughout rapid speech",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】听中策略说明；【同义替换】keep listening for the next point → follow the next signpost；【干扰项排除】其余选项均会打断理解节奏。",
            },
            {
                "question": "[Function] Why does the speaker highlight stress on content words?",
                "options": [
                    "To show how rhythm signals key information in spoken English",
                    "To encourage listeners to put equal stress on every spoken word",
                    "To suggest that rhythm matters less than rapid content words",
                    "To explain why content words replace pauses in spoken English",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】语音语调提示；【同义替换】content-word stress → signals key information；【干扰项排除】其余选项均曲解重音与节奏的功能。",
            },
            {
                "question": "[Inference] What can be inferred about reading numbers without context in a lecture?",
                "options": [
                    "Listeners retain figures better when linked to the speaker's claim",
                    "Listeners retain numbers accurately even without lecture context",
                    "Speakers mention numbers mainly to distract listeners from claims",
                    "Context helps listeners skip every number heard in a lecture",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】记笔记原则；【同义替换】connect data to claims → retain figures in context；【干扰项排除】其余三项均为因果倒置或误读。",
            },
        ],
        "listening_collocations": [
            {
                "chunk": "cut down on distractions",
                "meaning_cn": "减少分心干扰",
                "example": "Turning off notifications helps cut down on study distractions.",
            },
            {
                "chunk": "build up confidence",
                "meaning_cn": "逐步建立信心",
                "example": "Writing short clean sentences helps build up confidence quickly.",
            },
            {
                "chunk": "have access to",
                "meaning_cn": "有机会使用/获取",
                "example": "Every student now has access to high-quality online lectures.",
            },
            {
                "chunk": "bridge the gap between",
                "meaning_cn": "缩小……之间的差距",
                "example": "Daily translation practice bridges the gap between reading and writing.",
            },
        ],
        "en_translation": {
            "topic": "面对面交流与校园社交",
            "cn_prompt": "虽然手机让线上沟通更加方便，但它也减少了面对面的交流，使一些学生更容易感到孤独。一些高校已将线下团队活动纳入新生课程。",
            "hints": [
                "online communication — 线上沟通",
                "face-to-face interaction — 面对面交流",
                "feel isolated — 感到孤独",
                "freshman courses — 新生课程",
            ],
            "vocab_hints": [
                "online communication — 线上沟通",
                "face-to-face interaction — 面对面交流",
                "feel isolated — 感到孤独",
                "freshman courses — 新生课程",
            ],
            "reference_en": (
                "Although smartphones streamline online communication, they also diminish "
                "face-to-face interaction and leave some students more prone to feeling isolated. "
                "Several universities have already integrated offline team activities into freshman courses."
            ),
            "skeleton_patterns": [
                "Although [subject] streamline [noun], they also diminish [noun]",
                "leave [sb] more prone to [doing]",
                "integrate [noun] into [noun]",
            ],
            "lego_blocks": [
                "Although [subject] streamline [noun], they also diminish [noun]",
                "leave [sb] more prone to [doing]",
                "integrate [noun] into [noun]",
            ],
            "pitfalls_cn": [
                "smartphones 用复数，后面并列谓语动词 streamline / diminish 都要用原形。",
                "be prone to 中的 to 是介词，后面接动名词 feeling isolated。",
                "Although 后不要紧跟逗号（不要写成 Although, ...），也不要再和 but 连用。",
            ],
        },
    },
    {
        "listening_quiz": [
            {
                "question": "[Gist] What is the speaker's main purpose in giving the study example?",
                "options": [
                    "To illustrate a practical real-world outcome clearly",
                    "To argue that the study example lacks any practical outcome",
                    "To compare two unrelated real-world study schedules by date",
                    "To explain why daily study examples fail outside classrooms",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】例证引出；【同义替换】show a concrete result → illustrate a practical outcome；【干扰项排除】其余三项均偏离或反转例证目的。",
            },
            {
                "question": "[Detail] Which speaking skill improves fastest through 10-minute daily shadowing?",
                "options": [
                    "Natural rhythm, word stress, and listening speed",
                    "Reciting written transcripts silently without daily shadowing",
                    "Memorizing faster speaking speed without natural word stress",
                    "Practicing 10-minute written summaries to replace shadowing",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】影子跟读效果；【同义替换】pace and stress → rhythm and word stress；【干扰项排除】其余三项混淆了跟读方法或训练目标。",
            },
            {
                "question": "[Function] Why does the speaker distinguish between 'read-only' and 'read-write' words?",
                "options": [
                    "To warn learners against forcing rare formal words into simple writing",
                    "To push learners to turn every read-only word into formal writing",
                    "To suggest learners drop common read-write words from essays",
                    "To show that rare formal words belong inside simple spoken notes",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】选词原则；【同义替换】recognize in reading, avoid forcing → read-only vs read-write；【干扰项排除】其余三项与选词建议相反。",
            },
            {
                "question": "[Attitude] How does the speaker view next-day recall from Chinese without notes?",
                "options": [
                    "Supportive, seeing it as the key bridge from recognition to output",
                    "Doubtful, thinking next-day recall slows recognition and output",
                    "Neutral, treating open-note review and recall without notes equally",
                    "Cautious, preferring delayed recall over next-day notes review",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】复盘态度；【同义替换】key loop for output → key bridge from recognition to output；【干扰项排除】其余三项态度不符。",
            },
        ],
        "listening_collocations": [
            {
                "chunk": "develop practical skills",
                "meaning_cn": "培养实用技能",
                "example": "Team projects help students develop practical problem-solving skills.",
            },
            {
                "chunk": "offer a reliable solution",
                "meaning_cn": "提供可靠的解决方案",
                "example": "Cloud backups offer a reliable solution for keeping study notes safe.",
            },
            {
                "chunk": "gain a deeper understanding of",
                "meaning_cn": "更深入地理解……",
                "example": "Analyzing mistakes helps you gain a deeper understanding of grammar.",
            },
            {
                "chunk": "keep track of progress",
                "meaning_cn": "持续追踪进度",
                "example": "A simple error log helps learners keep track of their progress.",
            },
        ],
        "en_translation": {
            "topic": "骑行通勤与城市生活",
            "cn_prompt": "作为一种环保的出行方式，共享单车在大城市中广受欢迎。它们通过手机扫码即可解锁，让短途出行变得更加省时。",
            "hints": [
                "eco-friendly option — 环保方式",
                "shared bikes — 共享单车",
                "QR code — 二维码",
                "short trips — 短途出行",
            ],
            "vocab_hints": [
                "eco-friendly option — 环保方式",
                "shared bikes — 共享单车",
                "QR code — 二维码",
                "short trips — 短途出行",
            ],
            "reference_en": (
                "As an eco-friendly commuting option, shared bikes enjoy widespread popularity in major cities. "
                "Unlocked via a smartphone QR code, they make short trips considerably faster."
            ),
            "skeleton_patterns": [
                "As an eco-friendly [noun], [subject] enjoy widespread popularity",
                "make [noun] considerably faster",
            ],
            "lego_blocks": [
                "As an eco-friendly [noun], [subject] enjoy widespread popularity",
                "make [noun] considerably faster",
            ],
            "pitfalls_cn": [
                "shared bikes 是复数，动词用 enjoy 而非 enjoys。",
                "过去分词短语 Unlocked via ... 作状语时，逻辑主语必须与主句主语 they（共享单车）一致。",
                "“更快”别写 more faster，faster 本身已是比较级，可配 considerably。",
            ],
        },
    },
    {
        "listening_quiz": [
            {
                "question": "[Gist] What makes a daily study plan sustainable over a semester?",
                "options": [
                    "Low friction and realistic daily limits",
                    "High friction paired with longer daily study limits",
                    "One intense review session spread over a full semester",
                    "Flexible plans that drop realistic daily limits early",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】开篇主旨；【同义替换】easy to start and steady → low friction and realistic daily limits；【干扰项排除】其余三项均为不可持续的做法。",
            },
            {
                "question": "[Detail] Why should listening practice avoid pausing after every single word?",
                "options": [
                    "Because meaning lives in connected phrases rather than isolated words",
                    "Because pausing after every word highlights connected phrases faster",
                    "Because single words carry meaning better than connected phrases",
                    "Because regular listening practice depends on isolated word drills",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】听力策略细节；【同义替换】chunks carry meaning → meaning lives in connected phrases；【干扰项排除】其余选项均反转了短语理解原则。",
            },
            {
                "question": "[Function] Why does the speaker recommend reviewing mistakes the very next day without notes?",
                "options": [
                    "To turn passive recognition into active sentence production",
                    "To keep reviewing mistakes with full notes for next-day accuracy",
                    "To replace active sentence production with passive recognition drills",
                    "To delay reviewing mistakes until the very end of the term",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】闭环复盘目的；【同义替换】bridge reading to writing → passive recognition to active production；【干扰项排除】其余三项与主动输出原则相反。",
            },
            {
                "question": "[Attitude] What is the speaker's attitude toward cramming only right before final exams?",
                "options": [
                    "Unsupportive, favoring consistent daily recall instead",
                    "Neutral, treating cramming before finals and daily recall equally",
                    "Supportive, praising cramming right before final exams for speed",
                    "Uncertain, avoiding a clear stance on daily recall before finals",
                ],
                "answer_index": 0,
                "explanation_cn": "【考点定位】结尾态度；【同义替换】next-day review beats exam-eve cramming；【干扰项排除】其余选项态度方向错误。",
            },
        ],
        "listening_collocations": [
            {
                "chunk": "play an active part in",
                "meaning_cn": "积极参与……",
                "example": "Regular speaking drills play an active part in building fluency.",
            },
            {
                "chunk": "have a positive effect on",
                "meaning_cn": "对……产生积极影响",
                "example": "Good sleep has a positive effect on memory retention.",
            },
            {
                "chunk": "cope with challenges",
                "meaning_cn": "应对挑战",
                "example": "Breaking big goals into daily tasks helps students cope with challenges.",
            },
            {
                "chunk": "stand the test of time",
                "meaning_cn": "经受住时间的考验",
                "example": "Clean, simple sentence structures always stand the test of time.",
            },
        ],
        "en_translation": {
            "topic": "图书馆自习与学习效率",
            "cn_prompt": "图书馆为学生提供了安静的学习环境，里面没有宿舍里的各种干扰。因此，许多同学更喜欢通过在这里自习来提升专注力。",
            "hints": [
                "quiet study environment — 安静的学习环境",
                "distractions — 干扰",
                "sharpen focus — 提升专注力",
                "studying independently — 独自自习",
            ],
            "vocab_hints": [
                "quiet study environment — 安静的学习环境",
                "distractions — 干扰",
                "sharpen focus — 提升专注力",
                "studying independently — 独自自习",
            ],
            "reference_en": (
                "The library provides students with a quiet study environment free from dormitory distractions. "
                "Consequently, many students prefer to sharpen their focus by studying independently here."
            ),
            "skeleton_patterns": [
                "provide [sb] with [noun] free from [noun phrase]",
                "Consequently, [subject] prefer to [verb] by [doing].",
            ],
            "lego_blocks": [
                "provide [sb] with [noun] free from [noun phrase]",
                "Consequently, [subject] prefer to [verb] by [doing].",
            ],
            "pitfalls_cn": [
                "The library 是单数，动词必须用 provides。",
                "“没有……的”直接用 free from dormitory distractions，不要写成 which is without。",
                "Consequently 后面要加逗号，且前面用句号结束上一句。",
            ],
        },
    },
]


_EN_EMAIL_SKELETONS: list[str] = [
    "Because [reason], could you grant an extension on [noun] until [time]?",
    "I would also be happy to [verb] during [event].",
]

_EN_EMAIL_FALLBACK: dict[str, Any] = {
    "task_type": "write_email",
    "topic": "Campus Lab Hours & Deadline Request",
    "email_scenario": {
        "recipient": "Professor Miller (CS101 Lab Instructor)",
        "subject_cn": "申请实验报告延期提交与周五演示",
        "goals_cn": [
            "礼貌说明实验设备测试遇到硬件延迟的原因",
            "请求将实验报告提交截止时间延后至周一下午",
            "主动提出可在周五答疑时段到实验室当面演示初版结果",
        ],
    },
    "cn_prompt": "由于传感器调试意外延迟，我想申请将实验报告延至周一下午提交，周五答疑时间我可先展示当前结果。",
    "hints": ["sensor calibration", "unexpectedly delayed", "grant an extension", "office hours"],
    "vocab_hints": ["sensor calibration — 传感器调试", "unexpectedly delayed — 意外延迟", "grant an extension — 准许延期", "office hours — 答疑时间"],
    "reference_en": (
        "Because our sensor calibration was unexpectedly delayed, could you grant an extension on the lab report until Monday afternoon? "
        "I would also be happy to demonstrate our preliminary results during Friday office hours."
    ),
    "skeleton_patterns": _EN_EMAIL_SKELETONS,
    "lego_blocks": _EN_EMAIL_SKELETONS,
    "pitfalls_cn": [
        "request/ask for extension 注意不要直接写成 request you extend。",
        "Because 从句后已有主句时，严禁再加 so。",
        "致教授邮件保持礼貌疑问句（Could you ... / Would it be possible ...），避免生硬祈使句。",
    ],
}

_EN_SENTENCE_BUILDER_FALLBACK: list[dict[str, Any]] = [
    {
        "context_en": "What did you ask the lab manager earlier?",
        "prompt_en": "What did you ask the lab manager earlier?",
        "context_cn": "回答同学刚才向实验室管理员问了什么（宾语从句陈述语序 + 时态呼应）",
        "fixed_prefix": "We asked",
        "fixed_suffix": "open.",
        "punctuation": ".",
        "chunks": ["when", "the", "new", "lab", "would", "will"],
        "distractor": "will",
        "answer": "We asked when the new lab would open.",
        "explanation_cn": "主句动词 asked 为一般过去时，宾语从句需遵循时态呼应且保持陈述语序（when + the new lab + would open），剔除时态冲突干扰词 will。",
    },
    {
        "context_en": "Did your team find a spot to rehearse the presentation tonight?",
        "prompt_en": "Did your team find a spot to rehearse the presentation tonight?",
        "context_cn": "回应同学团队是否找到了今晚排练展示的场地（定语从句主谓一致）",
        "fixed_prefix": "We booked",
        "fixed_suffix": "whiteboard.",
        "punctuation": ".",
        "chunks": ["a", "quiet", "room", "that", "has", "a", "have"],
        "distractor": "have",
        "answer": "We booked a quiet room that has a whiteboard.",
        "explanation_cn": "先行词 a quiet room 为单数，关系代词 that 引导的定语从句谓语动词须用单数 has，剔除复数干扰词 have。",
    },
    {
        "context_en": "Do you know Dr. Patel?",
        "prompt_en": "Do you know Dr. Patel?",
        "context_cn": "向同学介绍 Patel 教授是谁（指人定语从句关系代词 who）",
        "fixed_prefix": "She is",
        "fixed_suffix": "essays.",
        "punctuation": ".",
        "chunks": ["the", "professor", "who", "helps", "students", "with", "which"],
        "distractor": "which",
        "answer": "She is the professor who helps students with essays.",
        "explanation_cn": "先行词 the professor 指人，定语从句关系代词须用 who，剔除只能指物的干扰词 which。",
    },
    {
        "context_en": "Hi, welcome to the student center—how can I help you today?",
        "prompt_en": "Hi, welcome to the student center—how can I help you today?",
        "context_cn": "在学生中心向前台询问校园迎新活动的举办地点（间接疑问句陈述语序）",
        "fixed_prefix": "Could you tell me",
        "fixed_suffix": "held?",
        "punctuation": "?",
        "chunks": ["where", "the", "campus", "orientation", "is", "does"],
        "distractor": "does",
        "answer": "Could you tell me where the campus orientation is held?",
        "explanation_cn": "Could you tell me 后接间接疑问句时，where 从句须保持陈述语序（where + 主语 + is held），不可加入多余助动词 does。",
    },
    {
        "context_en": "How was the coding workshop yesterday afternoon?",
        "prompt_en": "How was the coding workshop yesterday afternoon?",
        "context_cn": "回应同学昨天下午编程工作坊的体验（让步状语从句 Although 不与 but 连用）",
        "fixed_prefix": "Although",
        "fixed_suffix": "useful.",
        "punctuation": ".",
        "chunks": ["the", "tasks", "were", "challenging,", "the", "session", "was", "but"],
        "distractor": "but",
        "answer": "Although the tasks were challenging, the session was useful.",
        "explanation_cn": "英文中 Although 引导让步状语从句时，主句不可再加连词 but，剔除中式干扰词 but。",
    },
    {
        "context_en": "What changes could help undergraduates prepare better for final exams?",
        "prompt_en": "What changes could help undergraduates prepare better for final exams?",
        "context_cn": "回应什么改变能帮本科生更好备战期末考（虚拟/假设条件句时态呼应）",
        "fixed_prefix": "If the library",
        "fixed_suffix": "later.",
        "punctuation": ".",
        "chunks": ["remained", "open", "on", "weekends,", "groups", "would", "study", "will"],
        "distractor": "will",
        "answer": "If the library remained open on weekends, groups would study later.",
        "explanation_cn": "表示与现在相反或假设情况的条件句中，从句用一般过去时 remained，主句配 would + 动词原形，剔除时态冲突干扰词 will。",
    },
]


_READING_PASSAGE_ACADEMIC_FALLBACK: list[dict[str, Any]] = [
    {
        "reading_passage": {
            "task_type": "academic_passage",
            "title": "Why Cities Plant Diverse Street Trees",
            "topic_cn": "城市行道树多样性与生态韧性",
            "paragraphs": [
                (
                    "For decades, municipal planners lined city boulevards with a single fast-growing tree species because uniform saplings were inexpensive to purchase and predictable to prune. "
                    "Although those tidy avenues initially created shaded canopies at modest cost, relying on one species left entire neighborhoods vulnerable whenever a specialized beetle or fungal blight arrived. "
                    "Once an outbreak began, pests hopped effortlessly from one identical trunk to the next, stripping blocks of mature shade within a single summer."
                ),
                (
                    "Modern urban foresters now follow diversity guidelines that limit any single tree family to a small share of a district's canopy. "
                    "When oak, maple, and linden trees alternate along residential streets, an insect targeting one host encounters natural barriers rather than an uninterrupted food corridor. "
                    "Field surveys across northern cities also show that mixed street plantings tolerate heat waves and compacted soil better than monocultures, because deep-rooted species stabilize moisture for shallower neighbors. "
                    "Consequently, diverse urban canopies reduce emergency removal expenses while preserving steady cooling benefits for pedestrians."
                ),
                (
                    "To sustain this diversity over several decades, municipal nurseries now cultivate dozens of climate-adapted cultivars rather than relying on three standard varieties. "
                    "Although mixed-species planting schedules require slightly more coordination during spring landscaping, long-term budget audits consistently confirm that diverse boulevards outlive uniform rows and keep neighborhood sidewalks cooler during summer heat."
                ),
            ],
        },
        "reading_quiz": [
            {
                "question_type": "[Factual]",
                "question": "[Factual] Why did city planners originally prefer planting a single tree species along streets?",
                "options": [
                    "Uniform saplings were cheap to buy and easy to maintain predictably",
                    "Single species could resist every regional beetle and fungus",
                    "Mixed plantings always blocked underground power cables",
                    "Homeowners demanded identical leaf colors in every season",
                ],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "uniform saplings were inexpensive to purchase and predictable to prune",
                "explanation_cn": '【考点定位】P1；原文："uniform saplings were inexpensive to purchase and predictable to prune"；因此正确项同义改写为成本低且易维护。',
            },
            {
                "question_type": "[Negative Factual]",
                "question": "[Negative Factual] According to the passage, all of the following are mentioned as benefits of diverse street plantings EXCEPT:",
                "options": [
                    "Eliminating the need for extra coordination during spring planting",
                    "Slowing pests that rely on a single tree host",
                    "Lowering municipal budgets for emergency tree removal",
                    "Keeping urban sidewalks cooler during summer heat",
                ],
                "answer_index": 0,
                "paragraph_ref": "P3",
                "evidence_quote": "mixed-species planting schedules require slightly more coordination during spring landscaping",
                "explanation_cn": '【考点定位】P3；原文："mixed-species planting schedules require slightly more coordination during spring landscaping"；否定事实题中“消除协调需求”与原文相反，其余三项均被原文提及。',
            },
            {
                "question_type": "[Inference]",
                "question": "[Inference] What can be inferred about pests in neighborhoods with mixed tree families?",
                "options": [
                    "They spread more slowly because suitable host trees are spaced apart",
                    "They completely switch their diet to concrete and asphalt",
                    "They only attack shallow-rooted trees during heavy winter snow",
                    "They multiply faster when maples grow beside linden trees",
                ],
                "answer_index": 0,
                "paragraph_ref": "P2",
                "evidence_quote": "an insect targeting one host encounters natural barriers rather than an uninterrupted food corridor",
                "explanation_cn": '【考点定位】P2；原文："an insect targeting one host encounters natural barriers rather than an uninterrupted food corridor"；由此可推断混种会阻碍单一宿主害虫扩散。',
            },
            {
                "question_type": "[Vocabulary]",
                "question": '[Vocabulary] The word "vulnerable" in the first paragraph is closest in meaning to',
                "options": [
                    "exposed to harm",
                    "resistant to drought",
                    "expensive to replace",
                    "difficult to measure",
                ],
                "answer_index": 0,
                "target_word": "vulnerable",
                "paragraph_ref": "P1",
                "evidence_quote": "relying on one species left entire neighborhoods vulnerable whenever a specialized beetle or fungal blight arrived",
                "explanation_cn": '【考点定位】P1；原文："relying on one species left entire neighborhoods vulnerable whenever a specialized beetle or fungal blight arrived"；结合语境指易受虫害与真菌侵害（exposed to harm）。',
            },
        ],
        "writing_blocks": [
            {
                "pattern": "relying on A leaves B vulnerable whenever ...",
                "meaning_cn": "过度依赖 A 会使 B 在……时变得脆弱",
                "example": "Relying on one power source leaves campus servers vulnerable whenever storms hit.",
            },
            {
                "pattern": "encounter natural barriers rather than ...",
                "meaning_cn": "遇到天然屏障，而不是……",
                "example": "Mixed study routines encounter fewer bottlenecks rather than causing burnout.",
            },
            {
                "pattern": "reduce A while preserving B",
                "meaning_cn": "减少 A 的同时保留/维持 B",
                "example": "Automated tests reduce manual debugging costs while preserving code reliability.",
            },
        ],
    },
    {
        "reading_passage": {
            "task_type": "academic_passage",
            "title": "How Spaced Retrieval Strengthens Memory",
            "topic_cn": "间隔提取如何强化长期记忆",
            "paragraphs": [
                (
                    "Many university students prepare for exams by rereading highlighted textbook chapters several times in a single evening. "
                    "Because familiar sentences flow smoothly on the second or third pass, learners often mistake that momentary fluency for durable mastery. "
                    "Cognitive psychologists, however, distinguish between recognition—noticing that material looks familiar—and active retrieval, which requires reconstructing an idea from memory without looking at notes."
                ),
                (
                    "Experiments comparing study schedules show that spacing short retrieval quizzes across several days consistently outperforms massed cramming on delayed tests. "
                    "Waiting until memory traces begin to fade forces the brain to work harder to locate the stored concept, and that extra retrieval effort signals neural pathways to consolidate the information more firmly. "
                    "Even brief, low-stakes self-tests—such as summarizing a lecture paragraph from memory the following morning—build stronger recall than passive review sessions lasting twice as long."
                ),
                (
                    "Importantly, effective retrieval practice does not require complex software or lengthy mock examinations during busy academic weeks. "
                    "Students who close their textbooks for five minutes after each reading block, jot down three core principles from memory, and immediately verify subtle gaps against their notes develop more durable comprehension across cumulative science and engineering courses."
                ),
            ],
        },
        "reading_quiz": [
            {
                "question_type": "[Factual]",
                "question": "[Factual] Why do students often overestimate how well they know material after rereading notes?",
                "options": [
                    "Smooth recognition during repeated passes feels like lasting mastery",
                    "Highlighted chapters remove all complex technical definitions",
                    "Exams usually repeat textbook paragraphs word for word",
                    "Passive reading doubles the speed of neural consolidation",
                ],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "learners often mistake that momentary fluency for durable mastery",
                "explanation_cn": '【考点定位】P1；原文："learners often mistake that momentary fluency for durable mastery"；指出学习者易将反复阅读的短暂流畅感误判为长期掌握。',
            },
            {
                "question_type": "[Negative Factual]",
                "question": "[Negative Factual] According to the passage, all of the following are true of active retrieval EXCEPT:",
                "options": [
                    "It depends on specialized software and full-length mock exams",
                    "It requires reconstructing ideas from memory instead of rereading",
                    "It prompts neural pathways to store concepts more securely",
                    "It outperforms massed cramming on delayed academic exams",
                ],
                "answer_index": 0,
                "paragraph_ref": "P3",
                "evidence_quote": "effective retrieval practice does not require complex software or lengthy mock examinations during busy academic weeks",
                "explanation_cn": '【考点定位】P3；原文："effective retrieval practice does not require complex software or lengthy mock examinations during busy academic weeks"；因此“依赖专门软件和冗长模考”与原文矛盾。',
            },
            {
                "question_type": "[Inference]",
                "question": "[Inference] What does the passage imply about a study method that feels effortless?",
                "options": [
                    "It may produce weaker long-term retention than effortful recall",
                    "It works best only when combined with overnight cramming",
                    "It eliminates the need for morning lecture summaries",
                    "It guarantees higher scores on delayed cumulative exams",
                ],
                "answer_index": 0,
                "paragraph_ref": "P2",
                "evidence_quote": "forces the brain to work harder to locate the stored concept, and that extra retrieval effort signals neural pathways to consolidate",
                "explanation_cn": '【考点定位】P2；原文："forces the brain to work harder to locate the stored concept, and that extra retrieval effort signals neural pathways to consolidate"；推断缺乏提取费力的轻松方式留存更弱。',
            },
            {
                "question_type": "[Vocabulary]",
                "question": '[Vocabulary] The word "consolidate" in the second paragraph is closest in meaning to',
                "options": [
                    "strengthen",
                    "erase",
                    "postpone",
                    "divide",
                ],
                "answer_index": 0,
                "target_word": "consolidate",
                "paragraph_ref": "P2",
                "evidence_quote": "extra retrieval effort signals neural pathways to consolidate the information more firmly",
                "explanation_cn": '【考点定位】P2；原文："extra retrieval effort signals neural pathways to consolidate the information more firmly"；搭配 more firmly，词义为强化巩固（strengthen）。',
            },
        ],
        "writing_blocks": [
            {
                "pattern": "mistake A for B",
                "meaning_cn": "把 A 误认为是 B",
                "example": "Beginners often mistake passive familiarity for active writing fluency.",
            },
            {
                "pattern": "distinguish between A and B",
                "meaning_cn": "区分 A 与 B",
                "example": "Good feedback helps learners distinguish between minor typos and grammar bugs.",
            },
            {
                "pattern": "outperform A on B",
                "meaning_cn": "在 B 方面表现优于 A",
                "example": "Short daily reviews outperform weekend cramming on cumulative tests.",
            },
        ],
    },
    {
        "reading_passage": {
            "task_type": "academic_passage",
            "title": "Passive Cooling in Desert Architecture",
            "topic_cn": "沙漠建筑的被动降温智慧",
            "paragraphs": [
                (
                    "Long before electric air conditioning existed, builders in arid regions designed thick-walled courtyard homes that stayed remarkably cool through scorching afternoons. "
                    "Dense mud-brick walls absorb solar heat slowly during daylight hours, delaying warmth from reaching interior rooms until late evening. "
                    "Once desert temperatures drop sharply after sunset, cool night air circulates through shaded central courtyards and flushes accumulated heat upward through high roof vents."
                ),
                (
                    "Contemporary architects are adapting these passive cooling principles for modern university buildings and low-energy housing across sun-drenched regions. "
                    "By combining high-mass interior stone floors with automated night-flush louvers, designers substantially reduce peak daytime cooling loads without relying exclusively on heavy mechanical chillers. "
                    "Although passive features alone cannot replace active air conditioning in every humid coastal climate, pairing traditional thermal mass with smart evening ventilation cuts campus electricity demand reliably throughout dry seasons."
                ),
                (
                    "Recent campus retrofits in arid cities demonstrate how simple architectural geometry complements modern sensors without raising maintenance burdens. "
                    "Shaded exterior walkways, reflective light-colored roofs, and narrow cross-ventilation shafts work together to stabilize indoor studio temperatures throughout long summer semesters while keeping energy bills remarkably low for facility managers."
                ),
            ],
        },
        "reading_quiz": [
            {
                "question_type": "[Factual]",
                "question": "[Factual] How do thick mud-brick walls help keep desert interiors comfortable during the day?",
                "options": [
                    "They absorb heat slowly and delay warmth from entering rooms",
                    "They reflect all sunlight away using polished metal panels",
                    "They trap humid indoor air inside sealed basement vaults",
                    "They generate cool breezes with electric roof fans",
                ],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "Dense mud-brick walls absorb solar heat slowly during daylight hours, delaying warmth from reaching interior rooms",
                "explanation_cn": '【考点定位】P1；原文："Dense mud-brick walls absorb solar heat slowly during daylight hours, delaying warmth from reaching interior rooms"；直接对应正确项。',
            },
            {
                "question_type": "[Negative Factual]",
                "question": "[Negative Factual] Which of the following is NOT true about passive architectural cooling according to the passage?",
                "options": [
                    "It can completely replace electric cooling in every humid coastal city",
                    "It pairs thermal mass floors with automated night ventilation louvers",
                    "It uses shaded exterior walkways and light-colored roofs",
                    "It cuts university cooling electricity demand during dry seasons",
                ],
                "answer_index": 0,
                "paragraph_ref": "P2",
                "evidence_quote": "passive features alone cannot replace active air conditioning in every humid coastal climate",
                "explanation_cn": '【考点定位】P2；原文："passive features alone cannot replace active air conditioning in every humid coastal climate"；因此“可完全替代电力空调”与原文相反。',
            },
            {
                "question_type": "[Inference]",
                "question": "[Inference] Where are passive thermal-mass techniques likely to be LESS effective on their own?",
                "options": [
                    "In humid climates where nights stay warm and damp",
                    "In dry regions with sharp temperature drops after sunset",
                    "In campus buildings equipped with automated roof vents",
                    "In courtyard designs featuring shaded central patios",
                ],
                "answer_index": 0,
                "paragraph_ref": "P2",
                "evidence_quote": "passive features alone cannot replace active air conditioning in every humid coastal climate",
                "explanation_cn": '【考点定位】P2；原文："passive features alone cannot replace active air conditioning in every humid coastal climate"；由此可推断其在潮湿气候中单独效果有限。',
            },
            {
                "question_type": "[Vocabulary]",
                "question": '[Vocabulary] The word "flushes" in the first paragraph is closest in meaning to',
                "options": [
                    "drives out",
                    "freezes over",
                    "seals inside",
                    "breaks apart",
                ],
                "answer_index": 0,
                "target_word": "flushes",
                "paragraph_ref": "P1",
                "evidence_quote": "cool night air circulates through shaded central courtyards and flushes accumulated heat upward through high roof vents",
                "explanation_cn": '【考点定位】P1；原文："cool night air circulates through shaded central courtyards and flushes accumulated heat upward through high roof vents"；此处表示排出（drives out）。',
            },
        ],
        "writing_blocks": [
            {
                "pattern": "delay A from reaching B until ...",
                "meaning_cn": "延迟 A 到达 B，直到……",
                "example": "Clear checklists delay careless mistakes from reaching final drafts.",
            },
            {
                "pattern": "without relying exclusively on ...",
                "meaning_cn": "不必完全依赖于……",
                "example": "Students improve listening speed without relying exclusively on subtitles.",
            },
            {
                "pattern": "pair A with B to cut ...",
                "meaning_cn": "将 A 与 B 结合以削减/降低……",
                "example": "Pairing short mock drills with error logs cuts careless grammar bugs quickly.",
            },
        ],
    },
]


# Deduplicate default reading_quiz / writing_blocks across _ENGLISH_FALLBACK_BANK from the canonical academic bundles.
for _en_idx, _en_entry in enumerate(_ENGLISH_FALLBACK_BANK):
    _rd_bundle = _READING_PASSAGE_ACADEMIC_FALLBACK[_en_idx % len(_READING_PASSAGE_ACADEMIC_FALLBACK)]
    _en_entry.setdefault("reading_quiz", _rd_bundle["reading_quiz"])
    _en_entry.setdefault("writing_blocks", _rd_bundle["writing_blocks"])

_READING_PASSAGE_DAILY_LIFE_FALLBACK: list[dict[str, Any]] = [
    {
        "reading_passage": {
            "task_type": "daily_life",
            "title": "Campus Daily Reading · 校园邮件与图书馆通知",
            "topic_cn": "实验室邮件通知与图书馆夜间预约",
            "texts": [
                {
                    "id": "T1",
                    "kind_label": "校园邮件",
                    "title": "CS105 Lab Room Update",
                    "meta": "From: Teaching Assistant Lin · Wed 09:15",
                    "body": (
                        "Hi everyone, our Friday afternoon CS105 programming lab has moved from Room 204 to Room 312 in the North Engineering Building because facilities crews are replacing faulty network switches on the second floor. "
                        "All lab workstations in Room 312 already have the Python compiler and starter files installed, so you do not need to bring personal laptops. "
                        "Please arrive ten minutes early to pick up your updated attendance card before the quiz begins."
                    ),
                },
                {
                    "id": "T2",
                    "kind_label": "服务公告",
                    "title": "Science Library Quiet Pod Hours",
                    "meta": "Campus Library Operations · Valid This Month",
                    "body": (
                        "Starting Monday, individual quiet study pods on the fourth floor of the Science Library will stay open until 11:30 p.m. on weekdays. "
                        "Students may reserve up to two consecutive hours per day through the campus portal using their student ID. "
                        "Unclaimed reservations are automatically released fifteen minutes after the slot start time, and hot drinks remain allowed only in spill-proof tumblers."
                    ),
                },
            ],
        },
        "reading_quiz": [
            {
                "question_type": "[Main Idea]",
                "question": "[Main Idea] What is the main purpose of the email in Text 1?",
                "options": [
                    "To inform students of a temporary room change for Friday's lab",
                    "To cancel all CS105 programming quizzes for the month",
                    "To require every student to purchase a new network switch",
                    "To announce extra office hours on the second floor",
                ],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "our Friday afternoon CS105 programming lab has moved from Room 204 to Room 312",
                "explanation_cn": '【考点定位】T1；原文："our Friday afternoon CS105 programming lab has moved from Room 204 to Room 312"；主旨是通知实验课临时更换教室。',
            },
            {
                "question_type": "[Factual]",
                "question": "[Factual] According to Text 1, why is it unnecessary for students to bring personal laptops?",
                "options": [
                    "The new room's computers already contain the required software and starter files",
                    "The Friday session will be a paper-only group discussion",
                    "Personal laptops cannot connect to North Engineering power outlets",
                    "The teaching assistant will distribute printed code booklets instead",
                ],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "workstations in Room 312 already have the Python compiler and starter files installed",
                "explanation_cn": '【考点定位】T1；原文："workstations in Room 312 already have the Python compiler and starter files installed"；对应“已预装所需软件和起始文件”。',
            },
            {
                "question_type": "[Factual]",
                "question": "[Factual] Under the policy in Text 2, what happens if a student arrives 20 minutes late for a pod booking?",
                "options": [
                    "The reservation is released because the 15-minute grace period has passed",
                    "The student receives an extra two hours added to the next day",
                    "The fourth floor locks automatically at 11:30 a.m.",
                    "A librarian holds the booth for the entire evening",
                ],
                "answer_index": 0,
                "paragraph_ref": "P2",
                "evidence_quote": "Unclaimed reservations are automatically released fifteen minutes after the slot start time",
                "explanation_cn": '【考点定位】T2；原文："Unclaimed reservations are automatically released fifteen minutes after the slot start time"；迟到 20 分钟已超 15 分钟宽限期，预约会被释放。',
            },
            {
                "question_type": "[Inference]",
                "question": "[Inference] What can be inferred about bringing an open paper coffee cup into the fourth-floor pods?",
                "options": [
                    "It is prohibited because hot drinks require spill-proof tumblers",
                    "It is encouraged during late-night weekday study blocks",
                    "It is permitted only for students booking two consecutive hours",
                    "It is allowed until 11:30 p.m. near the portal kiosk",
                ],
                "answer_index": 0,
                "paragraph_ref": "P2",
                "evidence_quote": "hot drinks remain allowed only in spill-proof tumblers",
                "explanation_cn": '【考点定位】T2；原文："hot drinks remain allowed only in spill-proof tumblers"；由此可推断敞口纸杯被禁止。',
            },
        ],
        "writing_blocks": [
            {
                "pattern": "reserve up to + N + hours per day",
                "meaning_cn": "每天最多预约 N 小时",
                "example": "Team members may reserve up to two hours per day in the media lab.",
            },
            {
                "pattern": "automatically released + time + after ...",
                "meaning_cn": "在……之后自动释放",
                "example": "Unused seminar seats are automatically released ten minutes after start time.",
            },
            {
                "pattern": "already have A installed, so ...",
                "meaning_cn": "已经预先安装了 A，因此……",
                "example": "Campus desktops already have the testing tools installed, so setup takes seconds.",
            },
        ],
    },
    {
        "reading_passage": {
            "task_type": "daily_life",
            "title": "Campus Daily Reading · 校车改线公告与社团招募",
            "topic_cn": "校园接驳车通知与编程工作坊海报",
            "texts": [
                {
                    "id": "T1",
                    "kind_label": "交通公告",
                    "title": "West Gate Shuttle Route Detour",
                    "meta": "Campus Transit Office · Oct 12–16",
                    "body": (
                        "Due to water-pipe repairs near West Gate, the Blue Loop campus shuttle will skip the Dormitory B stop from Monday through Friday next week. "
                        "Riders from Dormitory B should walk three minutes south to the Athletics Center shelter, where buses will depart every twelve minutes between 7:30 a.m. and 9:30 p.m. "
                        "Weekend shuttle routes will resume normal stops on Saturday morning."
                    ),
                },
                {
                    "id": "T2",
                    "kind_label": "活动海报",
                    "title": "Beginner Git & Debugging Workshop",
                    "meta": "CS Student Association · Thursday 18:30 · Hall B102",
                    "body": (
                        "Join our 60-minute hands-on workshop covering Git branching, merge conflicts, and quick terminal debugging tricks for first-year students. "
                        "No prior version-control experience is required, and free pizza will be served at 18:15 outside Hall B102. "
                        "Because seating is limited to forty participants, please scan the QR code on the club board to register before Wednesday noon."
                    ),
                },
            ],
        },
        "reading_quiz": [
            {
                "question_type": "[Factual]",
                "question": "[Factual] Why will the Blue Loop shuttle skip Dormitory B next week?",
                "options": [
                    "Water-pipe repairs are taking place near West Gate",
                    "Dormitory B is closed for autumn break",
                    "The Athletics Center shelter is under construction",
                    "Saturday buses are replacing all weekday routes",
                ],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "Due to water-pipe repairs near West Gate, the Blue Loop campus shuttle will skip the Dormitory B stop",
                "explanation_cn": '【考点定位】T1；原文："Due to water-pipe repairs near West Gate, the Blue Loop campus shuttle will skip the Dormitory B stop"；直接说明停靠取消原因。',
            },
            {
                "question_type": "[Inference]",
                "question": "[Inference] Which stop should a Dormitory B resident use on Tuesday morning at 8:00 a.m.?",
                "options": [
                    "The Athletics Center shelter south of the dorm",
                    "The regular Dormitory B curb",
                    "The Hall B102 basement entrance",
                    "The West Gate pipe repair zone",
                ],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "walk three minutes south to the Athletics Center shelter, where buses will depart every twelve minutes",
                "explanation_cn": '【考点定位】T1；原文："walk three minutes south to the Athletics Center shelter, where buses will depart every twelve minutes"；周二处于改线期，应去南侧候车亭乘车。',
            },
            {
                "question_type": "[Main Idea]",
                "question": "[Main Idea] Who is the workshop in Text 2 primarily designed for?",
                "options": [
                    "First-year students new to Git and debugging",
                    "Graduate researchers presenting published compiler design papers",
                    "Shuttle drivers practicing campus transit navigation software",
                    "Senior engineers leading advanced operating-system kernel reviews",
                ],
                "answer_index": 0,
                "paragraph_ref": "P2",
                "evidence_quote": "for first-year students. No prior version-control experience is required",
                "explanation_cn": '【考点定位】T2；原文："for first-year students. No prior version-control experience is required"；面向零经验大一新生。',
            },
            {
                "question_type": "[Factual]",
                "question": "[Factual] What must students do before Wednesday noon if they want to attend the workshop?",
                "options": [
                    "Register via the QR code because seats are capped at forty",
                    "Submit a completed merge-conflict project in advance",
                    "Arrive at Hall B102 at 7:30 a.m. for a placement test",
                    "Pay a small fee to cover pizza outside the hall",
                ],
                "answer_index": 0,
                "paragraph_ref": "P2",
                "evidence_quote": "seating is limited to forty participants, please scan the QR code on the club board to register before Wednesday noon",
                "explanation_cn": '【考点定位】T2；原文："seating is limited to forty participants, please scan the QR code on the club board to register before Wednesday noon"；直接对应正确项。',
            },
        ],
        "writing_blocks": [
            {
                "pattern": "Due to + noun phrase, A will skip / postpone ...",
                "meaning_cn": "由于……，A 将跳过/推迟……",
                "example": "Due to lab maintenance, the afternoon session will move online.",
            },
            {
                "pattern": "No prior ... experience is required",
                "meaning_cn": "无需事先具备……经验",
                "example": "No prior coding experience is required for the introductory workshop.",
            },
            {
                "pattern": "Because seating is limited to ..., please ...",
                "meaning_cn": "由于名额限制在……，请……",
                "example": "Because lab spots are limited to twenty students, please sign up early.",
            },
        ],
    },
    {
        "reading_passage": {
            "task_type": "daily_life",
            "title": "Campus Daily Reading · 创客工坊储物柜与班车调整",
            "topic_cn": "工坊储物柜登记规则与夜间实验班车通知",
            "texts": [
                {
                    "id": "T1",
                    "kind_label": "工坊通知",
                    "title": "Makerspace Locker Renewal",
                    "meta": "Engineering Commons · Due Friday 17:00",
                    "body": (
                        "All students currently using project lockers inside the Engineering Makerspace must renew their tag online by Friday at 5:00 p.m. "
                        "Lockers without a renewed tag will be cleared on Monday morning so incoming robotics teams can store equipment before midterms. "
                        "Removed items will be held at the front reception desk for fourteen days, after which unclaimed components will be donated to the open parts bin."
                    ),
                },
                {
                    "id": "T2",
                    "kind_label": "日程公告",
                    "title": "Late-Night Lab Safe Ride Extension",
                    "meta": "Campus Safety Office · Effective Next Monday",
                    "body": (
                        "Starting next Monday, the evening Safe Ride van service will extend its final departure from the Science Quad from 10:30 p.m. to midnight on Tuesdays and Thursdays. "
                        "Students must display a valid campus ID when boarding and may request a drop-off at any residence hall within two miles of campus. "
                        "Please note that Friday and weekend hours remain unchanged."
                    ),
                },
            ],
        },
        "reading_quiz": [
            {
                "question_type": "[Main Idea]",
                "question": "[Main Idea] What is the primary purpose of the notice in Text 1?",
                "options": [
                    "To remind students to renew locker tags before Monday's clearing",
                    "To close the Engineering Makerspace during midterm week",
                    "To charge robotics teams a deposit for project lockers",
                    "To relocate the front reception desk to a new building",
                ],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "must renew their tag online by Friday at 5:00 p.m. Lockers without a renewed tag will be cleared on Monday morning",
                "explanation_cn": '【考点定位】T1；原文："must renew their tag online by Friday at 5:00 p.m. Lockers without a renewed tag will be cleared on Monday morning"；核心目的是提醒学生按期续期储物柜标签。',
            },
            {
                "question_type": "[Factual]",
                "question": "[Factual] What happens to items removed from unrenewed lockers after two weeks?",
                "options": [
                    "Unclaimed components go to the shared parts collection",
                    "They are mailed directly to the student's residence hall",
                    "They remain locked in the makerspace until next term",
                    "They are discarded immediately on Monday afternoon",
                ],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "Removed items will be held at the front reception desk for fourteen days, after which unclaimed components will be donated to the open parts bin",
                "explanation_cn": '【考点定位】T1；原文："Removed items will be held at the front reception desk for fourteen days, after which unclaimed components will be donated to the open parts bin"；14 天后未认领物资会捐入开放零件箱。',
            },
            {
                "question_type": "[Factual]",
                "question": "[Factual] Which evenings will have the later midnight Safe Ride departure?",
                "options": [
                    "Tuesday and Thursday nights only",
                    "Every weekday from Monday through Friday",
                    "Saturday and Sunday evenings near midterms",
                    "Monday and Wednesday nights at the reception desk",
                ],
                "answer_index": 0,
                "paragraph_ref": "P2",
                "evidence_quote": "from 10:30 p.m. to midnight on Tuesdays and Thursdays",
                "explanation_cn": '【考点定位】T2；原文："from 10:30 p.m. to midnight on Tuesdays and Thursdays"；仅周二和周四延长至午夜。',
            },
            {
                "question_type": "[Inference]",
                "question": "[Inference] What can be inferred about a student leaving the Science Quad at 11:15 p.m. on a Friday?",
                "options": [
                    "The Safe Ride van will no longer be running under the updated schedule",
                    "The student can board the midnight van without showing a campus ID",
                    "The van will stop at the makerspace instead of residence halls",
                    "The updated service covers off-campus apartments five miles away",
                ],
                "answer_index": 0,
                "paragraph_ref": "P2",
                "evidence_quote": "Friday and weekend hours remain unchanged",
                "explanation_cn": '【考点定位】T2；原文："Friday and weekend hours remain unchanged"；周五末班仍为 10:30 p.m.，因此 11:15 p.m. 已无班车。',
            },
        ],
        "writing_blocks": [
            {
                "pattern": "must renew ... by + time",
                "meaning_cn": "必须在……之前完成续期",
                "example": "Lab members must renew their safety badges by Friday afternoon.",
            },
            {
                "pattern": "will be held at ... for N days, after which ...",
                "meaning_cn": "将在……暂存 N 天，之后……",
                "example": "Lost keys will be held at the front desk for seven days, after which they are logged.",
            },
            {
                "pattern": "extend ... from A to B",
                "meaning_cn": "将……从 A 延长至 B",
                "example": "The library decided to extend weekday opening hours from nine to eleven.",
            },
        ],
    },
    {
        "reading_passage": {
            "task_type": "daily_life",
            "title": "Campus Daily Reading · 学术海报展邮件与研讨室预约",
            "topic_cn": "本科生科研海报提交邮件与图书馆讨论室规定",
            "texts": [
                {
                    "id": "T1",
                    "kind_label": "学术邮件",
                    "title": "Undergraduate Poster Printing Deadline",
                    "meta": "From: Research Coordinator Sato · Mon 14:20",
                    "body": (
                        "Thank you for registering for next week's Undergraduate Research Showcase. "
                        "To receive free large-format printing from the campus media center, upload your final PDF poster before Wednesday at 6:00 p.m. "
                        "Files submitted after that deadline can still be displayed at the showcase, but teams will need to pay $18 per sheet at a local print shop."
                    ),
                },
                {
                    "id": "T2",
                    "kind_label": "使用须知",
                    "title": "Group Study Room Policy Update",
                    "meta": "Main Library Desk · Fall Semester",
                    "body": (
                        "Second-floor group study rooms are reserved strictly for teams of three to six students working on course assignments or presentations. "
                        "Pairs or individual students may use the open tables on the third floor instead. "
                        "Groups may check out dry-erase markers from the main desk with a student ID and must erase all whiteboards before departing."
                    ),
                },
            ],
        },
        "reading_quiz": [
            {
                "question_type": "[Main Idea]",
                "question": "[Main Idea] What is the main purpose of the email in Text 1?",
                "options": [
                    "To explain the deadline for free research poster printing",
                    "To cancel the Undergraduate Research Showcase this semester",
                    "To announce a new fee for registering student teams",
                    "To ask students to print extra handouts for the library desk",
                ],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "To receive free large-format printing from the campus media center, upload your final PDF poster before Wednesday at 6:00 p.m.",
                "explanation_cn": '【考点定位】T1；原文："To receive free large-format printing from the campus media center, upload your final PDF poster before Wednesday at 6:00 p.m."；说明免费打印海报的截止时间。',
            },
            {
                "question_type": "[Factual]",
                "question": "[Factual] What option do teams have if they finish their PDF poster after Wednesday at 6:00 p.m.?",
                "options": [
                    "They may still participate by printing locally for a fee per sheet",
                    "They receive free printing if they visit the coordinator in person",
                    "They are automatically removed from next week's showcase list",
                    "They can submit paper sketches instead of printed posters",
                ],
                "answer_index": 0,
                "paragraph_ref": "P1",
                "evidence_quote": "Files submitted after that deadline can still be displayed at the showcase, but teams will need to pay $18 per sheet at a local print shop",
                "explanation_cn": '【考点定位】T1；原文："Files submitted after that deadline can still be displayed at the showcase, but teams will need to pay $18 per sheet at a local print shop"；仍可参展但需自费打印。',
            },
            {
                "question_type": "[Factual]",
                "question": "[Factual] What is the minimum group size required to book a second-floor study room?",
                "options": [
                    "Three students working on coursework together",
                    "Two students rehearsing a short presentation",
                    "One student carrying a valid campus ID",
                    "Six students enrolled in the same major",
                ],
                "answer_index": 0,
                "paragraph_ref": "P2",
                "evidence_quote": "reserved strictly for teams of three to six students",
                "explanation_cn": '【考点定位】T2；原文："reserved strictly for teams of three to six students"；至少需要 3 名学生。',
            },
            {
                "question_type": "[Inference]",
                "question": "[Inference] Where should two partners preparing slides together plan to sit?",
                "options": [
                    "At the open tables located on the third floor",
                    "Inside a reserved second-floor group study room",
                    "At the campus media center printing counter",
                    "Behind the main library check-out desk",
                ],
                "answer_index": 0,
                "paragraph_ref": "P2",
                "evidence_quote": "Pairs or individual students may use the open tables on the third floor instead",
                "explanation_cn": '【考点定位】T2；原文："Pairs or individual students may use the open tables on the third floor instead"；两人组合应使用三楼开放桌面。',
            },
        ],
        "writing_blocks": [
            {
                "pattern": "To receive ..., upload / submit ... before + time",
                "meaning_cn": "如需获得……，请在……前上传/提交……",
                "example": "To receive feedback before the draft review, upload your outline by Tuesday.",
            },
            {
                "pattern": "reserved strictly for ...",
                "meaning_cn": "仅限……预约使用",
                "example": "The quiet lab is reserved strictly for graduate thesis experiments.",
            },
            {
                "pattern": "must ... before departing",
                "meaning_cn": "离开前必须……",
                "example": "All lab groups must power down the monitors before departing.",
            },
        ],
    },
]


_SPEAKING_INTERVIEW_FALLBACK: list[dict[str, Any]] = [
    {
        "topic_en": "Digital Study Tools & Focus Habits",
        "topic_cn": "数字学习工具与专注习惯",
        "questions": [
            {
                "id": 1,
                "question_en": "How do you usually organize your daily study schedule during a busy semester?",
                "intent_cn": "开场个人习惯描述（具体工具 + 1 个真实做法）",
                "sample_points_cn": [
                    "先直接给出习惯：用极简清单把大任务拆成 25 分钟小块",
                    "举 1 个日常场景：每天早晚固定复习英语与日语短句",
                ],
            },
            {
                "id": 2,
                "question_en": "Do you prefer taking notes by hand or typing on a laptop in class, and why?",
                "intent_cn": "明确偏好二选一 + 1～2 条对比理由",
                "sample_points_cn": [
                    "立场清晰：课堂偏爱手写框架，课后再整理成电子复习卡片",
                    "理由落地：手写减少屏幕弹窗分心，便于画图理清逻辑",
                ],
            },
            {
                "id": 3,
                "question_en": "What drawback can constant smartphone notifications create when students work on difficult assignments?",
                "intent_cn": "分析负面影响与因果链条（attention / context switch）",
                "sample_points_cn": [
                    "核心问题：频繁切屏打断工作记忆，恢复专注需要好几分钟",
                    "简单对策：开启专注模式或把手机放远能明显提升效率",
                ],
            },
            {
                "id": 4,
                "question_en": "Should universities design digital study platforms with fewer distracting social features?",
                "intent_cn": "政策/宏观观点表态 + 平衡利弊",
                "sample_points_cn": [
                    "支持简洁设计：学习平台应优先服务阅读、自测与反馈",
                    "留有余地：保留必要的课程答疑区，但关闭无意义的排行提醒",
                ],
            },
        ],
    },
    {
        "topic_en": "Campus Spaces & Team Collaboration",
        "topic_cn": "校园空间利用与团队协作",
        "questions": [
            {
                "id": 1,
                "question_en": "Where on campus do you get your best individual study work done?",
                "intent_cn": "开场具体场景描写（地点 + 原因）",
                "sample_points_cn": [
                    "点出具体地点：图书馆安静自习区或早晨的空教室",
                    "说明原因：光线柔和、桌面整洁且周围同学都在专注学习",
                ],
            },
            {
                "id": 2,
                "question_en": "When working on a coding or lab project, do you like pairing with one partner or a larger team?",
                "intent_cn": "偏好比较（两人结对 vs 多人小组）",
                "sample_points_cn": [
                    "偏向两人或 3 人小组：沟通成本低、分工明确不易甩锅",
                    "补充好处：互相 review 代码更容易发现隐蔽逻辑漏洞",
                ],
            },
            {
                "id": 3,
                "question_en": "Why do some student group meetings waste time instead of solving real problems?",
                "intent_cn": "拆解常见团队痛点（缺议程 / 职责不清）",
                "sample_points_cn": [
                    "原因一：开会前没有明确议程和截止时间",
                    "原因二：缺乏书面记录，会后大家对下一步分工理解不一致",
                ],
            },
            {
                "id": 4,
                "question_en": "If your university renovated one campus building, what kind of learning space should it add first?",
                "intent_cn": "校园建设建议（平衡个人安静区与讨论隔间）",
                "sample_points_cn": [
                    "核心建议：增设带白板和隔音门的小型预约讨论舱",
                    "补充价值：既不打扰静音自习区，又能满足小组临时碰头",
                ],
            },
        ],
    },
]


_SPEAKING_REPEAT_FALLBACK_BANK: list[list[str]] = [
    [
        "Please return the lab key.",
        "The library closes at ten tonight.",
        "You can reserve a study room online.",
        "Remember to bring your student card to the desk.",
        "Our software team meets in room three every Thursday afternoon.",
        "If the projector stops working, please call the media support office.",
        "Because server maintenance starts at six, please back up your project files before leaving.",
    ],
    [
        "The bus leaves in five minutes.",
        "Submit your lab report before Friday.",
        "Free coffee is available near the entrance.",
        "Please mute your microphone during the online seminar.",
        "Students can borrow laptops for three hours at the main counter.",
        "When you finish the experiment, store the sensors inside the blue cabinet.",
        "Before choosing a research lab, read two recent papers from the faculty members.",
    ],
    [
        "Keep the hallway clear today.",
        "Our seminar moved to room twelve.",
        "Check the whiteboard for the new deadline.",
        "Please sign the attendance sheet before you sit down.",
        "You may ask the teaching assistant for help during office hours.",
        "Parking permits must be renewed online before the start of next semester.",
        "Although the first draft looks clear, we should add stronger data to support the claim.",
    ],
    [
        "Print your slides in black.",
        "Lunch is served until two thirty.",
        "Wear safety glasses inside the workshop room.",
        "The shuttle stops right behind the science building.",
        "Make sure every chart in your paper has a clear title.",
        "If you miss the workshop today, watch the recorded video later this week.",
        "During the exchange program in Tokyo, students can join weekly laboratory reading groups.",
    ],
]
