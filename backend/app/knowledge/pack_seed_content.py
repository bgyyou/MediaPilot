"""Sanitized 5-category cold-start seed content for Domain Pack v2 (`backend/app/knowledge/pack_seed_content.py`).

All documents are 100% desensitized synthetic open-source demo copy with zero real client
records, zero private contact details, and zero cross-pack copy leakage.
"""

from __future__ import annotations

from app.knowledge.parent_store import ParentIngestRequest

_DEFAULT_SAFE_REPLACEMENTS: dict[str, str] = {
    "全网第一": "一线实测验证",
    "全国第一": "多场景实测验证",
    "行业第一": "深耕垂直场景",
    "全网最低": "成本构成透明可核",
    "国家级": "工业生产标准",
    "绝对领先": "在真实边界内验证",
    "世界第一": "一线实操验证",
    "百分百保底": "在真实业务边界内核算",
    "100%有效": "经真实交付验证",
    "百分百有效": "经真实交付验证",
    "稳赚不赔": "算清投入产出与真实风险",
    "零风险回本": "测算回本周期并保留风险提示",
    "保证翻倍": "按真实数据分档评估",
    "躺赚": "算清真实投入产出与执行成本",
    "加我微信": "看主页公开案例",
    "加微信": "看主页公开案例",
    "私信发微信号": "对照公开样表自查",
    "扫码进群": "结合业务单据核对",
    "威信同号": "看主页公开案例",
    "V我领资料": "查看公开资料清单",
    "开除所有会计": "把财务从重复核表里解放出来",
    "裁掉整个财务部": "减轻财务月底重复对账负担",
    "免人工签字直接打款": "保留主管签字终审放行",
    "100%零差错免复核": "异常标红交人工复核",
    "永不出错": "通过规则校验收敛误差",
    "反向传播梯度": "按真实业务规则核算",
    "注意力权重矩阵": "按单据字段逐项核对",
    "余弦相似度归一化": "按历史成交单据比对",
    "LoRA秩分解参数": "按行业通用账本规则",
    "绝对零幻觉": "通过状态机与回归评测收敛误差",
    "100%无需人类监督": "关键节点保留人机协同确认",
    "秒杀所有人类专家": "在明确边界内辅助业务判断",
    "百分百全网最强模型": "经真实评测集验证",
    "破解滑块验证码": "遵守平台合规采集规范",
    "绕过登录风控墙": "通过公开接口合规获取",
    "免扫码批量抓包": "使用公开数据接口",
    "群控自动养号": "真实人工运营账号",
    "保本高息": "按官方条款区分保证与非保证利益",
    "保证百分百实现分红": "历史分红实现率公开可查，不构成未来保证",
    "签单返佣": "提供合规条款对比与理赔流程梳理",
    "返还保费": "依约履行保单保障条款",
    "退保无损失": "按合同说明退保价值与冷静期规则",
    "无牌跨境招揽": "严格在持牌辖区合规范围内开展",
    "虚拟仓冒充本土": "如实披露头程与海外仓真实发货时效",
    "百分百防封店": "遵守目标市场平台合规政策",
    "包上首页爆单": "优化海外仓动销周转率",
    "躺赚美金": "细算头程海运与尾程净利账",
    "刷单测评包过": "积累真实买家履约评价",
    "零风险高回报": "客观评估期限结构与流动性风险",
    "保本保收益": "区分保证现金价值与非保证分红口径",
    "稳赚七厘": "过往分红实现率不代表未来表现",
    "稳赚八厘": "过往分红实现率不代表未来表现",
    "私下返佣": "透明合规持牌咨询",
    "送机票返保费": "合规披露持牌服务范围",
    "保证收益稳拿": "按合同披露保证与非保证利益结构",
    "演示收益必达": "按官方披露口径说明历史实现率",
    "年化稳超十厘": "参考历史披露，不构成未来收益承诺",
    "复利翻倍稳赚": "按长期现金流与风险承受力评估",
    "保本保息": "以持牌机构合同保证条款为准",
    "保本": "区分保证与非保证利益结构",
    "代签保单": "本人亲签并完成持牌顾问面谈",
    "无牌代办": "经由持牌机构合规办理",
    "返点机票": "合规披露持牌服务范围",
    "境外开户一条龙": "按属地监管要求合规办理",
    "虚假本地发货": "如实披露头程与海外仓真实发货时效",
    "隔日必达本土仓": "按真实海外仓签收时效披露",
    "瞒报关税": "按目标市场海关规定如实申报",
    "低报货值避税": "按实际成交价如实申报",
    "刷评操控排名": "合规积累真实买家评价",
    "霸屏首页包排名": "优化产品力与真实履约评分",
}


def _sr(*patterns: str) -> dict[str, str]:
    return {p: _DEFAULT_SAFE_REPLACEMENTS.get(p, "按官方口径如实核对") for p in patterns}


def extra_seed_documents() -> list[ParentIngestRequest]:
    docs: list[ParentIngestRequest] = [
        # =====================================================================
        # PACK 2: fde_frontier_ai_pm — extended boss_quotes (>= 3 threshold)
        # =====================================================================
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="boss_quotes",
            doc_id="kb_pm_quote_004_human_in_loop",
            title="交付总监复盘：客户要的是敢签字，不是模型吹牛",
            full_text="客户老板从来不在乎你换的是哪家大模型，他只问一句：这张结算单要是算错了，谁来签字担责？所以我要求每个关键节点都留人工确认，系统只负责把异常标红摆上桌。",
            tags=["人工兜底", "交付边界", "AI PM原话"],
            outlier_multiplier=2.3,
            structured_meta={
                "speaker_industry": "企业级智能体交付",
                "raw_slang_terms": ["签字担责", "异常标红", "关键节点"],
                "pain_intensity": "high",
                "source_channel": "交付复盘脱敏记录",
            },
        ),
        ParentIngestRequest(
            pack_id="fde_frontier_ai_pm",
            category="boss_quotes",
            doc_id="kb_pm_quote_005_state_machine_first",
            title="架构师原话：别急着调提示词，先把状态机画出来",
            full_text="十个交付项目九个翻车，都是因为工程师上来就狂改提示词，却连字段冲突和缺失追问的流程都没画清楚。状态机定死了，模型才有机会只干它最擅长的结构化抽取。",
            tags=["状态机优先", "反提示词玄学", "架构师原话"],
            outlier_multiplier=2.6,
            structured_meta={
                "speaker_industry": "企业级 AI 架构",
                "raw_slang_terms": ["状态机", "字段冲突", "结构化抽取"],
                "pain_intensity": "high",
                "source_channel": "架构评审脱敏记录",
            },
        ),
        # =====================================================================
        # PACK 3: hk_insurance — 01 viral_scripts (5 full 360-490 char scripts)
        # =====================================================================
        ParentIngestRequest(
            pack_id="hk_insurance",
            category="viral_scripts",
            doc_id="kb_hki_viral_001_disclosure_rate_lens",
            title="看懂香港储蓄险分红实现率：三行小字决定演示数字能不能信",
            full_text=(
                "很多家庭拿到香港储蓄险的利益演示表，第一眼只盯着最上面那个诱人的长期总额，却忽略了下面小字标注的保证现金价值和非保证终期红利。"
                "这两部分性质完全不同：保证现金价值写进合同、必须履行；非保证红利则取决于保险公司未来的投资表现，演示表上的数字只是假设情景，不是承诺。"
                "真正该看的是保险公司每年公开披露的历史分红实现率，把实际派发金额除以当年演示金额，逐项核对不同年份、不同币种保单的达成情况。"
                "但一定要记住，过往分红实现率不代表未来表现，历史达成高不等于以后也一定高；同时还要算清楚前几年退保的现金价值折让，那才是最容易被忽略的流动性成本。"
                "理性配置的顺序应该是：先看保证部分能不能覆盖家庭底线的长期目标，再看非保证部分的可波动空间，最后结合自身现金流决定缴费年期。"
                "把条款口径摆在前面，再谈收益想象，普通家庭才不会被演示总数牵着走。"
            ),
            tags=["分红实现率", "香港储蓄险", "保证现金价值", "非保证红利"],
            metrics={"views": 96000, "saves": 5200, "qualified_leads": 14, "conversion_grade": "A"},
            outlier_multiplier=3.2,
            outcome_status="converted",
            conversion_notes="高净值家庭读者关注分红实现率披露口径",
            structured_meta={
                "industry": "香港保险与跨境财富配置",
                "audience_role": "高净值家庭决策者与持牌顾问",
                "pain_point": "只盯演示总额，忽略保证与非保证结构差异和流动性折让",
                "hook_type": "三行小字决定演示数字可信度",
                "turn_logic": "先分清保证与非保证，再用历史分红实现率口径校验演示假设",
                "proof_method": "官方产品小册子保证现金价值条款 + 保司年度分红实现率披露",
                "turn_timestamp_ratio": 0.36,
                "source_platform": "xiaohongshu",
            },
        ),
        ParentIngestRequest(
            pack_id="hk_insurance",
            category="viral_scripts",
            doc_id="kb_hki_viral_002_guaranteed_vs_non",
            title="保证现金价值和非保证终期红利到底差在哪：用一张结构图说清",
            full_text=(
                "同样是香港储蓄分红险，为什么两份看起来相似的演示表，到第十年退保时拿到手的金额可能差出一大截？关键就在保证现金价值和非保证终期红利的比例结构上。"
                "保证现金价值是保险公司写进保单合同的刚性责任，无论投资市场怎么波动都必须按约定兑现；"
                "而非保证终期红利属于分红账户的可分配盈余，受投资回报、理赔经验和费用控制影响，可能高于也可能低于当年演示数字。"
                "看条款时要把两部分分开列出来：先确认保证部分在第几年回本，再看非保证部分占总额的比重有多高；比重越高，实际到手金额对投资表现就越敏感。"
                "还要留意红利锁定机制、终期红利派发条件和保单货币选择，这些都会影响长期现金流的确定性。"
                "必须再次强调，过往分红实现率不代表未来表现，非保证红利存在波动风险；任何合规顾问都不应该把演示数字讲成承诺收益。"
                "把结构拆清楚，家庭才能按自己的风险承受力做长期配置，而不是被一个总数推着走。"
            ),
            tags=["保证现金价值", "非保证终期红利", "条款结构"],
            metrics={"views": 78000, "saves": 4100, "qualified_leads": 11, "conversion_grade": "A"},
            outlier_multiplier=2.8,
            outcome_status="viral",
            structured_meta={
                "industry": "香港保险条款拆解",
                "audience_role": "家庭保障规划读者与持牌顾问",
                "pain_point": "混淆保证与非保证利益，误把演示总额当承诺收益",
                "hook_type": "同表不同命的退保金额反差",
                "turn_logic": "拆开两部分比例结构，用保证部分回本年份衡量确定性",
                "proof_method": "保单条款利益说明表 + 红利锁定与终期红利派发条件",
                "turn_timestamp_ratio": 0.38,
                "source_platform": "weixin_channels",
            },
        ),
        ParentIngestRequest(
            pack_id="hk_insurance",
            category="viral_scripts",
            doc_id="kb_hki_viral_003_cooling_off_and_surrender",
            title="冷静期和退保价值：买香港保单前最容易忽略的流动性边界",
            full_text=(
                "很多家庭做跨境保障规划时，只比较长期演示收益，却很少认真看冷静期和退保价值这两条流动性边界，结果真遇到资金周转就非常被动。"
                "冷静期是投保后的一段法定审阅窗口，期内如果发现条款理解有偏差，可以按保险公司流程申请取消并取回已缴保费；"
                "但一旦过了冷静期，前期保单现金价值通常明显低于已缴保费，前几年退保很可能产生实际损失，这一点必须在决策前说清楚。"
                "建议家庭先留足六到十二个月的应急现金，再考虑长期缴费型保单；缴费年期要与未来收入稳定性匹配，避免中途断缴。"
                "如果资金可能在三年内另有用途，就不适合把大比例资产放进长期储蓄型保单。"
                "持牌顾问的责任是把退保价值表逐页讲清楚，而不是只展示最好看的那一栏。"
                "条款口径先说明白，家庭才能把长期配置和生活现金流都安排得稳稳当当。"
                "续期缴费前再核对一次宽限期与保费假期规则，遇到收入波动也能提前和顾问沟通方案。"
            ),
            tags=["冷静期", "退保价值", "流动性风险", "家庭现金流"],
            metrics={"views": 64000, "saves": 3500, "qualified_leads": 9, "conversion_grade": "B"},
            outlier_multiplier=2.4,
            outcome_status="converted",
            structured_meta={
                "industry": "香港保险合规咨询",
                "audience_role": "有跨境保障需求的高净值家庭",
                "pain_point": "忽略冷静期与前期退保折让导致现金流被动",
                "hook_type": "只管收益不看流动性边界的代价",
                "turn_logic": "先留应急现金再谈长期保单，缴费年期匹配收入稳定性",
                "proof_method": "保单退保价值表逐页核对 + 冷静期规则说明",
                "turn_timestamp_ratio": 0.34,
                "source_platform": "xiaohongshu",
            },
        ),
        ParentIngestRequest(
            pack_id="hk_insurance",
            category="viral_scripts",
            doc_id="kb_hki_viral_004_currency_premium_term",
            title="美元保单的汇率与缴费年期：长期配置前必须算清的隐形变量",
            full_text=(
                "不少家庭选择香港保单是看中多币种配置，但真正影响长期体验的，除了产品本身，还有保单货币和缴费年期这两个隐形变量。"
                "如果家庭未来主要支出是人民币，那么美元或港币保单就会带来汇率波动，缴费期越长、金额越大，汇率对最终到手价值的影响越明显。"
                "所以第一步不是看演示表，而是先确认家庭的收入币种、未来十年的大额支出时间和风险承受能力，再决定保单货币与缴费年期。"
                "其次要核对保单的货币转换条款、保费假期规则和宽限期，这些细节决定了遇到收入波动时保单还能不能稳稳继续。"
                "对于储蓄分红部分，仍然要以官方披露口径为准：历史分红实现率只能作为参考，过往分红实现率不代表未来表现，非保证红利会随投资环境波动。"
                "把这些变量一项项写进家庭资产负债表，跨境配置才算真正建立在可核验的条款事实上。"
                "每年做一次保单年检，核对缴费进度、货币选择与家庭支出计划是否仍然匹配。"
            ),
            tags=["保单货币", "缴费年期", "汇率风险", "多币种配置"],
            metrics={"views": 59000, "saves": 3100, "qualified_leads": 8, "conversion_grade": "B"},
            outlier_multiplier=2.2,
            outcome_status="viral",
            structured_meta={
                "industry": "跨境资产配置与保单结构",
                "audience_role": "有美元支出需求的家庭决策者",
                "pain_point": "只看演示收益忽略汇率与缴费年期匹配",
                "hook_type": "隐形变量决定长期配置体验",
                "turn_logic": "先匹配收入币种与支出时间，再核对货币转换与保费假期条款",
                "proof_method": "家庭资产负债表 + 保单货币转换与宽限期条款",
                "turn_timestamp_ratio": 0.37,
                "source_platform": "douyin",
            },
        ),
        ParentIngestRequest(
            pack_id="hk_insurance",
            category="viral_scripts",
            doc_id="kb_hki_viral_005_medical_underwriting",
            title="重疾险健康告知与核保：如实申报才是真正的保障起点",
            full_text=(
                "配置香港重疾险时，最容易被低估的一步不是比较保障病种数量，而是健康告知与核保环节。"
                "有些客户担心理赔被拒，投保时对既往体检异常轻描淡写，结果真正出险时因为申报不实产生理赔纠纷，反而让家庭陷入更大的不确定性。"
                "合规的做法是把近几年的体检报告、门诊记录和用药情况如实整理好，配合持牌顾问逐项核对健康告知问卷，需要时按要求补充检查或说明。"
                "核保结果可能是标准承保、加费、除外责任或延期，这些结论都要以保险公司正式书面通知为准，而不是口头承诺。"
                "同时要看清等待期、疾病定义、多次赔付间隔期和理赔材料清单，把合同条款和家庭实际医疗需求对齐。"
                "保险的价值在于条款可执行、理赔可预期，把健康告知做扎实，才是给家庭真正可靠的保障底线。"
                "投保后把保单号、核保结论和理赔材料清单统一归档，家人随时找得到，才是真正的确定性。"
            ),
            tags=["重疾险", "健康告知", "核保", "理赔条款"],
            metrics={"views": 53000, "saves": 2900, "qualified_leads": 7, "conversion_grade": "B"},
            outlier_multiplier=2.0,
            outcome_status="viral",
            structured_meta={
                "industry": "香港重疾保障与核保合规",
                "audience_role": "关注家庭健康保障的决策者",
                "pain_point": "健康告知申报不实导致理赔纠纷",
                "hook_type": "真正的保障起点是如实申报",
                "turn_logic": "整理体检与就诊记录逐项核对健康告知，核保结论以书面为准",
                "proof_method": "健康告知问卷逐项核对 + 保险公司正式核保通知",
                "turn_timestamp_ratio": 0.35,
                "source_platform": "weixin_channels",
            },
        ),
        # =====================================================================
        # PACK 3: hk_insurance — 02 boss_quotes (>= 3)
        # =====================================================================
        ParentIngestRequest(
            pack_id="hk_insurance",
            category="boss_quotes",
            doc_id="kb_hki_quote_001_family_cashflow",
            title="高净值家庭客户原话：先看保证部分能不能兜底，再谈非保证想象",
            full_text="家里两个孩子未来十几年的教育支出是刚性的，我更关心保证现金价值能不能兜住底线，非保证分红高一点低一点我可以接受，但你不能把演示数字讲成承诺。",
            tags=["家庭现金流", "保证现金价值", "客户原话"],
            outlier_multiplier=2.4,
            structured_meta={
                "speaker_industry": "高净值家庭保障决策",
                "raw_slang_terms": ["刚性支出", "保证部分兜底", "演示数字"],
                "pain_intensity": "high",
                "source_channel": "持牌顾问面谈脱敏记录",
            },
        ),
        ParentIngestRequest(
            pack_id="hk_insurance",
            category="boss_quotes",
            doc_id="kb_hki_quote_002_disclosure_first",
            title="持牌顾问原话：先翻实现率披露，再打开演示表",
            full_text="我每次见客户都先把公司官网历年分红实现率披露报告打印出来放在桌上，先讲清楚过往分红实现率不代表未来表现，再打开利益演示表逐项拆，信任是这么建立的。",
            tags=["分红实现率", "合规披露", "顾问原话"],
            outlier_multiplier=2.5,
            structured_meta={
                "speaker_industry": "持牌财富管理顾问",
                "raw_slang_terms": ["实现率披露", "利益演示表", "逐项拆"],
                "pain_intensity": "high",
                "source_channel": "持牌顾问培训脱敏记录",
            },
        ),
        ParentIngestRequest(
            pack_id="hk_insurance",
            category="boss_quotes",
            doc_id="kb_hki_quote_003_no_rebate",
            title="合规负责人原话：返佣一分都不能碰，条款讲清楚才是本事",
            full_text="谁都别跟我提私下返利或者送机票那套，那是拿牌照开玩笑；把保证与非保证条款、冷静期和退保价值给客户讲透，签单量反而更稳。",
            tags=["反返佣", "持牌合规", "合规负责人原话"],
            outlier_multiplier=2.7,
            structured_meta={
                "speaker_industry": "香港保险持牌合规管理",
                "raw_slang_terms": ["返佣", "送机票", "牌照"],
                "pain_intensity": "high",
                "source_channel": "合规培训脱敏记录",
            },
        ),
        # =====================================================================
        # PACK 3: hk_insurance — 03 delivery_ledger (2 additional -> total 3)
        # =====================================================================
        ParentIngestRequest(
            pack_id="hk_insurance",
            category="delivery_ledger",
            doc_id="kb_hki_ledger_002_disclosure_audit",
            title="合规交付账本 HKI-02：分红实现率披露口径逐年核对流程",
            full_text=(
                "【交付范围】基于保司官网公开披露页面，整理近五年分红实现率披露表，逐项核对演示金额与实际派发比率，并标注币种与保单年份。\n"
                "【真实口径】历史分红实现率仅反映过往派发结果，不代表未来表现，非保证红利存在波动风险。\n"
                "【能力硬边界】严禁承诺非保证收益必达，严禁将演示总额包装为确定收益；所有结论保留风险提示与条款原文出处。"
            ),
            tags=["披露核对", "分红实现率", "交付边界"],
            verified=True,
            structured_meta={
                "sku_name": "分红实现率历史披露逐项核对与条款口径说明",
                "deliverable_scope": "近五年官方披露表整理、币种与保单年份核对、条款原文出处标注",
                "hard_boundaries": [
                    "不承诺非保证分红必达或确定收益",
                    "必须标注过往分红实现率不代表未来表现",
                    "不提供任何返佣或跨境违规招揽",
                ],
            },
        ),
        ParentIngestRequest(
            pack_id="hk_insurance",
            category="delivery_ledger",
            doc_id="kb_hki_ledger_003_family_cashflow_boundary",
            title="合规交付账本 HKI-03：家庭现金流匹配与缴费年期边界测算",
            full_text=(
                "【交付范围】梳理家庭未来十年刚性支出、应急现金储备与收入稳定性，测算可承受的保费预算区间，并对比不同缴费年期的现金流压力。\n"
                "【真实口径】建议应急现金覆盖六至十二个月必要支出后再配置长期储蓄型保单，缴费年期需与收入稳定性匹配。\n"
                "【能力硬边界】不做投资回报承诺，不替代持牌顾问面谈与保险公司正式核保；退保价值与冷静期条款必须逐页说明。"
            ),
            tags=["家庭现金流", "缴费年期", "交付边界"],
            verified=True,
            structured_meta={
                "sku_name": "家庭现金流匹配与保单缴费年期边界测算",
                "deliverable_scope": "刚性支出梳理、应急现金测算、缴费年期压力对比",
                "real_case_metrics": {"emergency_cash_months": "6-12个月"},
                "hard_boundaries": [
                    "不做任何保本或确定收益承诺",
                    "退保价值与冷静期规则必须逐页披露",
                    "不替代持牌顾问正式面谈与核保",
                ],
            },
        ),
        # =====================================================================
        # PACK 3: hk_insurance — 04 risk_blacklist (2 additional -> total 3)
        # =====================================================================
        ParentIngestRequest(
            pack_id="hk_insurance",
            category="risk_blacklist",
            doc_id="kb_hki_risk_002_misleading_demo_rate",
            title="金融合规红线 HKI-R02：演示收益误导与确定收益承诺禁令",
            full_text=(
                "严禁把利益演示表上的非保证红利描述为稳定可拿的收益，严禁出现保证收益稳拿、演示收益必达、年化稳超十厘、复利翻倍稳赚、保本保息等误导性表述；"
                "所有涉及非保证红利的讨论必须同时说明过往分红实现率不代表未来表现。"
            ),
            tags=["演示收益", "误导宣传", "阻断级"],
            structured_meta={
                "severity": "block",
                "platform": "all",
                "banned_patterns": [
                    "保证收益稳拿",
                    "演示收益必达",
                    "年化稳超十厘",
                    "复利翻倍稳赚",
                    "保本保息",
                ],
                "safe_replacements": _sr(
                    "保证收益稳拿", "演示收益必达", "年化稳超十厘", "复利翻倍稳赚", "保本保息"
                ),
                "rejection_reason": "将非保证演示收益误导为确定收益，违反金融产品信息披露规范",
            },
        ),
        ParentIngestRequest(
            pack_id="hk_insurance",
            category="risk_blacklist",
            doc_id="kb_hki_risk_003_offplatform_solicitation",
            title="金融合规红线 HKI-R03：无牌跨境招揽与私下返佣禁令",
            full_text=(
                "严禁出现代签保单、无牌代办、返点机票、境外开户一条龙、退保无损失等违规招揽与返利诱导话术；"
                "跨境保险咨询必须严格在持牌辖区合规范围内开展，并由本人亲签完成投保流程。"
            ),
            tags=["无牌招揽", "私下返佣", "阻断级"],
            structured_meta={
                "severity": "block",
                "platform": "all",
                "banned_patterns": [
                    "代签保单",
                    "无牌代办",
                    "返点机票",
                    "境外开户一条龙",
                    "退保无损失",
                ],
                "safe_replacements": _sr(
                    "代签保单", "无牌代办", "返点机票", "境外开户一条龙", "退保无损失"
                ),
                "rejection_reason": "触犯跨境持牌展业与反返佣监管红线",
            },
        ),
        # =====================================================================
        # PACK 3: hk_insurance — 05 visual_rhythm_dna (1 additional -> total 2)
        # =====================================================================
        ParentIngestRequest(
            pack_id="hk_insurance",
            category="visual_rhythm_dna",
            doc_id="kb_hki_dna_002_family_cashflow_timeline",
            title="视觉配方 HKI-D02：家庭现金流时间轴与条款双栏对照（24秒5镜）",
            full_text=(
                "适用于分红实现率拆解与家庭现金流匹配题材。全片 5 镜共 24 秒，平均镜长 4.8 秒："
                "第 1 镜（4.4s）明亮会客室桌面摊开保单利益演示表特写；第 2 镜（5.0s）保证现金价值与非保证红利双栏对照，句中停顿 0.8s；"
                "第 3 镜（4.6s）官方实现率披露表逐年核对；第 4 镜（5.0s）家庭现金流时间轴与缴费年期压力条；"
                "第 5 镜（5.0s）底部常驻免责声明收口，全程克制无夸张动效。"
            ),
            tags=["精算时间轴", "条款双栏", "合规披露"],
            structured_meta={
                "avg_shot_sec": 4.8,
                "pause_distribution": [0.5, 0.8, 0.6, 0.6, 0.5],
                "hyperframes_blueprints": ["comparison-split", "dataviz-countup", "quiet-slate-verdict"],
                "capture_template_id": "clause_timeline_v2",
                "caption_area_ratio": 0.15,
            },
        ),
        # =====================================================================
        # PACK 4: cross_border — 01 viral_scripts (5 full 360-490 char scripts)
        # =====================================================================
        ParentIngestRequest(
            pack_id="cross_border",
            category="viral_scripts",
            doc_id="kb_cb_viral_001_demurrage_free_days",
            title="北美海外仓旺季滞港费暴涨：免箱期没盯住，一柜净利直接打没",
            full_text=(
                "做北美跨境的卖家到了旺季最怕什么？不是广告烧钱，是货到了目的港却因为免箱期没盯住，堆存费和滞箱费一天天往上涨，一柜货的净利直接被吃光。"
                "很多团队订舱后只盯工厂出货时间，却没人每天核对船公司到港通知和免箱期截止日；等海外仓预约入库排不上号，柜子在码头多压三天，账单立刻多出几百美金。"
                "实操做法是把头程提单、到港通知、免箱期截止日和海外仓预约入库单放进同一张看板，按天倒计时提醒，免箱期剩余两天还没排进仓就拉响红色预警。"
                "同时把提柜费、仓储费、尾程分区运费按 SKU 摊进去，重新算真实净利红线；有些 SKU 表面毛利三成，把旺季滞港和超重尾程算完只剩薄薄一层。"
                "别等账单出来才拍大腿，把免箱期倒计时前置到订舱那一天，旺季每一柜的净利才守得住。"
                "每周复盘一次提柜与入库预约达成率，旺季前提前锁仓，把可预见的堆存成本压到最低。"
            ),
            tags=["北美海外仓", "免箱期", "滞港费", "SKU净利"],
            metrics={"views": 128000, "saves": 6100, "qualified_leads": 19, "conversion_grade": "A"},
            outlier_multiplier=3.4,
            outcome_status="converted",
            conversion_notes="独立站卖家与海外仓运营关注免箱期倒计时看板",
            structured_meta={
                "industry": "北美海外仓与头程海运",
                "audience_role": "独立站卖家与海外仓运营负责人",
                "pain_point": "免箱期无人盯守导致滞港费与滞箱费侵蚀净利",
                "hook_type": "旺季滞港费直接吃光一柜净利",
                "turn_logic": "把免箱期倒计时前置到订舱当天，按 SKU 摊入全部履约成本",
                "proof_method": "头程提单、到港通知、免箱期截止日与入库预约同看板倒计时",
                "turn_timestamp_ratio": 0.37,
                "source_platform": "douyin",
            },
        ),
        ParentIngestRequest(
            pack_id="cross_border",
            category="viral_scripts",
            doc_id="kb_cb_viral_002_tail_zone_overweight",
            title="尾程分区超重账单：一个未拆分的 SKU 让每单多付两美金",
            full_text=(
                "很多跨境独立站卖家算毛利只看采购价和平台售价，结果月底对尾程账单才发现，同一个爆款 SKU 因为包装超重，每单尾程运费比预期多出两美金，一个月下来利润全被承运商拿走了。"
                "北美尾程分区计费对重量和体积重都很敏感，分区越远单价越高；同样两磅的包裹，包装箱多塞一层气泡膜就可能跨进下一个计费档。"
                "实操做法是把尾程账单按分区和重量段导出，和每个 SKU 的实际包材重量逐项对齐，找出那些长期处在计费临界点的 SKU，优先改包材和拆分组合装。"
                "再把头程、仓储、尾程和退货损耗按 SKU 汇总，算出真正可复投的广告空间；有的 SKU 表面毛利三成五，扣完尾程超重和退货二次上架，净利只剩不到一成。"
                "别凭感觉定售价，让尾程账单和包材重量说话，SKU 净利红线才看得清。"
                "调整包材后连续跟踪三周尾程单均成本，确认计费档位真的降下来再扩大投放。"
            ),
            tags=["尾程分区", "超重计费", "SKU净利", "包材优化"],
            metrics={"views": 97000, "saves": 4300, "qualified_leads": 13, "conversion_grade": "A"},
            outlier_multiplier=2.9,
            outcome_status="viral",
            structured_meta={
                "industry": "跨境独立站尾程履约",
                "audience_role": "独立站运营与供应链负责人",
                "pain_point": "包装超重跨越计费档导致尾程成本长期高于预期",
                "hook_type": "一个包装细节吃掉每单两美金",
                "turn_logic": "按分区与重量段核对尾程账单，找出临界点 SKU 优化包材",
                "proof_method": "尾程账单按分区与重量段导出，与 SKU 实际包材重量逐项对齐",
                "turn_timestamp_ratio": 0.39,
                "source_platform": "xiaohongshu",
            },
        ),
        ParentIngestRequest(
            pack_id="cross_border",
            category="viral_scripts",
            doc_id="kb_cb_viral_003_returns_relisting",
            title="海外仓退货二次上架：看不清楚损耗，退货率就是一笔糊涂账",
            full_text=(
                "做跨境电商的卖家都知道退货麻烦，但真正吃掉净利的往往不是退货本身，而是退货到海外仓之后没人跟踪二次上架损耗和销毁成本。"
                "一件商品退回来，要经过收货检测、重新贴标、包装更换、二次上架或折价清仓，每一步都有成本；如果包装破损或者配件缺失，还可能直接进入弃置流程，成本按件计费。"
                "很多团队只记录退货率，却不记录退货原因分布和二次上架可售比例，结果同样百分之八的退货率，有的 SKU 实际损失只有售价的一成，有的却接近一半。"
                "实操做法是把退货原因代码化，逐周统计每个 SKU 的可售上架率、换标成本和弃置费用，反过来推动产品和包装改进，比如加固卡扣、优化说明书和配件清单。"
                "把退货损耗如实摊进每个 SKU 的净利表，定价和选品才有可靠依据。"
                "每周和海外仓对齐一次质检照片和上架明细，发现包装缺陷就尽快改版，别让同类退货反复发生。"
            ),
            tags=["退货处理", "二次上架", "海外仓损耗", "净利核算"],
            metrics={"views": 81000, "saves": 3600, "qualified_leads": 10, "conversion_grade": "B"},
            outlier_multiplier=2.5,
            outcome_status="viral",
            structured_meta={
                "industry": "跨境电商退货与海外仓运营",
                "audience_role": "海外仓运营与选品负责人",
                "pain_point": "只看退货率不看二次上架可售比例与弃置成本",
                "hook_type": "退货损耗不摊清楚就是糊涂账",
                "turn_logic": "退货原因代码化，按 SKU 统计可售上架率与换标弃置成本",
                "proof_method": "海外仓退货质检记录与二次上架台账逐周汇总",
                "turn_timestamp_ratio": 0.40,
                "source_platform": "weixin_channels",
            },
        ),
        ParentIngestRequest(
            pack_id="cross_border",
            category="viral_scripts",
            doc_id="kb_cb_viral_004_sku_net_profit_redline",
            title="独立站 SKU 净利红线：把广告费算进去才知道哪些款能加预算",
            full_text=(
                "很多独立站团队投广告时只盯 ROAS，觉得广告回报看着不错就不断加预算，结果月底一算银行账户才发现，扣完头程、仓储、尾程、支付手续费和退货损耗，真正留下的净利薄得像纸。"
                "问题出在算账口径：平台广告后台看到的是流水口径，而不是扣完履约成本之后的真实利润口径。"
                "实操做法是先给每个 SKU 建立一张净利红线表，把采购成本、头程分摊、海外仓储费、尾程分区运费、支付通道费、预估退货损耗和广告费全部列进去，算出保本 ROAS 和可接受的最低净利率。"
                "然后按周对齐广告花费与实际签收数据，区分哪些是自然流量带动的转化，哪些是真正靠广告跑出来的增量；低于净利红线的 SKU 就暂停加预算，先查尾程和退货是不是有异常。"
                "把净利红线摊开摆在运营和投放两张桌子上，预算才花在真正赚钱的 SKU 上。"
                "新 SKU 上架前先按小批量实测尾程和退货数据，确认净利站得住再逐步放量。"
            ),
            tags=["独立站", "SKU净利红线", "保本ROAS", "广告费核算"],
            metrics={"views": 74000, "saves": 3300, "qualified_leads": 9, "conversion_grade": "B"},
            outlier_multiplier=2.3,
            outcome_status="converted",
            structured_meta={
                "industry": "跨境独立站投放与财务核算",
                "audience_role": "独立站运营与投放负责人",
                "pain_point": "只看 ROAS 流水口径忽略履约成本导致净利被广告吞噬",
                "hook_type": "广告回报好看但银行账户没留下钱",
                "turn_logic": "按 SKU 建立净利红线表，算出保本 ROAS 再决定加预算",
                "proof_method": "SKU 全成本净利红线表与周度广告签收数据对齐",
                "turn_timestamp_ratio": 0.38,
                "source_platform": "douyin",
            },
        ),
        ParentIngestRequest(
            pack_id="cross_border",
            category="viral_scripts",
            doc_id="kb_cb_viral_005_independent_site_chargeback",
            title="独立站拒付与广告披露：合规页面做对了，拒付率能降一大截",
            full_text=(
                "做独立站的卖家最头疼的支出之一就是拒付，客户收到货后不认账或者银行直接发起争议，不仅损失货款还要支付拒付手续费，严重的还会影响收款通道稳定性。"
                "排查下来，很多拒付并不是商品质量有问题，而是网站缺少清晰的时效说明、退换货政策和广告披露，客户下单时心里没有明确预期。"
                "合规做法是在商品详情页和结算页都写清楚真实发货时效、物流追踪方式、退换货流程和客服联系途径，投放素材如实描述产品功能，不做夸大承诺。"
                "同时把拒付原因按类型归类，比如未收到货、与描述不符、重复扣款；针对占比最高的原因去改物流时效披露和售后流程，而不是简单把拒付当成偶发事件。"
                "页面透明、时效如实披露、售后路径明确，是跨境独立站长期经营最稳的底线。"
                "每月复核一次拒付原因分布和详情页披露内容，发现偏差及时改版，通道评分才会长期稳定。"
            ),
            tags=["独立站", "拒付率", "时效披露", "跨境合规"],
            metrics={"views": 62000, "saves": 2800, "qualified_leads": 8, "conversion_grade": "B"},
            outlier_multiplier=2.1,
            outcome_status="viral",
            structured_meta={
                "industry": "跨境独立站合规运营",
                "audience_role": "独立站运营与客服负责人",
                "pain_point": "页面缺失时效与售后披露导致拒付率与争议上升",
                "hook_type": "拒付不是偶发，是披露没做到位",
                "turn_logic": "按拒付原因归类反推详情页时效与退换货披露改造",
                "proof_method": "拒付原因分类台账 + 商品详情页合规披露清单核对",
                "turn_timestamp_ratio": 0.36,
                "source_platform": "xiaohongshu",
            },
        ),
        # =====================================================================
        # PACK 4: cross_border — 02 boss_quotes (>= 3)
        # =====================================================================
        ParentIngestRequest(
            pack_id="cross_border",
            category="boss_quotes",
            doc_id="kb_cb_quote_001_free_days_alarm",
            title="海外仓负责人原话：免箱期倒计时必须挂在每天早会上",
            full_text="我现在每天早会第一件事就是看免箱期剩几天，剩两天还没排进仓的直接拉群升级；旺季滞港费一天几百美金，比什么广告费都疼。",
            tags=["免箱期", "海外仓早会", "负责人原话"],
            outlier_multiplier=2.4,
            structured_meta={
                "speaker_industry": "北美海外仓运营",
                "raw_slang_terms": ["免箱期倒计时", "排进仓", "滞港费"],
                "pain_intensity": "high",
                "source_channel": "海外仓运营脱敏记录",
            },
        ),
        ParentIngestRequest(
            pack_id="cross_border",
            category="boss_quotes",
            doc_id="kb_cb_quote_002_net_profit_not_roas",
            title="独立站主理人原话：ROAS 好看不代表兜里有钱",
            full_text="以前天天只盯广告后台的 ROAS，觉得三倍多很漂亮，直到把尾程超重和退货损耗摊进去才发现，一半 SKU 其实是给物流商打工。",
            tags=["净利红线", "ROAS误区", "主理人原话"],
            outlier_multiplier=2.5,
            structured_meta={
                "speaker_industry": "跨境独立站",
                "raw_slang_terms": ["ROAS", "尾程超重", "给物流商打工"],
                "pain_intensity": "high",
                "source_channel": "独立站经营复盘脱敏记录",
            },
        ),
        ParentIngestRequest(
            pack_id="cross_border",
            category="boss_quotes",
            doc_id="kb_cb_quote_003_truthful_delivery",
            title="跨境运营总监原话：时效写实话，退货和纠纷反而少一半",
            full_text="我们后来把所有物流时效如实写清楚，能七天就不写三天，广告素材也不夸大功能，结果客诉和拒付真的少了一大截，通道评分还更稳了。",
            tags=["时效披露", "拒付率", "运营总监原话"],
            outlier_multiplier=2.3,
            structured_meta={
                "speaker_industry": "跨境独立站运营管理",
                "raw_slang_terms": ["如实写时效", "客诉拒付", "通道评分"],
                "pain_intensity": "high",
                "source_channel": "运营例会脱敏记录",
            },
        ),
        # =====================================================================
        # PACK 4: cross_border — 03 delivery_ledger (2 additional -> total 3)
        # =====================================================================
        ParentIngestRequest(
            pack_id="cross_border",
            category="delivery_ledger",
            doc_id="kb_cb_ledger_002_sku_net_profit_ledger",
            title="跨境交付账本 CB-02：SKU 全成本净利红线与保本 ROAS 测算",
            full_text=(
                "【交付范围】按 SKU 汇总采购成本、头程分摊、海外仓储费、尾程分区运费、支付通道费、退货损耗与广告费，测算净利红线与保本 ROAS。\n"
                "【真实口径】尾程按分区与重量段计费，退货按可售上架率折算损耗；所有成本以平台与承运商真实账单为准。\n"
                "【能力硬边界】不承诺爆单或保底营收，不伪造买家评价；广告投放必须如实披露商业推广属性。"
            ),
            tags=["净利红线", "保本ROAS", "成本核算"],
            verified=True,
            structured_meta={
                "sku_name": "SKU 全成本净利红线与保本 ROAS 测算工作流",
                "deliverable_scope": "SKU 成本分摊、净利红线表、保本 ROAS 与周度广告对齐",
                "hard_boundaries": [
                    "不承诺爆单或保底营收增长",
                    "不伪造买家评价或刷单",
                    "时效与商业推广属性必须如实披露",
                ],
            },
        ),
        ParentIngestRequest(
            pack_id="cross_border",
            category="delivery_ledger",
            doc_id="kb_cb_ledger_003_returns_and_tail_billing",
            title="跨境交付账本 CB-03：尾程分区账单核对与退货二次上架损耗台账",
            full_text=(
                "【交付范围】按分区与重量段导出尾程账单，与 SKU 实际包材重量逐项核对；按退货原因代码统计可售上架率、换标成本与弃置费用。\n"
                "【真实口径】重量跨越计费临界点会改变每单成本，退货二次上架需重新检测贴标，弃置按件计费。\n"
                "【能力硬边界】不虚构海外本地仓现货，不隐瞒头程时效；退换货政策需在独立站页面清晰披露。"
            ),
            tags=["尾程账单", "退货台账", "履约真实性"],
            verified=True,
            structured_meta={
                "sku_name": "尾程分区账单核对与退货二次上架损耗核算",
                "deliverable_scope": "尾程账单逐项对齐、计费临界点 SKU 识别、退货损耗台账",
                "hard_boundaries": [
                    "严禁虚构海外本地仓现货发货时效",
                    "严禁隐瞒退换货政策或商业推广属性",
                    "尾程报价以承运商公开分区标准为准",
                ],
            },
        ),
        # =====================================================================
        # PACK 4: cross_border — 04 risk_blacklist (2 additional -> total 3)
        # =====================================================================
        ParentIngestRequest(
            pack_id="cross_border",
            category="risk_blacklist",
            doc_id="kb_cb_risk_002_misleading_delivery_claim",
            title="跨境合规红线 CB-R02：虚假本地发货与时效造假禁令",
            full_text=(
                "严禁出现虚假本地发货、隔日必达本土仓等不实履约承诺；商品页与广告素材必须如实披露头程与海外仓真实发货时效，"
                "不得将虚拟仓订单包装成本土现货直发。"
            ),
            tags=["虚假发货", "时效披露", "阻断级"],
            structured_meta={
                "severity": "block",
                "platform": "all",
                "banned_patterns": ["虚假本地发货", "隔日必达本土仓", "虚拟仓冒充本土"],
                "safe_replacements": _sr(
                    "虚假本地发货", "隔日必达本土仓", "虚拟仓冒充本土"
                ),
                "rejection_reason": "违反跨境电商履约真实性规范与目标市场广告披露要求",
            },
        ),
        ParentIngestRequest(
            pack_id="cross_border",
            category="risk_blacklist",
            doc_id="kb_cb_risk_003_customs_and_review_fraud",
            title="跨境合规红线 CB-R03：瞒报关税与刷评操控排名禁令",
            full_text=(
                "严禁教授瞒报关税、低报货值避税、刷评操控排名、霸屏首页包排名等违规操作；"
                "跨境申报必须按实际成交价如实申报，评价与排名只能来自真实买家履约体验。"
            ),
            tags=["关税合规", "反刷评", "阻断级"],
            structured_meta={
                "severity": "block",
                "platform": "all",
                "banned_patterns": ["瞒报关税", "低报货值避税", "刷评操控排名", "霸屏首页包排名"],
                "safe_replacements": _sr(
                    "瞒报关税", "低报货值避税", "刷评操控排名", "霸屏首页包排名"
                ),
                "rejection_reason": "触犯海关如实申报法规与平台反刷评、反排名操纵政策",
            },
        ),
        # =====================================================================
        # PACK 4: cross_border — 05 visual_rhythm_dna (1 additional -> total 2)
        # =====================================================================
        ParentIngestRequest(
            pack_id="cross_border",
            category="visual_rhythm_dna",
            doc_id="kb_cb_dna_002_fba_ledger_screencast",
            title="视觉配方 CB-D02：尾程分区账单真机录屏与 SKU 净利红线卡（20秒4镜）",
            full_text=(
                "适用于海外仓尾程账单核对与 SKU 净利测算题材。全片 4 镜共 20 秒，平均镜长 5.0 秒："
                "第 1 镜（4.6s）真机录屏展示分区超重账单异常行标红；第 2 镜（5.0s）三档成本卡片对比粗算与实算净利；"
                "第 3 镜（5.2s）免箱期倒计时日历与入库预约时间轴；第 4 镜（5.2s）明亮收口金句与合规时效披露提示。"
            ),
            tags=["尾程账单", "真机录屏", "净利红线", "合规披露"],
            structured_meta={
                "avg_shot_sec": 5.0,
                "pause_distribution": [0.4, 0.7, 0.5, 0.5],
                "hyperframes_blueprints": ["cursor-ui-demo", "dataviz-countup", "comparison-split"],
                "capture_template_id": "cross_border_fba_ledger_v1",
                "caption_area_ratio": 0.14,
            },
        ),
    ]
    return docs


def enrich_seed_documents(docs: list[ParentIngestRequest]) -> list[ParentIngestRequest]:
    """Guarantee every `risk_blacklist` doc carries `banned_patterns` / `safe_replacements` / `severity`."""
    for d in docs:
        if d.category != "risk_blacklist":
            continue
        meta = d.structured_meta if isinstance(d.structured_meta, dict) else {}
        d.structured_meta = meta
        meta.setdefault("severity", "block")
        pats = meta.get("banned_patterns") or []
        if not isinstance(meta.get("safe_replacements"), dict) or not meta.get("safe_replacements"):
            meta["safe_replacements"] = {
                str(p): _DEFAULT_SAFE_REPLACEMENTS.get(str(p), "按官方口径如实核对")
                for p in pats
                if str(p).strip()
            }
    return docs
